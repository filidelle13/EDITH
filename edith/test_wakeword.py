"""Testa cosa sente EDITH quando parli"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))

import numpy as np
import sounddevice as sd
import speech_recognition as sr

SAMPLE_RATE = 16000

def record(seconds):
    print(f"Registrazione per {seconds} secondi... PARLA ORA")
    frames = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE,
                    channels=1, dtype="int16")
    sd.wait()
    return frames.flatten()

def transcribe(arr):
    audio_data = sr.AudioData(arr.tobytes(), SAMPLE_RATE, 2)
    recognizer = sr.Recognizer()
    try:
        result = recognizer.recognize_google(audio_data, language="it-IT").lower()
        return result
    except sr.UnknownValueError:
        return "(non capito)"
    except sr.RequestError as e:
        return f"(errore rete: {e})"

print("=== Test 1: Prova a dire 'Ehi Edith' ===")
audio = record(4)
print(f"Trascritto: '{transcribe(audio)}'")
print()

print("=== Test 2: Prova a dire un comando qualsiasi ===")
audio = record(5)
print(f"Trascritto: '{transcribe(audio)}'")
