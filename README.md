# Kalmo Charge voice agent demo

A voice agent for Kalmo Charge's most common hotline call: a driver whose charger won't start.
It speaks English and German, fixes what it can, and hands off to a person when it can't.
Speech-to-text, text-to-speech and the LLM all run on AssemblyAI's EU endpoints.

- [ARCHITECTURE.md](ARCHITECTURE.md): decisions, data handling, cost and the production plan.
- [docs/conversation-flow.png](docs/conversation-flow.png): the conversation flow at a glance.
- [docs/plan.md](docs/plan.md): the full build plan.

## Run it

You need Python 3.11+, Chrome, a microphone and an AssemblyAI API key.
LLM Gateway is not covered by the free credits, so the account needs a funded balance.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Create a file called `.env` in this folder with one line, `ASSEMBLYAI_API_KEY=your-key`.
Then start the server:

```bash
.venv/bin/python server.py
```

Open http://localhost:8000 in Chrome, press **Start call** and allow the microphone.
Then just talk: the mic stays open, and the agent replies when you pause, as on a phone call.
To interrupt the agent, talk over it: it stops for real words, not for "yeah" or "mhm".
The button mutes you (or press M), so you can talk without the agent hearing.
Use headphones, so the agent doesn't hear itself through the speakers.

## Things to try

| Charger ID | Mocked status | What happens |
| --- | --- | --- |
| DE-BER-0412 | An old session is stuck | Remote restart, re-plug, "Is it charging now?" |
| DE-MUC-0107 | Hardware fault | Offers DE-MUC-0108 next to it, or a colleague |
| Anything else | Not found | "Are you sure that's the right ID?", then a colleague |

- "Sprechen Sie Deutsch?", then carry on in either language.
- "No, the last letter is R" at the read-back.
- At "anything else?": "my partner's charger DE MUC 0107 won't start either".
- "Am I talking to a real person?", "there's smoke", or a billing question.

## How it works

The code owns the call: its steps, the mocked charger lookup, and every spoken line, pre-written in English and German.
Claude Haiku 5.5 only interprets what the caller said, and keyword rules take over if it is slow or fails.
AssemblyAI's speech-to-text decides when the caller has finished, and replies start about 0.7 seconds after they stop speaking.
The charger lookup, the remote restart and the handoff are mocked, and the browser stands in for a phone line.
See [ARCHITECTURE.md](ARCHITECTURE.md) for the details.

| File | What it does |
| --- | --- |
| `server.py` | One WebSocket per call ties speech-to-text, the agent, the LLM and text-to-speech together |
| `agent.py` | Call steps, keyword rules, charger ID parsing, mocked status (no network calls) |
| `lines.py` | Everything the agent says, in English and German |
| `llm.py` | Reads each caller turn, and writes the ticket summary |
| `voice.py` | Speech-to-text and text-to-speech sessions |
| `config.py` | All endpoints, models and the voice, EU only |
| `static/index.html` | The demo page |

## Tests

```bash
.venv/bin/python -m pytest              # offline: every call flow and edge case
.venv/bin/python -m pytest -m live      # real EU calls, including full spoken calls in English and German
```
