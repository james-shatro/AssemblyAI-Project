# Plan: Kalmo Charge demo voice agent

## Goal
A demo voice agent for Kalmo's most common hotline call: a driver whose charger won't start.
It speaks German and English, fixes what it can, and hands off to a person when it can't.
It's a demo for a sales process (the AssemblyAI take-home brief), so it must be small, easy to read and reliable on a live call.
Build only the agent, not the Loom or the email reply.

## Constraints
- EU endpoints only: `streaming.eu.assemblyai.com`, `tts.eu.assemblyai.com`, `llmgw.eu.assemblyai.com`.
- Don't use the Voice Agent API: build the loop from streaming STT, LLM Gateway and streaming TTS.
- Use the AssemblyAI Python SDK for all three services.
- Check model names, parameters and endpoints in the current AssemblyAI docs, not from memory.
- The API key lives in `.env`, loaded with python-dotenv inside the code. Never read, print or commit it.
- Store no audio or transcripts, and never log what the caller says.
- Build one step at a time, with a test for each step, and stop for review after each one.

## Call flow
1. Greet in English, with one short German sentence saying German is fine too, and ask "What can I help you with today?".
   Don't make the caller pick a language.
2. Listen to the problem.
   Small talk ("hi, how are you?") gets a friendly reply and the question again, not "I can only help with chargers".
3. For a charger that won't start, say sorry and ask for the charger ID, with where to find it but no example ID, to keep it short.
   If the ID came with the problem, skip straight to the read-back.
4. Read the ID back and ask if it's right.
   Only the first ID of the call is read back; a corrected or second ID is checked straight away, and later lines say "that charger", to keep the call short.
   Read it in short groups, like a phone number: "DE-BER-04-12".
   Check the TTS docs for the format that gives short pauses between groups, and check by transcribing the agent's own audio that no character is dropped.
5. Check the charger (mocked) and go straight to the result, with no "let me check that for you".
6. Stuck session: say it was restarted remotely, ask the driver to re-plug, and ask "Is it charging now?".
   - Yes: "Great, it's charging!", then "Is there anything else I can help you with?".
   - "Yes, but slowly": still resolved, say it should speed up in a few minutes, and note it on the ticket.
   - Unsure ("the light is blinking blue"): ask one follow-up, whether the car's display says it's charging.
   - No: hand off.
7. Hardware fault: say it needs a technician, say the charger right next to it works, and ask whether they'd like to use that one or speak to a colleague.
   - Uses it: report the fault, resolved, then "anything else?".
   - Wants a person: hand off.
8. ID not found: "I can't find that charger. Are you sure that's the right ID? Could you read it again?".
   A second unknown ID, or "yes, I'm sure", gets "still no luck" and a handoff.
9. "Anything else?":
   - Another charger ("my partner's one isn't working either") gets a short "Sure, what's the ID of that charger?", not the full where-to-find-it line.
   - "Yes, actually" gets "What else can I help you with?".
   - Billing or another topic hands off.
   - "No thanks", "thanks, bye" or "nein danke" says goodbye and ends the call.

## At any point in the call
- Smoke, sparks, fire, burning, a damaged cable: urgent safety message (step away, call 112) and an urgent handoff.
  This message can't be interrupted.
- The caller asks for a person: hand off.
- The caller needs something the script can't do (can't read the ID, cable stuck in the car, accessibility, very upset): hand off, with the reason on the ticket.
- Billing, charging card or app at the start of the call: hand off.
- "Are you a robot?": say it's Kalmo's automated assistant and a colleague is available any time, then repeat the current question.
- "Sorry, say that again?": repeat the last reply.
- "Hang on" or "it's still starting": "take your time", and keep the question for later.
- A different charger ID, or "that was the wrong number", at the read-back or after the fix: check that ID (no second read-back).
  Reading the same ID again at the read-back counts as yes.
- Not understood: re-ask with a short line per step, not the whole question again.
  Part of an ID ("BER something, 0412") gets "I got part of that, could you read the whole ID?".
  After two failed turns in a row (one shared counter, reset when the call moves forward), the third hands off.
- Speech-to-text fails: say there's a technical problem and hand off.

## Language
- Reply in the language the caller is speaking, English or German, and keep the call step when it changes.
- The LLM decides the language of each turn from the words.
  Speech-to-text language detection is only a fallback, when the LLM is unavailable, and then only on 3+ words with confidence 0.25 or more.
  Reason: STT can label a clearly English turn as German right after a German one.
- An explicit request ("Do you speak German?", "back to English please") switches, and gets "Yes, of course!" / "Ja, natürlich!" plus the current question.
- Every agent line is pre-written in both languages, in `lines.py`.

## Voice
- STT: `assemblyai-stt-3-7-realtime-agent`, one session per call, `mode="balanced"`, `language_detection=True`.
  Automatic turn detection: the open mic streams for the whole call, and STT ends a turn after a short pause once the sentence reads as complete.
  Entity-aware endpointing holds a turn open while a charger ID is still being read out (up to 1280 ms of silence).
  The page's mute button sends silence instead of mic audio, so the presenter can talk over the demo.
  Buffer audio into 50 ms messages, because the API refuses messages under 20 ms.
  Send each agent line as `agent_context`, so short answers transcribe well.
- TTS: `assemblyai-tts-1-1`, one German voice for both languages (`aai-horstpeter`), so a language switch sounds like the same person.
  One TTS session per language, opened at the start of the call and reused, because `language` is per session.
  Stream the audio to the browser as it arrives.
- Write lines for the ear, following the TTS prompting guide: commas and "..." for short pauses, soft openings ("Okay, so...", "Right,"), one light filler at most.
  Don't say "colleague" twice in one reply.

## Interruption
- Only the caller's words stop the agent, not noise or muting.
- Every partial transcript carries an `interrupt` flag, set when it has 2+ words that aren't a backchannel, or one clear stop word ("stop", "wait", "no", "sorry", "nein", "halt", "moment").
  Early partials are rough, so a single word like "you" must not count.
- Backchannels ("yeah", "mhm", "okay", "ja genau") said over the agent don't interrupt it, and the turn is ignored and greyed out in the chat.
- The page tells the server when the agent's audio is playing, so a turn that started over the agent is known.
- Echo: with an open mic, the agent's own line can come back through the speakers.
  While it plays, a partial or final that is mostly (70%+) words of that line is ignored: no barge-in, no turn.
  Headphones avoid it altogether.
- If the caller cut off the ID read-back, don't accept a "yes": read the ID again.
- If the caller speaks again before the agent has answered, answer the newer turn only.

## LLM
- Claude Haiku 5.5 (`claude-haiku-5-5`) on the EU LLM Gateway, `reasoning_effort="low"`, a 3-second timeout, strict JSON schema output.
- It only interprets the caller's latest turn, with the last 6 lines of the call as context.
  It never writes what the agent says.
- Schema: `intent`, `charger_id`, `answer` (yes / no / null), `language_request`, `language`, `note`.
  Intents: wont_start, other_issue, smalltalk, off_topic, safety, human, about_agent, needs_human, wrong_id, repeat, wait, unclear.
  `note` is required for needs_human, and becomes the handoff reason.
  `answer` is null when the caller is unsure.
- The LLM writes the charger ID as the characters it heard ("D E B E R 0 4 1 2"), and code builds the ID.
  Don't give it an example ID from the mock data, or it may copy it.
- Keyword rules read every turn too.
  The LLM's reading wins, except that rules always catch safety words and the charger ID.
  If the LLM is slow or fails, the call runs on the rules alone.
- Deterministic parsing of IDs in code: spoken digits in both languages, "oh" as zero, teens like "twelve", German letter names ("de e be e er"), and DE said as one word.
- At the end of every call, one more LLM request writes a 1-2 sentence English summary for the ticket.
  Facts from the call only, IDs written as DE-BER-0412.

## Mocked data
| Charger ID | Status | What happens |
| --- | --- | --- |
| DE-BER-0412 | Stuck session | Remote restart and re-plug |
| DE-MUC-0107 | Hardware fault | Offer DE-MUC-0108 next to it, or a colleague |
| DE-MUC-0108 | Stuck session | Fixable, in case the caller moves there and it won't start either |
| Anything else | Not found | One more try, then a handoff |

The remote restart, the fault report and the handoff are mocked too.
Only German chargers (DE-...).

## Demo page
- One plain HTML page, single column, no framework.
- Header with a simple Kalmo logo, and a chat card: both sides of the conversation, ignored backchannels, and a speaking indicator.
- The caller's words appear as they talk, in plain text, and the final transcript replaces them when the turn ends.
  Only the words STT is sure of are shown (confidence 0.6 or more, up to the first word below it), so its early guesses never flash up.
- The agent's words appear as they are spoken, timed by TTS word boundaries (`word_boundaries=True`), which arrive shortly after a reply starts playing.
  If the timings don't come (they are best effort), the whole line is shown; if the caller interrupts, the line stops where the agent was cut off.
- A round mute button (M works too) with a level ring that follows the voice, a hint line, and Start / New call.
  The call starts unmuted; muted, the button turns red with a crossed-out mic.
- No language label under the caller's messages, no step tracker, no stats, no endpoint panels.
- When the call ends, an outcome ticket under the chat:
  - green "Resolved by the agent", or amber "Handed to a colleague", or red "Urgent: handed to a colleague";
  - the LLM summary at the top (shown as "Writing a summary..." until it arrives);
  - reason, charger ID, language, the caller's words, status and steps tried (charger IDs in the steps).

## Files
- `config.py`: endpoints, models, voice, and setup (key from `.env`, SDK pointed at the EU hosts).
- `voice.py`: the STT and TTS sessions.
- `lines.py`: every spoken line, English and German.
- `agent.py`: call steps, rules, ID parsing, mocked lookup. No network calls.
- `llm.py`: turn reading and ticket summary.
- `server.py`: FastAPI, one WebSocket per call, ties it together; hangs up and closes the AssemblyAI sessions when the call ends.
- `static/index.html`: the page.

## Tests
- Offline (`pytest`): every flow and edge case above as scripted calls through `agent.py`, plus rules, ID parsing, backchannels and the LLM fallback.
- Live (`pytest -m live`): real LLM readings of tricky turns, and full spoken calls through the server using TTS audio as the caller (English resolved, German handoff, backchannel ignored, real words interrupt), checking the summary arrives.
- By voice: the scenarios in the README.

## Not doing
- Phone integration.
- Other call types, Austrian IDs or Dutch.
- A database, login or frontend framework.
