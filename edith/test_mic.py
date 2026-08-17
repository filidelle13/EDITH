"""Diagnosi microfono per EDITH"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))

import numpy as np
import sounddevice as sd

print("=== Dispositivi audio disponibili ===")
print(sd.query_devices())
print()
print(f"=== Dispositivo di input predefinito: {sd.default.device[0]} ===")
print()
print("=== Test microfono (3 secondi, parla ora) ===")
frames = sd.rec(int(3 * 16000), samplerate=16000, channels=1, dtype="int16")
sd.wait()
frames = frames.flatten()
rms = int(np.sqrt(np.mean(frames.astype(np.float32) ** 2)))
peak = int(np.max(np.abs(frames)))
print(f"RMS rilevato: {rms}  (soglia attuale: 120)")
print(f"Picco massimo: {peak}")
if rms < 10:
    print("PROBLEMA: Nessun audio rilevato — microfono spento o dispositivo sbagliato")
elif rms < 120:
    print(f"PROBLEMA: Audio rilevato ma sotto soglia. Abbassa la soglia a {rms // 2} o meno")
else:
    print("OK: Il microfono funziona correttamente")
