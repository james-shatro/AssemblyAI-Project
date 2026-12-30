"""The LLM layer. Offline tests stub the gateway; `pytest -m live` calls it for real."""

import asyncio

import pytest

import llm
from agent import Agent


def test_parse_keeps_valid_fields():
    u = llm.parse('{"intent": "wont_start", "charger_id": "DE-BER-0412", "answer": "yes", "language_request": "de"}')
    assert (u.intent, u.charger_id, u.answer, u.language_request) == ("wont_start", "DE-BER-0412", "yes", "de")


def test_parse_drops_off_schema_values():
    u = llm.parse('{"intent": "chat", "charger_id": "AT-VIE-0033", "answer": "maybe", "language_request": "fr"}')
    assert (u.intent, u.charger_id, u.answer, u.language_request) == ("unclear", None, None, None)


class SlowLLM(llm.LLM):
    def __init__(self):
        pass

    async def _ask(self, text, history):
        await asyncio.sleep(llm.TIMEOUT_SECONDS + 1)


class BrokenLLM(llm.LLM):
    def __init__(self):
        pass

    async def _ask(self, text, history):
        raise ConnectionError("gateway down")


@pytest.mark.parametrize("cls", [SlowLLM, BrokenLLM])
def test_slow_or_broken_llm_falls_back_to_rules(cls, monkeypatch):
    monkeypatch.setattr(llm, "TIMEOUT_SECONDS", 0.1)
    assert asyncio.run(cls().understand("my charger won't start")) is None
    agent = Agent()
    agent.start()
    agent.handle("my charger won't start", llm=None)
    assert agent.step == "ask_id"


# --- Live: real calls to the EU LLM Gateway ---------------------------------

LIVE_TURNS = [
    ("What can I help you with today?",
     "Hi, I'm at the Kaufland car park and the charger does nothing when I plug in", "intent", "wont_start"),
    ("What can I help you with today?", "Meine Ladekarte wird nicht erkannt", "intent", "other_issue"),
    ("Please tell me the charger ID.", "Ähm, Dora Emil Berta Emil Richard, null vier eins zwo", "charger_id", "DE-BER-0412"),
    ("Is it charging now?", "Hmm, the light is green and the car says charging", "answer", "yes"),
    ("Is it charging now?", "There's a weird burning smell coming from the plug", "intent", "safety"),
    ("What can I help you with today?", "Können wir bitte auf Deutsch weitermachen?", "language_request", "de"),
    ("What can I help you with today?", "Can you recommend a good restaurant nearby?", "intent", "off_topic"),
    ("What can I help you with today?", "Hi, how are you doing?", "intent", "smalltalk"),
    ("Please tell me the charger ID.", "I don't have my glasses with me, I can't read the code", "intent", "needs_human"),
    ("Is it charging now?", "Sorry, can you say that again?", "intent", "repeat"),
    ("Is it charging now?", "Hang on, it's still starting up", "intent", "wait"),
    ("Is it charging now?", "Oh no, sorry, I gave you the wrong number earlier", "intent", "wrong_id"),
    ("Is it charging now?", "I don't know, the light is blinking blue", "answer", None),
    ("Is it charging now?", "It's charging, but really slowly", "answer", "yes"),
    ("What can I help you with today?", "Sprechen Sie Deutsch?", "language_request", "de"),
    ("Wie kann ich Ihnen heute helfen?", "Um, yeah, my charger isn't working.", "language", "en"),
    ("What can I help you with today?", "Am I talking to a real person?", "intent", "about_agent"),
    ("Is there anything else I can help you with?", "Yes, actually", "answer", "yes"),
    ("Would you like to just use that one? Otherwise I can put you through to a colleague.",
     "Sure, I'll move over to that one", "answer", "yes"),
]


@pytest.mark.live
def test_live_llm_reads_turns():
    import config
    config.setup()

    async def run():
        model = llm.LLM()
        try:
            return [await model.understand(text, [("agent", line)]) for line, text, _, _ in LIVE_TURNS]
        finally:
            await model.aclose()

    results = asyncio.run(run())
    for (_, text, field, expected), u in zip(LIVE_TURNS, results):
        assert u is not None, f"LLM failed on {text!r}"
        assert getattr(u, field) == expected, f"{text!r}: {field}={getattr(u, field)!r}"


@pytest.mark.live
def test_live_llm_uses_the_call_so_far_and_writes_a_summary():
    import config
    config.setup()
    history = [
        ("agent", "What can I help you with today?"),
        ("caller", "My charger won't start"),
        ("agent", "Okay, so first, please tell me the charger ID."),
    ]

    async def run():
        model = llm.LLM()
        try:
            stuck = await model.understand("My cable is stuck in the car and won't come out", history)
            summary = await model.summarize(history + [("caller", "My cable is stuck in the car")],
                                            "handed to a colleague, reason: cable stuck in the car")
            return stuck, summary
        finally:
            await model.aclose()

    stuck, summary = asyncio.run(run())
    assert stuck.intent == "needs_human" and stuck.note, stuck  # always a reason for the ticket
    assert summary and "cable" in summary.lower(), summary
