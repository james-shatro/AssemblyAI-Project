"""Claude on AssemblyAI's EU LLM Gateway: reads each caller turn, and writes the ticket summary.

The LLM only interprets what the caller said. It never writes the agent's
spoken reply: code picks the next step and the pre-written line. If the LLM
is slow or fails, the agent carries on with its rules.
"""

import asyncio
import json
import logging

import assemblyai as aai

from agent import INTENTS, Understanding, parse_charger_id
from config import LLM_MODEL

TIMEOUT_SECONDS = 3
SUMMARY_TIMEOUT_SECONDS = 6
HISTORY_TURNS = 6  # earlier lines of the call sent as context

SYSTEM = """You read one turn of a phone call to the driver hotline of Kalmo Charge, an EV charging network in Germany.
The caller speaks English or German. The text comes from speech-to-text and may contain errors.
You get the last few lines of the call for context. Read only the caller's latest turn.
Fill in the JSON schema:
- intent: "safety" for smoke, sparks, fire, a burning smell, melting, a damaged cable or an electric shock.
  "human" if the caller asks to speak to a person.
  "about_agent" if the caller asks whether they are talking to a person, a bot or an AI.
  "needs_human" if the caller can't go on with the call or needs something this script can't do, e.g. they can't read or find the charger ID, need accessibility help, have a car-specific error, or are very upset.
  "wrong_id" if the caller says the charger ID they gave earlier was wrong, without giving a new one.
  "repeat" if the caller asks the agent to say its last message again.
  "wait" if the caller asks for a moment, or says the charger is still starting.
  "wont_start" if the caller says a charger won't start, won't charge or isn't working.
  "other_issue" for any other Kalmo charging matter: bills, prices, refunds, a charging card or the app.
  "smalltalk" for greetings and pleasantries such as hello or how are you, with no request.
  "off_topic" for a request that has nothing to do with charging an electric car.
  "unclear" for anything else, including plain answers such as yes, no or an ID.
  Prefer the most specific intent. A caller giving a new charger ID is "unclear" with charger_id filled in.
- charger_id: if the caller reads out a charger ID, write the letters and digits they said as plain characters, in order, e.g. "D E K O E 0 3 3 1".
  Turn spelling-alphabet words, German letter names and spoken digits into characters: "Dora Emil Kaufmann Otto Emil null drei drei eins", "Delta Echo Kilo Oscar Echo zero three three one" and "de ka oh e oh three three one" are all "D E K O E 0 3 3 1".
  Never add, guess or reorder characters. Otherwise null.
- answer: "yes" or "no" only if the caller clearly answers the agent's yes/no question. "It's charging now" and "it's charging, but slowly" are yes, "still nothing" is no.
  null if the caller is unsure, doesn't know, or only describes something, e.g. "I don't know, the light is blinking blue".
  To "Is there anything else?", "yes, actually" or "one more thing" is yes, and "no thanks, that's all" is no. To "Would you like to use that one?", "I'll go to the other one" is yes and "I'd rather talk to someone" is "human".
- language_request: "en" or "de" only if the caller asks the agent to speak English or German, e.g. "Sprechen Sie Deutsch?". Otherwise null.
- language: the language the caller's latest turn is spoken in, "en" or "de". null if it is too short to tell, e.g. "ok", "mhm" or only a charger ID.
- note: always fill it for "needs_human": a few words in English on why, for the colleague taking over, e.g. "caller can't read the charger ID" or "cable stuck in the car". Otherwise null."""

SUMMARY = """You write the ticket for a phone call to the driver hotline of Kalmo Charge, an EV charging network in Germany.
Write one or two short sentences in English for the colleague who reads the ticket.
Say what the driver needed, the charger ID if one was confirmed (the agent reads IDs in short groups such as "DE-BER-04-12": write them as DE-BER-0412), what the agent did, and how the call ended.
Only state facts from the call. Leave out anything that wasn't said, and don't mention the agent passing details on.
Plain text only, no greeting, no lists."""

SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "charger_id": {"type": ["string", "null"]},
        "answer": {"anyOf": [{"type": "string", "enum": ["yes", "no"]}, {"type": "null"}]},
        "language_request": {"anyOf": [{"type": "string", "enum": ["en", "de"]}, {"type": "null"}]},
        "language": {"anyOf": [{"type": "string", "enum": ["en", "de"]}, {"type": "null"}]},
        "note": {"type": ["string", "null"]},
    },
    "required": ["intent", "charger_id", "answer", "language_request", "language", "note"],
    "additionalProperties": False,
}

log = logging.getLogger(__name__)


class LLM:
    def __init__(self):
        self.gateway = aai.AsyncLLMGateway()

    async def understand(self, text, history=()):
        """Read the caller's latest turn. history is the call so far as (who, text) pairs.
        Returns an Understanding, or None if the LLM is slow or fails."""
        try:
            completion = await asyncio.wait_for(self._ask(text, history), TIMEOUT_SECONDS)
            return parse(completion.choices[0].message.content)
        except Exception as e:  # timeout, network, bad JSON: the rules take over
            log.warning("LLM failed, using rules only: %r", e)
            return None

    async def _ask(self, text, history):
        call = transcript(history[-HISTORY_TURNS:])
        return await self.gateway.chat.completions.create(
            model=LLM_MODEL,
            max_tokens=400,
            reasoning_effort="low",  # lowest Haiku 5.5 accepts; keeps it ~0.6 s
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"The call so far:\n{call}\n\nCaller's latest turn: {text}"},
            ],
            response_format={"type": "json_schema", "json_schema": {"name": "turn", "schema": SCHEMA, "strict": True}},
        )

    async def summarize(self, history, outcome):
        """One or two sentences for the ticket, or None if the LLM is slow or fails."""
        try:
            completion = await asyncio.wait_for(self.gateway.chat.completions.create(
                model=LLM_MODEL,
                max_tokens=400,
                reasoning_effort="low",
                messages=[
                    {"role": "system", "content": SUMMARY},
                    {"role": "user", "content": f"The call:\n{transcript(history)}\n\nOutcome: {outcome}"},
                ],
            ), SUMMARY_TIMEOUT_SECONDS)
            return completion.choices[0].message.content.strip() or None
        except Exception as e:
            log.warning("LLM summary failed: %r", e)
            return None

    async def aclose(self):
        await self.gateway.aclose()


def transcript(history):
    return "\n".join(f"{who.capitalize()}: {text}" for who, text in history) or "(nothing yet)"


def parse(content):
    """Turn the model's JSON into an Understanding, dropping anything off-schema."""
    data = json.loads(content)
    u = Understanding()
    if data.get("intent") in SCHEMA["properties"]["intent"]["enum"]:
        u.intent = data["intent"]
    if data.get("answer") in ("yes", "no"):
        u.answer = data["answer"]
    if data.get("language_request") in ("en", "de"):
        u.language_request = data["language_request"]
    if data.get("language") in ("en", "de"):
        u.language = data["language"]
    u.charger_id = parse_charger_id(data.get("charger_id") or "")
    if u.intent == "needs_human" and isinstance(data.get("note"), str):
        u.note = data["note"][:120]
    return u
