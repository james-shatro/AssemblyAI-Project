# Kalmo demo voice agent

Take-home for AssemblyAI: a demo voice agent for Kalmo Charge's "charger won't start" call, in English and German.
The brief is kept locally in `brief.txt` and is not in the repo.
The design is in `docs/plan.md`, and the architecture summary is in `ARCHITECTURE.md`.
Build only the demo agent, not the Loom or the email reply.

## Constraints
- EU endpoints only: `streaming.eu.assemblyai.com`, `tts.eu.assemblyai.com`, `llmgw.eu.assemblyai.com`.
- Do not use the Voice Agent API.
- Keep the code small and easy to read.
- Never read, print or commit `.env`. Load the key with python-dotenv inside the code only.
- Never log or store what the caller says.
- Check current AssemblyAI docs (assemblyai-docs MCP and the assemblyai skill) before using a model name, parameter or endpoint. Do not rely on memory. Where the skill and the docs disagree, the docs win.
- If `docs/plan.md` conflicts with the brief or with what AssemblyAI supports, tell the user before changing it.
- Build one step at a time and stop after each step for review.

## How the code is organised
- Code owns the call (`agent.py`). The LLM (`llm.py`) only interprets the caller's turn and writes the ticket summary. It never writes what the agent says.
- Every spoken line lives in `lines.py`, in English and German. Change wording there, not in `agent.py`.
- Keyword rules always win on safety and the charger ID, and run the call alone if the LLM fails. Keep that fallback working.
- When behaviour changes, update `docs/plan.md`, `README.md` and `ARCHITECTURE.md` to match.

## Tests
- `.venv/bin/python -m pytest`: offline, fast, run after every change.
- `.venv/bin/python -m pytest -m live`: real EU calls, costs a little credit, run before a demo or after changing `llm.py`, `voice.py` or `server.py`.
