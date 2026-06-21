"""Deepgram — text-to-speech and audio transcription."""
import uuid
import re
import requests
from pathlib import Path
from config import config


VOICES = {
    "aura-asteria-en": {"name": "Asteria", "gender": "female", "style": "professional"},
    "aura-luna-en": {"name": "Luna", "gender": "female", "style": "warm"},
    "aura-stella-en": {"name": "Stella", "gender": "female", "style": "conversational"},
    "aura-athena-en": {"name": "Athena", "gender": "female", "style": "authoritative"},
    "aura-hera-en": {"name": "Hera", "gender": "female", "style": "confident"},
    "aura-orion-en": {"name": "Orion", "gender": "male", "style": "professional"},
    "aura-arcas-en": {"name": "Arcas", "gender": "male", "style": "warm"},
    "aura-perseus-en": {"name": "Perseus", "gender": "male", "style": "authoritative"},
    "aura-angus-en": {"name": "Angus", "gender": "male", "style": "conversational"},
    "aura-orpheus-en": {"name": "Orpheus", "gender": "male", "style": "deep"},
}


_DG_MAX_CHARS = 1900  # Deepgram hard limit is 2000; keep margin


def _split_text(text: str, max_chars: int = _DG_MAX_CHARS) -> list[str]:
    """Split text into chunks ≤ max_chars, breaking on sentence boundaries."""
    # Split on sentence-ending punctuation followed by whitespace
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    chunks = []
    current = ""
    for sentence in sentences:
        # If a single sentence is too long, hard-split on words
        if len(sentence) > max_chars:
            words = sentence.split()
            for word in words:
                if len(current) + len(word) + 1 > max_chars:
                    if current:
                        chunks.append(current.strip())
                    current = word
                else:
                    current = (current + " " + word).strip()
        elif len(current) + len(sentence) + 1 > max_chars:
            if current:
                chunks.append(current.strip())
            current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        chunks.append(current.strip())
    return chunks


def _call_deepgram_tts(text: str, voice: str, headers: dict) -> bytes:
    """Make a single Deepgram TTS request and return raw audio bytes."""
    resp = requests.post(
        "https://api.deepgram.com/v1/speak",
        headers=headers,
        json={"text": text},
        params={"model": voice},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.content


def text_to_speech(text: str, voice: str = "aura-orion-en",
                   speed: float = 1.0) -> dict:
    """Convert text to speech using Deepgram Aura.

    Automatically chunks text that exceeds Deepgram's 2000-char limit and
    concatenates the resulting MP3 audio blobs into a single file.
    """
    if not config.DEEPGRAM_API_KEY:
        return {"success": False, "error": "DEEPGRAM_API_KEY not configured"}

    try:
        headers = {
            "Authorization": f"Token {config.DEEPGRAM_API_KEY}",
            "Content-Type": "application/json",
        }

        chunks = _split_text(text)
        audio_parts = []
        for chunk in chunks:
            audio_parts.append(_call_deepgram_tts(chunk, voice, headers))

        # MP3 files can be concatenated directly — decoders handle multi-frame streams
        combined_audio = b"".join(audio_parts)

        filename = f"audio_{uuid.uuid4().hex[:8]}.mp3"
        filepath = config.TEMP_DIR / filename
        with open(filepath, "wb") as f:
            f.write(combined_audio)

        return {
            "success": True,
            "filename": filename,
            "filepath": str(filepath),
            "web_path": f"/static/uploads/temp/{filename}",
            "voice": voice,
            "voice_name": VOICES.get(voice, {}).get("name", voice),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def get_available_voices() -> list[dict]:
    """Return list of available voices with metadata."""
    return [
        {"id": vid, **meta}
        for vid, meta in VOICES.items()
    ]


def transcribe_audio(audio_path: str) -> dict:
    """Transcribe audio to text using Deepgram."""
    if not config.DEEPGRAM_API_KEY:
        return {"success": False, "error": "DEEPGRAM_API_KEY not configured"}

    try:
        headers = {
            "Authorization": f"Token {config.DEEPGRAM_API_KEY}",
        }
        with open(audio_path, "rb") as f:
            audio_data = f.read()

        ext = Path(audio_path).suffix.lower().strip(".")
        mime_types = {"mp3": "audio/mp3", "wav": "audio/wav", "m4a": "audio/mp4", "mp4": "video/mp4"}
        mime = mime_types.get(ext, "audio/mpeg")

        resp = requests.post(
            "https://api.deepgram.com/v1/listen",
            headers={**headers, "Content-Type": mime},
            data=audio_data,
            params={"model": "nova-2", "smart_format": "true", "punctuate": "true", "paragraphs": "true"},
            timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()
        transcript = data.get("results", {}).get("channels", [{}])[0].get("alternatives", [{}])[0].get("transcript", "")
        return {"success": True, "transcript": transcript}
    except Exception as e:
        return {"success": False, "error": str(e)}
