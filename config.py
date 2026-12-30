"""Every AssemblyAI endpoint and model the agent uses, in one place. EU only."""

import os

import assemblyai as aai
from dotenv import load_dotenv

STT_HOST = "streaming.eu.assemblyai.com"
TTS_BASE_URL = "https://tts.eu.assemblyai.com"
LLM_BASE_URL = "https://llmgw.eu.assemblyai.com"

STT_MODEL = "assemblyai-stt-3-7-realtime-agent"
LLM_MODEL = "claude-haiku-5-5"
TTS_VOICE = "aai-horstpeter"  # a German voice; it speaks English too, so both languages sound like one person
TTS_VOICES = {  # reply language -> (TTS language, voice)
    "en": ("english", TTS_VOICE),
    "de": ("german", TTS_VOICE),
}


def setup():
    """Load the API key from .env and point the SDK at the EU hosts."""
    load_dotenv()
    key = os.environ.get("ASSEMBLYAI_API_KEY")
    if not key:
        raise SystemExit("ASSEMBLYAI_API_KEY is not set in .env")
    aai.settings.api_key = key
    aai.settings.tts_base_url = TTS_BASE_URL
    aai.settings.llm_gateway_base_url = LLM_BASE_URL
