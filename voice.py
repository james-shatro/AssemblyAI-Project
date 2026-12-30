"""Speech-to-text and text-to-speech sessions on AssemblyAI's EU hosts.

One STT session lasts the whole call, and AssemblyAI decides when each of the
caller's turns has ended (balanced mode). Two TTS sessions, English and
German, stay open and are reused for every reply. The SDK runs both on its
own threads; callbacks here are called from those threads.
"""

import threading

import assemblyai as aai
from assemblyai.streaming.v3 import (
    BeginEvent,
    RealTimeError,
    RealTimeEvents,
    RealTimeParameters,
    RealTimeTranscriber,
    RealTimeTranscriberOptions,
    TurnEvent,
)

from config import STT_HOST, STT_MODEL, TTS_VOICES

STT_SAMPLE_RATE = 16000  # what the browser sends
STT_CHUNK = STT_SAMPLE_RATE * 2 // 20        # 50 ms of 16-bit PCM per message
TTS_SAMPLE_RATE = 24000  # what the browser plays
SURE = 0.6  # a partial's words are shown up to the first one the model is less sure of than this


def steady_words(words):
    """The start of a partial that the model is sure of. The newest words are often
    a guess that the next partial corrects, so they wait until they firm up."""
    shown = []
    for word in words or []:
        if word.confidence < SURE:
            break
        shown.append(word.text)
    return " ".join(shown)


class Listener:
    """The caller's side: streaming STT with automatic turn detection."""

    def __init__(self, on_partial, on_final, on_error):
        self.model = None
        self.begun = threading.Event()
        self.buffer = bytearray()
        self.client = RealTimeTranscriber(
            RealTimeTranscriberOptions(api_host=STT_HOST), api_key=aai.settings.api_key
        )
        self.client.on(RealTimeEvents.Begin, self._on_begin)
        self.client.on(RealTimeEvents.Turn, lambda _, e: self._on_turn(e, on_partial, on_final))
        self.client.on(RealTimeEvents.Error, lambda _, e: on_error(f"Speech-to-text: {e}"))

    def open(self):
        self.client.connect(RealTimeParameters(
            sample_rate=STT_SAMPLE_RATE,
            speech_model=STT_MODEL,
            # A turn ends after a short pause once the sentence reads as complete, and is
            # held open while an ID is still being read out ("DE BER... 04 12").
            mode="balanced",
            language_detection=True,  # each final turn reports en/de and a confidence
        ))
        if not self.begun.wait(10):
            raise RuntimeError("Speech-to-text session did not start")

    def _on_begin(self, _, event: BeginEvent):
        self.model = event.configuration.model if event.configuration else None
        self.begun.set()

    def _on_turn(self, event: TurnEvent, on_partial, on_final):
        if event.end_of_turn:
            on_final(event.transcript.strip(), event.language_code, event.language_confidence)
        else:
            on_partial(event.transcript, steady_words(event.words))

    def send(self, pcm):
        """Forward caller audio in 50 ms messages, whatever size it arrives in."""
        self.buffer += pcm
        while len(self.buffer) >= STT_CHUNK:
            self.client.stream(bytes(self.buffer[:STT_CHUNK]))
            del self.buffer[:STT_CHUNK]

    def set_context(self, agent_line):
        """Tell STT what the agent just asked, so short answers ("ja", "zwo") transcribe better."""
        self.client.update_configuration(agent_context=agent_line)

    def keep_alive(self):
        self.client.keep_alive()

    def close(self):
        self.client.disconnect(terminate=True)


class Speaker:
    """The agent's side: one TTS session per language, reused for every reply.

    Word timings (WordBoundaries) come after a reply's audio has all arrived,
    which is about a tenth of the way into playing it, so the page can still
    show each word as it is spoken.
    """

    def __init__(self):
        self.sessions = {
            lang: aai.TTSSession(
                aai.TTSConfig(voice_id=voice, language=language, sample_rate=TTS_SAMPLE_RATE),
                word_boundaries=True,
            )
            for lang, (language, voice) in TTS_VOICES.items()
        }
        self.timings = {}  # (lang, flush_id) -> WordBoundaries event
        self.timed = threading.Condition()
        for lang, session in self.sessions.items():
            session.on(aai.TTSEvents.WordBoundaries, lambda e, lang=lang: self._on_words(lang, e))
        self.last = None   # (lang, flush_id) of the last reply

    def open(self):
        for session in self.sessions.values():
            session.connect()

    def speak(self, lang, text):
        """Yield the reply's audio (16-bit PCM)."""
        session = self.sessions[lang]
        session.generate(text)  # every line is far under the 2,000-character limit
        self.last = (lang, session.flush())
        yield from session.audio(self.last[1])

    def _on_words(self, lang, event):
        with self.timed:
            self.timings[(lang, event.flush_id)] = event
            self.timed.notify_all()

    def words(self, timeout=2.0):
        """[word, start_ms] for each word of the last reply, from the start of its audio,
        or None if the timings don't come (they are best effort)."""
        with self.timed:
            self.timed.wait_for(lambda: self.last in self.timings, timeout)
            event = self.timings.pop(self.last, None)
        if event is None:
            return None
        return [[w.word, w.start - event.audio_start_ms] for w in event.words]

    def keep_alive(self):
        for session in self.sessions.values():
            session.keep_alive()

    def close(self):
        for session in self.sessions.values():
            session.close()
