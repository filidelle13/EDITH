import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))

import io
import struct
import time
import asyncio
import ctypes
import tempfile

import numpy as np
import sounddevice as sd
import edge_tts
from dotenv import load_dotenv

load_dotenv()

VOICE      = "it-IT-IsabellaNeural"   # Voce femminile italiana naturale
SAMPLE_RATE = 16000
CHANNELS    = 1


# ── TTS via Edge + MCI playback ───────────────────────────────────────────────

def _speak_mp3(mp3_bytes: bytes):
    """Play MP3 bytes synchronously via Windows MCI."""
    tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    tmp.write(mp3_bytes)
    tmp.close()
    try:
        mci = ctypes.windll.winmm.mciSendStringW
        alias = "edith_snd"
        mci(f'open "{tmp.name}" type mpegvideo alias {alias}', None, 0, None)
        mci(f"play {alias} wait", None, 0, None)
        mci(f"close {alias}", None, 0, None)
    finally:
        try:
            os.unlink(tmp.name)
        except Exception:
            pass


async def _tts_bytes(text: str) -> bytes:
    tts = edge_tts.Communicate(text, voice=VOICE, rate="+5%")
    chunks = []
    async for chunk in tts.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


# ── Microphone (sounddevice) ──────────────────────────────────────────────────

def _record_chunk(duration: float) -> np.ndarray:
    frames = sd.rec(int(duration * SAMPLE_RATE),
                    samplerate=SAMPLE_RATE, channels=CHANNELS, dtype="int16")
    sd.wait()
    return frames.flatten()


def _ndarray_to_wav(arr: np.ndarray) -> bytes:
    pcm = arr.tobytes()
    buf = io.BytesIO()
    buf.write(b"RIFF")
    buf.write(struct.pack("<I", 36 + len(pcm)))
    buf.write(b"WAVE")
    buf.write(b"fmt ")
    buf.write(struct.pack("<IHHIIHH", 16, 1, 1, SAMPLE_RATE,
                          SAMPLE_RATE * 2, 2, 16))
    buf.write(b"data")
    buf.write(struct.pack("<I", len(pcm)))
    buf.write(pcm)
    return buf.getvalue()


def _transcribe(arr: np.ndarray, lang: str = "it-IT") -> str | None:
    import speech_recognition as sr
    audio_data = sr.AudioData(arr.tobytes(), SAMPLE_RATE, 2)
    recognizer = sr.Recognizer()
    try:
        return recognizer.recognize_google(audio_data, language=lang).lower()
    except Exception:
        return None


# ── Public API ────────────────────────────────────────────────────────────────

class VoiceEngine:
    def __init__(self):
        self._threshold = 120
        self.speaking = False

    def speak(self, text: str):
        self.speaking = True
        try:
            mp3 = asyncio.run(_tts_bytes(text))
            _speak_mp3(mp3)
        except Exception as e:
            print(f"[TTS error] {e}")
        finally:
            self.speaking = False

    def listen_once(self, timeout: float = 5.0, phrase_limit: float = 8.0) -> str | None:
        chunk_dur = 0.5
        silence_max = 3

        # Wait for voice
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.speaking:
                time.sleep(0.1)
                continue
            chunk = _record_chunk(chunk_dur)
            rms = int(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            if rms > self._threshold:
                break
        else:
            return None

        # Collect phrase
        frames = [chunk]
        silence = 0
        phrase_end = time.time() + phrase_limit
        while time.time() < phrase_end:
            chunk = _record_chunk(chunk_dur)
            frames.append(chunk)
            rms = int(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            if rms < self._threshold:
                silence += 1
                if silence >= silence_max:
                    break
            else:
                silence = 0

        return _transcribe(np.concatenate(frames))

    def is_wake_word(self, text: str | None) -> bool:
        if not text:
            return False
        return any(t in text for t in
                   ["edith", "edit", "ehi edith", "ehi edit",
                    "hey edith", "hey edit", "ok edith", "ok edit",
                    "ciao edith", "ciao edit", "sveglia edith", "sveglia edit"])
