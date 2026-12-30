"""End-to-end calls through the server with a headless caller.

The caller's voice is EU TTS audio at 16 kHz, streamed in like the browser
does: PCM in real time, then silence, and AssemblyAI ends the turn on its own.
Run with: pytest -m live
"""

import json
import logging
import threading
import time

import assemblyai as aai
import pytest
from fastapi.testclient import TestClient

import config

pytestmark = pytest.mark.live

CHUNK = 16000 * 2 // 20  # 50 ms of 16-bit mono PCM at 16 kHz
PAUSE = b"\0" * (16000 * 2 * 3 // 2)  # 1.5 s of silence after speaking, as an open mic sends


@pytest.fixture(scope="module")
def client():
    config.setup()
    import server
    return TestClient(server.app)


@pytest.fixture(scope="module")
def voice():
    """Synthesize caller phrases (16 kHz, like the browser sends), in an English or a German voice."""
    sessions = {
        "en": aai.TTSSession(aai.TTSConfig(voice_id="aai-sara", language="english", sample_rate=16000)),
        "de": aai.TTSSession(aai.TTSConfig(voice_id="aai-magdalena", language="german", sample_rate=16000)),
    }
    for session in sessions.values():
        session.connect()

    def say(text, lang="en"):
        return b"".join(sessions[lang].speak(text))

    yield say
    for session in sessions.values():
        session.terminate()


def read_until(ws, wanted):
    """Read events until one of type `wanted`. Returns (events, audio bytes received)."""
    events, audio = [], 0
    while True:
        message = ws.receive()
        if message.get("bytes"):
            audio += len(message["bytes"])
            continue
        event = json.loads(message["text"])
        events.append(event)
        assert event["type"] != "error", event
        if event["type"] == wanted:
            return events, audio


def stream(ws, pcm):
    for pos in range(0, len(pcm), CHUNK):
        ws.send_bytes(pcm[pos:pos + CHUNK])
        time.sleep(0.05)


def talk(ws, pcm):
    """Say something, then pause: the turn ends without any signal from the caller."""
    stream(ws, pcm + PAUSE)


def turn(ws, pcm):
    """One caller turn; returns (what STT heard, the agent's reply, last state, reply audio bytes)."""
    talk(ws, pcm)
    events, audio = read_until(ws, "agent_done")
    user = next(e for e in events if e["type"] == "user")
    agent = next(e for e in events if e["type"] == "agent")
    state = {}
    for e in events:
        if e["type"] == "state":
            state.update(e)
        if e["type"] == "summary":  # can arrive while the last reply is still streaming
            state["summary"] = e["text"]
    print(f"\n  caller: {user['text']!r}\n  agent:  {agent['text'][:70]!r}")
    return user["text"], agent["text"], state, audio


def start(ws):
    events, _ = read_until(ws, "config")
    cfg = events[-1]
    assert ".eu." in cfg["stt"]["host"] and ".eu." in cfg["tts"]["host"] and ".eu." in cfg["llm"]["host"]
    assert cfg["stt"]["model"] == config.STT_MODEL
    return cfg


def server_hangs_up(ws, timeout=10):
    """True if the server ends the connection itself, without the browser leaving first."""
    closed = threading.Event()

    def reader():
        while ws.receive()["type"] != "websocket.close":
            pass
        closed.set()

    threading.Thread(target=reader, daemon=True).start()
    return closed.wait(timeout)


def test_full_english_call(client, voice):
    with client.websocket_connect("/ws") as ws:
        start(ws)
        events, audio = read_until(ws, "agent_done")
        assert "Kalmo Charge" in [e for e in events if e["type"] == "agent"][0]["text"] and audio > 0
        # Word timings for the page, one per word of the line, in order
        words = events[-1]["words"]
        text = next(e["text"] for e in events if e["type"] == "agent")
        assert [w for w, _ in words] == text.split() and [t for _, t in words] == sorted(t for _, t in words)

        heard, reply, state, audio = turn(ws, voice("My charger won't start."))
        assert state["step"] == "ask_id" and audio > 0, (heard, reply)

        heard, reply, state, _ = turn(ws, voice("It's D E B E R, zero four one two."))
        assert state["charger_id"] == "DE-BER-0412", heard

        heard, reply, state, _ = turn(ws, voice("Yes, that's right."))
        assert state["step"] == "ask_fixed", (heard, reply)

        heard, reply, state, _ = turn(ws, voice("Yes, it's charging now."))
        assert state["step"] == "anything_else" and "anything else" in reply, (heard, reply)

        heard, reply, state, _ = turn(ws, voice("No, that's all. Thanks!"))
        assert state["step"] == "done", (heard, reply)
        assert state["steps_tried"] == ["remote restart of DE-BER-0412", "re-plug cable", "DE-BER-0412 charging again"]
        summary = state.get("summary") or read_until(ws, "summary")[0][-1]["text"]  # the LLM's ticket summary
        assert "DE-BER-0412" in summary, summary
        assert server_hangs_up(ws), "the call is over but its AssemblyAI sessions are still open"


def speak_over_greeting(ws, pcm, barge_in):
    """Talk while the greeting plays, like the browser: it reports that the agent is playing,
    and stops it on an interrupting partial. Returns the partials and the final "user" event."""
    start(ws)
    while not ws.receive().get("bytes"):  # the greeting has started
        pass
    events = []

    def reader():  # keeps reading while we "talk", as the browser does
        while True:
            message = ws.receive()
            if message.get("text"):
                events.append(json.loads(message["text"]))
                if events[-1]["type"] == "user":
                    return

    thread = threading.Thread(target=reader)
    thread.start()
    ws.send_text(json.dumps({"type": "playing", "on": True}))
    stream(ws, pcm)
    if barge_in:
        ws.send_text(json.dumps({"type": "barge_in"}))
        ws.send_text(json.dumps({"type": "playing", "on": False}))
    stream(ws, PAUSE)
    thread.join(15)
    return [e for e in events if e["type"] == "partial"], events[-1]


def test_backchannel_does_not_interrupt_and_is_ignored(client, voice):
    with client.websocket_connect("/ws") as ws:
        partials, user = speak_over_greeting(ws, voice("Yeah, mhm."), barge_in=False)
        assert partials and not any(p["interrupt"] for p in partials), partials
        assert user.get("ignored") == "backchannel", user


def test_real_words_interrupt_the_greeting(client, voice):
    with client.websocket_connect("/ws") as ws:
        partials, user = speak_over_greeting(ws, voice("Hi, my charger won't start."), barge_in=True)
        assert any(p["interrupt"] for p in partials), partials
        events, _ = read_until(ws, "agent_done")
        reply = next(e for e in events if e["type"] == "agent")["text"]
        assert "charger ID" in reply, reply


def test_german_call_hands_off_when_not_fixed(client, voice, caplog):
    caplog.set_level(logging.INFO)
    said = []
    with client.websocket_connect("/ws") as ws:
        start(ws)
        read_until(ws, "agent_done")  # greeting

        heard, reply, state, _ = turn(ws, voice("Hallo, meine Ladesäule startet nicht.", "de"))
        said.append(heard)
        assert state["language"] == "de" and state["step"] == "ask_id", (heard, reply)

        heard, reply, state, _ = turn(ws, voice("Die Nummer ist D E B E R, null vier eins zwei.", "de"))
        said.append(heard)
        assert state["charger_id"] == "DE-BER-0412", heard
        assert "Ist das richtig?" in reply

        heard, reply, state, _ = turn(ws, voice("Ja, richtig.", "de"))
        said.append(heard)
        assert state["step"] == "ask_fixed", (heard, reply)

        heard, reply, state, _ = turn(ws, voice("Nein, sie lädt immer noch nicht.", "de"))
        said.append(heard)
        assert state["handoff"]["reason"] == "still not charging after fix", (heard, reply)
        assert state["handoff"]["language"] == "de"
        summary = state.get("summary") or read_until(ws, "summary")[0][-1]["text"]
        assert summary and "DE-BER-0412" in summary, summary
        assert server_hangs_up(ws), "the call is over but its AssemblyAI sessions are still open"
    assert "intent=" in caplog.text
    assert not [text for text in said if text in caplog.text], "the caller's words were logged"
