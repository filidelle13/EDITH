"""EDITH Phone — ADB + scrcpy bridge per controllare il telefono Android."""

import subprocess
import threading
import shutil
import os
import io
import queue
import tkinter as tk
import time

try:
    from PIL import Image, ImageTk
    _PIL_OK = True
except ImportError:
    _PIL_OK = False

BG      = "#06080e"
BG2     = "#090e18"
BG3     = "#0d1524"
ACCENT  = "#00d4f0"
TEXT    = "#88bcd4"
TEXT_DIM= "#1e3e50"
WHITE   = "#cce8fa"
DANGER  = "#ff3e5c"
SUCCESS = "#00e8a8"
WARN    = "#ff9f4a"
BORDER  = "#0c1c28"


def _find_adb() -> str | None:
    if shutil.which("adb"):
        return "adb"
    candidates = [
        os.path.expanduser(r"~\Downloads\platform-tools-latest-windows\platform-tools\adb.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"),
        r"C:\platform-tools\adb.exe",
        os.path.expanduser(r"~\scrcpy\adb.exe"),
        os.path.expanduser(r"~\Desktop\scrcpy\adb.exe"),
        r"C:\scrcpy\adb.exe",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _find_scrcpy() -> str | None:
    if shutil.which("scrcpy"):
        return "scrcpy"
    candidates = [
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Genymobile.scrcpy_Microsoft.Winget.Source_8wekyb3d8bbwe\scrcpy-win64-v4.1\scrcpy.exe"),
        r"C:\scrcpy\scrcpy-win64-v3.3.1\scrcpy.exe",
        r"C:\scrcpy\scrcpy.exe",
        os.path.expanduser(r"~\scrcpy\scrcpy.exe"),
        os.path.expanduser(r"~\Desktop\scrcpy\scrcpy.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\scrcpy\scrcpy.exe"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _run_adb(*args, timeout=10) -> tuple[str, str]:
    adb = _find_adb()
    if not adb:
        return "", "ADB non trovato. Scarica platform-tools da developer.android.com"
    result = subprocess.run(
        [adb] + list(args),
        capture_output=True, text=True, timeout=timeout
    )
    return result.stdout.strip(), result.stderr.strip()


class PhoneController:
    """Singleton usato da brain.py per operare sul telefono."""

    def __init__(self):
        self._scrcpy_proc = None
        self._window = None

    # ── Device info ──────────────────────────────────────────────────────────

    def dispositivi_connessi(self) -> str:
        out, err = _run_adb("devices", "-l")
        if err and "daemon" not in err.lower():
            return f"Errore ADB: {err}"
        lines = [l for l in out.splitlines() if l and "List of" not in l and l.strip()]
        if not lines:
            return ("Nessun dispositivo connesso. "
                    "Abilita il Debug USB nel telefono (Impostazioni → Opzioni sviluppatore) "
                    "e collega il cavo USB.")
        return "\n".join(lines)

    def info_telefono(self) -> str:
        model_out, _ = _run_adb("shell", "getprop", "ro.product.model")
        brand_out, _ = _run_adb("shell", "getprop", "ro.product.brand")
        android_out, _ = _run_adb("shell", "getprop", "ro.build.version.release")
        batt_out, _  = _run_adb("shell", "dumpsys", "battery")
        level = ""
        for line in batt_out.splitlines():
            if "level:" in line:
                level = line.split(":")[-1].strip() + "%"
                break
        return (f"Dispositivo: {brand_out} {model_out}\n"
                f"Android {android_out}\n"
                f"Batteria: {level}")

    # ── Screen mirror via scrcpy ──────────────────────────────────────────────

    def specchia_schermo(self, solo_visualizza=True) -> str:
        scrcpy = _find_scrcpy()
        if not scrcpy:
            return (
                "scrcpy non trovato. Scaricalo da https://github.com/Genymobile/scrcpy/releases "
                "ed estrailo in C:\\scrcpy\\"
            )
        if self._scrcpy_proc and self._scrcpy_proc.poll() is None:
            return "Specchio schermo già attivo."
        args = [scrcpy, "--window-title", "EDITH - Telefono", "--no-audio"]
        if solo_visualizza:
            args.append("--no-control")
        try:
            self._scrcpy_proc = subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(1.5)
            if self._scrcpy_proc.poll() is not None:
                return "scrcpy si è chiuso subito. Verifica che il telefono sia connesso via USB con Debug USB abilitato."
            ctrl = "" if solo_visualizza else " (con controllo touch/tastiera)"
            return f"Schermo del telefono specchiato{ctrl}."
        except Exception as ex:
            return f"Errore avvio scrcpy: {ex}"

    def controlla_telefono(self) -> str:
        return self.specchia_schermo(solo_visualizza=False)

    def chiudi_specchio(self) -> str:
        if self._scrcpy_proc and self._scrcpy_proc.poll() is None:
            self._scrcpy_proc.terminate()
            self._scrcpy_proc = None
            return "Specchio schermo chiuso."
        return "Nessun specchio attivo."

    # ── Screenshot ───────────────────────────────────────────────────────────

    def screenshot_telefono(self) -> bytes | None:
        """Cattura screenshot del telefono via ADB, restituisce PNG bytes."""
        out, err = _run_adb("exec-out", "screencap", "-p", timeout=15)
        if err and not out:
            return None
        # out è stringa, dobbiamo prendere i bytes grezzi
        result = subprocess.run(
            [_find_adb() or "adb", "exec-out", "screencap", "-p"],
            capture_output=True, timeout=15
        )
        if result.returncode != 0:
            return None
        return result.stdout

    def screenshot_analizza(self, analyze_fn, question: str) -> str:
        """Screenshot del telefono + analisi Gemini Vision."""
        png_bytes = self.screenshot_telefono()
        if not png_bytes:
            return "Impossibile catturare screenshot. Verifica connessione ADB."
        if analyze_fn:
            return analyze_fn(png_bytes, question)
        return f"Screenshot catturato ({len(png_bytes)} bytes)"

    # ── Shell commands ────────────────────────────────────────────────────────

    def esegui_comando(self, comando: str) -> str:
        out, err = _run_adb("shell", comando, timeout=15)
        return (out or err or "(nessun output)").strip()

    # ── App control ──────────────────────────────────────────────────────────

    def apri_app(self, package: str) -> str:
        out, err = _run_adb("shell", "monkey", "-p", package, "-c",
                             "android.intent.category.LAUNCHER", "1")
        if "Events injected: 1" in out:
            return f"App {package} aperta."
        return f"Errore apertura app: {err or out}"

    def lista_app(self) -> str:
        out, _ = _run_adb("shell", "pm", "list", "packages", "-3")
        pkgs = [l.replace("package:", "").strip() for l in out.splitlines() if l.startswith("package:")]
        if not pkgs:
            return "Nessuna app trovata o ADB non connesso."
        return "\n".join(pkgs[:30]) + (f"\n...e altre {len(pkgs)-30}" if len(pkgs) > 30 else "")

    # ── Input ─────────────────────────────────────────────────────────────────

    def invia_testo(self, testo: str) -> str:
        escaped = testo.replace(" ", "%s").replace("'", "\\'")
        out, err = _run_adb("shell", "input", "text", escaped)
        return "Testo inviato." if not err else f"Errore: {err}"

    def premi_tasto(self, tasto: str) -> str:
        keymap = {
            "home": "KEYCODE_HOME",
            "back": "KEYCODE_BACK",
            "indietro": "KEYCODE_BACK",
            "recenti": "KEYCODE_APP_SWITCH",
            "volume su": "KEYCODE_VOLUME_UP",
            "volume giu": "KEYCODE_VOLUME_DOWN",
            "volume giù": "KEYCODE_VOLUME_DOWN",
            "power": "KEYCODE_POWER",
            "accendi schermo": "KEYCODE_WAKEUP",
            "enter": "KEYCODE_ENTER",
        }
        keycode = keymap.get(tasto.lower(), tasto.upper())
        out, err = _run_adb("shell", "input", "keyevent", keycode)
        return f"Tasto {tasto} premuto." if not err else f"Errore: {err}"

    def tocca(self, x: int, y: int) -> str:
        out, err = _run_adb("shell", "input", "tap", str(x), str(y))
        return f"Tocco in ({x},{y})." if not err else f"Errore: {err}"

    def scorri(self, direzione: str) -> str:
        swipes = {
            "su": ("500", "800", "500", "200"),
            "giu": ("500", "200", "500", "800"),
            "giù": ("500", "200", "500", "800"),
            "sinistra": ("800", "400", "200", "400"),
            "destra": ("200", "400", "800", "400"),
        }
        coords = swipes.get(direzione.lower())
        if not coords:
            return f"Direzione non riconosciuta: {direzione}. Usa: su, giu, sinistra, destra."
        out, err = _run_adb("shell", "input", "swipe", *coords, "300")
        return f"Scorri {direzione}." if not err else f"Errore: {err}"

    # ── Notifiche e info ─────────────────────────────────────────────────────

    def leggi_notifiche(self) -> str:
        out, err = _run_adb("shell", "dumpsys", "notification", "--noredraw", timeout=10)
        if err:
            return f"Errore: {err}"
        lines = []
        for line in out.splitlines():
            line = line.strip()
            if "tickerText=" in line or "title=" in line or "text=" in line:
                lines.append(line)
        if not lines:
            return "Nessuna notifica leggibile o ADB non connesso."
        return "\n".join(lines[:20])

    def stato_telefono(self) -> str:
        batt_out, _ = _run_adb("shell", "dumpsys", "battery", timeout=10)
        wifi_out, _ = _run_adb("shell", "dumpsys", "wifi", timeout=10)

        level, charging = "?", "?"
        for line in batt_out.splitlines():
            if "level:" in line:
                level = line.split(":")[-1].strip()
            if "status:" in line:
                charging = "in carica" if "2" in line else "scarica"

        ssid = "?"
        for line in wifi_out.splitlines():
            if "mWifiInfo" in line and "SSID:" in line:
                import re
                m = re.search(r'SSID: ([^,]+)', line)
                if m:
                    ssid = m.group(1).strip()
                break

        return f"Batteria: {level}% ({charging})\nWiFi: {ssid}"
