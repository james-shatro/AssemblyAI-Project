"""The demo server: one browser WebSocket per call.

Browser -> server: binary 16 kHz PCM for the whole call (silence while muted), and
  JSON {"type": "playing", "on": bool} when the agent's audio starts and stops, and
  {"type": "barge_in"}. AssemblyAI decides when each caller turn has ended.
Server -> browser: binary 24 kHz PCM of the agent's voice, and JSON events
  (config, partial, user, superseded, agent, agent_done, state, summary, error, end).

Barge-in: a backchannel ("yeah", "mhm", "ja genau") does not stop the agent.
Each partial transcript carries "interrupt": true once the caller says more than
that; the browser then stops playback and sends "barge_in". A backchannel said
over the agent is dropped, and so is the agent's own voice picked up by the mic
from the speakers (echo). The safety line is "protected" and is never cut off.

When the call ends, the LLM writes a short summary for the outcome ticket. The
server then hangs up and closes its AssemblyAI sessions, which are billed while open.
What the caller says is never logged.

Run: .venv/bin/python server.py, then open http://localhost:8000 in Chrome.
"""

import asyncio
import contextlib
import json
import logging
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

import config
from agent import Agent, is_backchannel, is_echo, wants_the_floor
from llm import LLM
from voice import Listener, Speaker

KEEP_ALIVE_SECONDS = 30
STATIC = Path(__file__).parent / "static"

log = logging.getLogger("kalmo")
app = FastAPI()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.websocket("/ws")
async def ws_call(ws: WebSocket):
    await ws.accept()
    call = Call(ws)
    try:
        await call.run()
    except WebSocketDisconnect:
        pass
    finally:
        await call.close()


class Call:
    def __init__(self, ws):
        self.ws = ws
        self.loop = asyncio.get_running_loop()
        self.finals = asyncio.Queue()     # final caller turns from STT
        self.agent = Agent()
        self.llm = LLM()
        self.listener = Listener(self._on_partial, self._on_final, self._on_error)
        self.speaker = Speaker()
        self.agent_playing = False        # the browser is playing the agent's voice
        self.over_agent = False           # the caller's current turn started while it was
        self.line = ""                    # the agent's last line, to recognise its echo
        self.history = []                 # (who, text) for every line of the call, for the LLM
        self.summary = None               # task writing the ticket summary at the end of the call
        self.tasks = []

    # --- Lifecycle ----------------------------------------------------------

    async def run(self):
        await asyncio.gather(asyncio.to_thread(self.listener.open), asyncio.to_thread(self.speaker.open))
        await self.send({  # the page starts the call on it; the live test checks the EU hosts and model
            "type": "config",
            "stt": {"host": config.STT_HOST, "model": self.listener.model},
            "tts": {"host": config.TTS_BASE_URL, "voice": config.TTS_VOICE},
            "llm": {"host": config.LLM_BASE_URL, "model": config.LLM_MODEL},
        })
        await self.send_state()
        browser, turns = asyncio.create_task(self._receive()), asyncio.create_task(self._turns())
        self.tasks += [browser, turns, asyncio.create_task(self._keep_alive())]
        # The call lasts until the browser disconnects or the agent's part is over.
        done, _ = await asyncio.wait({browser, turns}, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()  # raise what went wrong, if anything did
        await self.ws.close()

    async def close(self):
        for task in self.tasks:
            task.cancel()
        with contextlib.suppress(Exception):
            await asyncio.to_thread(self.listener.close)
        with contextlib.suppress(Exception):
            await asyncio.to_thread(self.speaker.close)
        await self.llm.aclose()

    async def _keep_alive(self):
        while True:
            await asyncio.sleep(KEEP_ALIVE_SECONDS)
            self.listener.keep_alive()
            self.speaker.keep_alive()

    # --- Browser -> server ----------------------------------------------------

    async def _receive(self):
        while True:
            message = await self.ws.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect()
            if message.get("bytes"):
                self.listener.send(message["bytes"])
            elif message.get("text"):
                await self._on_control(message["text"])

    async def _on_control(self, text):
        event = json.loads(text)
        if event["type"] == "playing":
            self.agent_playing = bool(event.get("on"))
        elif event["type"] == "barge_in":  # the browser stopped the agent's audio
            self.agent.mark_interrupted()

    # --- STT callbacks (SDK thread) -> event loop ------------------------------

    def _on_partial(self, text, steady):
        if self.agent_playing:
            self.over_agent = True
        if self.over_agent and is_echo(text, self.line):  # the agent hearing itself
            return
        # The page shows only the words STT is sure of; barge-in still reads the whole partial.
        event = {"type": "partial", "text": steady, "interrupt": wants_the_floor(text)}
        asyncio.run_coroutine_threadsafe(self.send(event), self.loop)

    def _on_final(self, text, language_code, confidence):
        talked_over, self.over_agent = self.over_agent or self.agent_playing, False
        self.loop.call_soon_threadsafe(self.finals.put_nowait, (text, language_code, confidence, talked_over))

    def _on_error(self, message):
        """STT failed, so the call can't go on: hand off and end it."""
        log.error(message)
        self.loop.call_soon_threadsafe(self.finals.put_nowait, None)
        asyncio.run_coroutine_threadsafe(self.send({"type": "error", "text": message}), self.loop)

    # --- The conversation -------------------------------------------------------

    async def _turns(self):
        await self.say(self.agent.start())
        while self.agent.step not in ("done", "handoff"):
            final = await self.finals.get()
            if final is None:  # speech-to-text is gone
                await self.say(self.agent.technical_problem())
                await self.send_state()
                break
            text, language_code, confidence, talked_over = final
            # Noise that turned out to be nothing, or the agent's own voice from the speakers:
            # an empty "user" event just clears the caller's half-shown words on the page.
            if not text or (talked_over and is_echo(text, self.line)):
                await self.send({"type": "user", "text": ""})
                continue
            if talked_over and is_backchannel(text):  # "mhm" while the agent spoke
                await self.send({"type": "user", "text": text, "ignored": "backchannel"})
                continue
            await self.send({"type": "user", "text": text})

            started = time.perf_counter()
            understanding = await self.llm.understand(text, self.history)
            llm_ms = round((time.perf_counter() - started) * 1000)
            self.history.append(("caller", text))
            if not self.finals.empty():  # they spoke again before we answered: answer the latest
                await self.send({"type": "superseded"})
                continue

            # Never log the caller's words, the charger ID or the LLM's note.
            log.info("caller turn: intent=%s (%d ms)", understanding.intent if understanding else "rules only", llm_ms)
            reply = self.agent.handle(text, language_code, confidence, llm=understanding)
            await self.send_state()
            await self.say(reply)
        await self.send({"type": "end"})
        if self.summary:  # the ticket still needs it, so don't hang up before it's sent
            await self.summary

    async def say(self, text):
        """Show the reply, prime STT with it, and stream its audio to the browser."""
        if not text:
            return
        self.history.append(("agent", text))
        self.line = text
        if self.agent.step in ("done", "handoff") and self.summary is None:  # the last reply
            self.summary = asyncio.create_task(self._send_summary())
            self.tasks.append(self.summary)
        protected = self.agent.handoff is not None and self.agent.handoff["urgent"]  # the safety line
        await self.send({"type": "agent", "text": text, "protected": protected})
        with contextlib.suppress(Exception):  # STT may already be gone
            self.listener.set_context(text)

        def stream():  # SDK thread: blocks on the TTS session
            for chunk in self.speaker.speak(self.agent.lang, text):
                asyncio.run_coroutine_threadsafe(self.ws.send_bytes(chunk), self.loop).result()

        await asyncio.to_thread(stream)
        # When each word starts in the audio, so the page shows the words as they are spoken
        words = await asyncio.to_thread(self.speaker.words)
        await self.send({"type": "agent_done", "words": words})

    async def _send_summary(self):
        h = self.agent.handoff
        outcome = "resolved by the agent" if h is None else \
            f"handed to a colleague{' urgently' if h['urgent'] else ''}, reason: {h['reason']}"
        text = await self.llm.summarize(self.history, outcome)
        await self.send({"type": "summary", "text": text})

    async def send_state(self):
        a = self.agent
        await self.send({
            "type": "state", "step": a.step, "language": a.lang, "charger_id": a.charger_id,
            "status": a.status, "handoff": a.handoff, "steps_tried": a.steps_tried,
        })

    async def send(self, event):
        with contextlib.suppress(Exception):  # the browser may already be gone
            await self.ws.send_json(event)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    config.setup()
    print("Open http://localhost:8000 in Chrome.")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
