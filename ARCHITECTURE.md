# Kalmo Charge voice agent: architecture summary

## 1. Problem, solution and scope

Kalmo's driver hotline takes about 38,000 calls a month, averaging 3.5 minutes, and nights and weekends bring long waits.
The proposed solution is a voice agent that resolves first-line calls in German or English and hands off to a person when it can't, starting with a night-shift pilot.

The demo handles the most common call end to end: a driver whose charger won't start.
It greets the caller, captures and reads back the charger ID, checks the charger, fixes it remotely or hands off, and leaves a ticket with a summary for the colleague.
The charger lookup and the remote restart are mocked, and a browser with an open mic stands in for the phone line.

Speech-to-text, text-to-speech and the LLM all run on AssemblyAI's EU endpoints, so audio, transcripts and prompts are processed in the EU.
AssemblyAI does keep certain account and usage metadata in the US, so the full solution needs a security and contractual review before Kalmo's residency requirement can be guaranteed.

## 2. Architecture and conversation flow

```mermaid
flowchart LR
    B["Browser<br/>open mic + mute"] <-->|"audio + events"| S["server.py"]
    S --> A["agent.py + lines.py<br/>call steps, rules, every spoken line"]
    S <--> STT["Streaming STT<br/>streaming.eu.assemblyai.com"]
    S <--> LLM["LLM Gateway, Claude Haiku 5.5<br/>llmgw.eu.assemblyai.com"]
    S <--> TTS["Streaming TTS<br/>tts.eu.assemblyai.com"]
```

Each turn: speech-to-text finalises the caller's words, the LLM reads them into a fixed JSON shape, the code picks the next step and its pre-written line, and text-to-speech streams it back.
From the end of the caller's speech to the first audio of the reply took 0.57 to 0.78 seconds on a live call, with a median of 0.7 seconds.
A turn that ends in a charger ID took about 2 seconds, because the model waits in case more of the ID is coming.

![Conversation flow](docs/conversation-flow.png)

## 3. Key technical decisions

**Speech-to-text.**
`assemblyai-stt-3-7-realtime-agent`, AssemblyAI's streaming model for voice agents, on the EU data zone.
Its own turn detection (`balanced` mode) ends the caller's turn after a short pause once the sentence reads as complete, and holds it open while a charger ID is still being read out.
Each agent line is sent as `agent_context`, so short answers like "ja" or "zwo" transcribe well.
One vendor for speech-to-text, text-to-speech and the LLM means one EU data zone and one contract for Katrin to review, rather than two or three.

**Text-to-speech.**
`assemblyai-tts-1-1` with one German voice that also speaks English, so a language switch still sounds like the same person.
Every line is pre-written in both languages, following AssemblyAI's TTS prompting guide, and charger IDs are read in groups like a phone number ("DE-BER-04-12").

**LLM.**
Claude Haiku 5.5 on the EU LLM Gateway, which processes and stores prompt data in the EU.
It only interprets the caller's turn into a strict JSON schema and never writes what the agent says, so a small, fast model is enough, and every spoken word stays reviewable.
No tool calling: the code owns every action, which keeps the call predictable.
It read all 19 turns in the live test set correctly, and costs about $50 a month at Kalmo's volume.

**Conversation management.**
The code owns the call as a set of steps, and the LLM gets the last six lines of the call as context, so corrections like "the last letter is R, not N" work.
Keyword rules read every turn too: they always win on safety words and the charger ID, and if the LLM takes over 3 seconds or fails, the call carries on with the rules alone.

**Language.**
The application decides the reply language, not the speech services.
The LLM reports which language each turn is in from its words, an explicit request ("Sprechen Sie Deutsch?") switches at once, and the agent then speaks through its English or German TTS session without losing its place in the call.
Speech-to-text's own language detection is used only if the LLM is unavailable.
It is a per-turn guess from the audio, and in testing a short English turn right after a German one came back as German.

**Interruptions.**
The agent stops when the live transcript shows two or more real words or a clear stop word, so "mhm" or "ja genau" said over it doesn't cut it off.
If the caller interrupted the ID read-back, a "yes" isn't trusted and the ID is read again, and the safety message can't be interrupted.
With an open mic, the agent's own voice can leak back from the speakers, so a turn that is mostly words of the line being played is treated as echo and ignored.
On a phone line this matters less, because the caller's handset cancels most of it.

**Escalation.**
The agent hands over at once for danger (smoke, sparks, a damaged cable), when the caller asks for a person, or when they need something it can't do (billing, a cable stuck in the car, can't read the sticker).
It hands over after trying when the fix doesn't work, an ID isn't found twice, or the caller isn't understood three times.
Every handoff carries a ticket: reason, charger ID, language, the caller's words, steps tried and an LLM-written summary.

**Data.**
The demo writes nothing to disk, and the server log holds only each turn's intent and latency.
AssemblyAI offers zero retention of audio, transcripts and LLM inputs and outputs for accounts opted out of model training, keeping only metadata for billing.
Account and usage data are stored in the US, and support staff outside the EU may see data if Kalmo asks for help debugging.

## 4. Limitations, production and cost

| | Implemented in the demo | Proposed for production |
| --- | --- | --- |
| Call channel | Browser, open mic with automatic end-of-turn detection | Phone line through an EU telephony provider, same turn detection |
| Charger status and fix | Mocked lookup and restart | Kalmo's charger backend API |
| Handoff | Ticket on screen | Warm transfer, ticket in Kalmo's helpdesk |
| Scope | Charger won't start, English and German, German IDs | Charging card and billing calls, Austrian IDs, Dutch after checking model support |
| Data | Nothing stored | Zero retention at AssemblyAI, tickets in Kalmo's EU systems |
| Quality | 78 offline tests, live tests on the EU services | An evaluation set of real anonymised calls |

**Running it in Frankfurt.**
AssemblyAI's streaming speech-to-text can be self-hosted in Kalmo's data centre under a commercial agreement.
The self-hosting docs cover speech-to-text only, so text-to-speech and the LLM would need a separate plan; the LLM's job is small enough for a self-hosted open model.

**Cost** at list prices (December 2026), for all 38,000 calls a month, not only the first-line ones:

| Part | Price | Monthly estimate |
| --- | --- | --- |
| Streaming STT | $0.45 per session hour, same in the EU | about $1,000 |
| TTS | $15 per million characters, same in the EU (about 1,200 per call) | about $680 |
| LLM Gateway, Haiku 5.5 | $0.10 / $0.50 per million tokens, plus 10% in the EU | about $50 |
| **Total** | | **about $1,700** |

A night-shift pilot would cost a fraction of this, and volume pricing is available from AssemblyAI sales.
