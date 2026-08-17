"""EDITH — Assistente AI Personale di Filippo"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))

import time
import queue
import threading
import numpy as np
from hud import HUDWindow
from threading import Event
from brain import Brain, REMINDER_QUEUE, set_camera, set_editor, set_phone, _analyze_image
from voice import VoiceEngine, _record_chunk, SAMPLE_RATE
from camera import CameraWindow
from editor import EditorTerminal
from phone import PhoneController


def _rms_level(arr: np.ndarray, threshold: int = 120) -> float:
    """Return mic level 0–1 relative to a comfortable speech range."""
    rms = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2)))
    return min(1.0, max(0.0, (rms - threshold) / 800))


def _respond(hud: HUDWindow, brain: Brain, voice: VoiceEngine, command: str):
    """Think and speak a response to command, handling follow-up if EDITH asks."""
    hud.add_message("TU", command)
    hud.set_status("PENSO")
    response = brain.think(command)
    hud.set_status("PARLO")
    hud.add_message("EDITH", response)
    voice.speak(response)
    time.sleep(0.8)

    if response.rstrip().endswith("?"):
        hud.set_status("ASCOLTO")
        followup = voice.listen_once(timeout=10, phrase_limit=12)
        if followup:
            _respond(hud, brain, voice, followup)


def voice_loop(hud: HUDWindow, brain: Brain, voice: VoiceEngine,
               manual_trigger: Event, text_queue: queue.Queue):
    # Saluto iniziale
    hud.set_status("PARLO")
    greeting = brain.greeting()
    hud.add_message("EDITH", greeting)
    voice.speak(greeting)

    while True:
        # Check reminders
        try:
            reminder = REMINDER_QUEUE.get_nowait()
            hud.set_status("PARLO")
            msg = f"Promemoria per Filippo: {reminder}"
            hud.add_message("EDITH", msg)
            voice.speak(msg)
            continue
        except queue.Empty:
            pass

        # Check text input (non-blocking)
        try:
            text_cmd = text_queue.get_nowait()
            cmd_lower = text_cmd.lower()
            if any(w in cmd_lower for w in ["buonanotte", "spegniti", "arrivederci", "a domani"]):
                hud.set_status("PARLO")
                goodbye = brain.think("Filippo ti sta salutando e ti chiede di spegnerti. Digli buonanotte in modo caldo e professionale, brevissimo.")
                hud.add_message("EDITH", goodbye)
                voice.speak(goodbye)
                hud.root.after(1500, hud.root.destroy)
                return
            if any(w in cmd_lower for w in ["modalità mini", "mini", "compatta", "rimpicciolisci"]):
                hud.toggle_mini()
                continue
            if any(w in cmd_lower for w in ["modalità normale", "normale", "ingrandisci"]):
                if hud._mini:
                    hud.toggle_mini()
                continue
            _respond(hud, brain, voice, text_cmd)
            continue
        except queue.Empty:
            pass

        hud.set_status("STANDBY")
        manual_trigger.clear()
        heard = voice.listen_once(timeout=5, phrase_limit=4)

        if not voice.is_wake_word(heard) and not manual_trigger.is_set():
            continue

        hud.set_status("ASCOLTO")
        if not manual_trigger.is_set():
            voice.speak("Dimmi pure.")

        # Listen with mic level visualisation
        command = _listen_with_level(voice, hud, timeout=8, phrase_limit=12)
        if not command:
            hud.set_status("STANDBY")
            continue

        if any(w in command for w in ["buonanotte", "spegniti", "arrivederci", "a domani"]):
            hud.set_status("PARLO")
            goodbye = brain.think("Filippo ti sta salutando e ti chiede di spegnerti. Digli buonanotte in modo caldo e professionale, brevissimo.")
            hud.add_message("EDITH", goodbye)
            voice.speak(goodbye)
            hud.root.after(1500, hud.root.destroy)
            return
        if any(w in command for w in ["modalità mini", "mini modalità", "vai in mini", "modalità compatta", "rimpicciolisci"]):
            hud.toggle_mini()
            hud.set_status("STANDBY")
            continue
        if any(w in command for w in ["modalità normale", "torna normale", "ingrandisci", "schermo intero", "finestra grande"]):
            if hud._mini:
                hud.toggle_mini()
            hud.set_status("STANDBY")
            continue
        _respond(hud, brain, voice, command)


def _listen_with_level(voice: VoiceEngine, hud: HUDWindow,
                       timeout: float, phrase_limit: float) -> str | None:
    """Like voice.listen_once but updates HUD mic level bar."""
    import sounddevice as sd
    chunk_dur = 0.5
    silence_max = 3

    deadline = time.time() + timeout
    while time.time() < deadline:
        if voice.speaking:
            time.sleep(0.1)
            continue
        chunk = _record_chunk(chunk_dur)
        hud.set_mic_level(_rms_level(chunk, voice._threshold))
        rms = int(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
        if rms > voice._threshold:
            break
    else:
        hud.set_mic_level(0.0)
        return None

    frames = [chunk]
    silence = 0
    phrase_end = time.time() + phrase_limit
    while time.time() < phrase_end:
        chunk = _record_chunk(chunk_dur)
        frames.append(chunk)
        rms = int(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
        hud.set_mic_level(_rms_level(chunk, voice._threshold))
        if rms < voice._threshold:
            silence += 1
            if silence >= silence_max:
                break
        else:
            silence = 0

    hud.set_mic_level(0.0)
    from voice import _transcribe
    return _transcribe(np.concatenate(frames))


def main():
    hud    = HUDWindow()
    brain  = Brain()
    voice  = VoiceEngine()
    trigger    = Event()
    text_queue = queue.Queue()

    # ── Camera setup ──────────────────────────────────────────────────────────
    cam = CameraWindow()
    cam.set_analyze_callback(_analyze_image)
    set_camera(cam)

    # ── Editor setup ──────────────────────────────────────────────────────────
    ed = EditorTerminal()
    set_editor(ed)

    # ── Phone setup ───────────────────────────────────────────────────────────
    ph = PhoneController()
    set_phone(ph)

    # ── HUD feature buttons ───────────────────────────────────────────────────
    hud.add_feature_button("📷 CAMERA",  cam.open,             "Apri fotocamera live")
    hud.add_feature_button("💻 EDITOR",  ed.open,              "Apri editor & terminale")
    hud.add_feature_button("📱 TELEFONO", ph.controlla_telefono, "Specchia e controlla il telefono")

    hud.set_click_callback(trigger.set)
    hud.set_text_callback(text_queue.put)

    t = threading.Thread(
        target=voice_loop,
        args=(hud, brain, voice, trigger, text_queue),
        daemon=True
    )
    t.start()

    hud.run()


if __name__ == "__main__":
    main()
