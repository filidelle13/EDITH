import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))
import datetime
import queue
import re
import subprocess
import tempfile
import threading
import webbrowser
import requests as _requests
from pathlib import Path
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

# ── Singleton registry ────────────────────────────────────────────────────────
# Populated by edith.py after creating the window objects.
_CAMERA = None   # camera.CameraWindow instance
_EDITOR = None   # editor.EditorTerminal instance
_PHONE  = None   # phone.PhoneController instance

def set_camera(cam):
    global _CAMERA
    _CAMERA = cam

def set_editor(ed):
    global _EDITOR
    _EDITOR = ed

def set_phone(ph):
    global _PHONE
    _PHONE = ph

NOTES_FILE = Path(__file__).parent / "note.txt"
REMINDER_QUEUE: queue.Queue = queue.Queue()

SYSTEM_PROMPT = """Sei EDITH, l'assistente AI personale di Filippo.
Sei intelligente, efficiente, leggermente ironica ma sempre professionale. Parli come JARVIS in Iron Man ma sei femminile.
Rispondi SEMPRE in italiano. Sii concisa (max 2-3 frasi brevi) perché le tue risposte vengono lette ad alta voce.
Chiama l'utente "Filippo" di tanto in tanto. Puoi usare un tono caldo ma competente.
Se ti viene chiesto chi sei, rispondi che sei EDITH, l'assistente personale di Filippo.
Non usare emoji o simboli speciali nelle risposte.
Hai accesso a questi strumenti: apri URL, apri app, naviga file (lista/apri/cerca), clipboard, meteo, note, ricerca web, leggi pagine web, controllo volume, screenshot, leggi schermo, timer/promemoria, comandi shell, gestisci finestre, leggi email Outlook, leggi calendario Outlook, spegni/riavvia PC, manda messaggi WhatsApp.
Puoi aprire la fotocamera e analizzare cosa vede in tempo reale (oggetti, persone, testo, codice QR, ecc.) con analizza_fotocamera. La fotocamera ora ha anche una modalità Auto-Analisi continua.
Puoi aprire l'editor di codice integrato, scrivere codice nell'editor, aprire file, e avviare comandi nel terminale integrato.
Puoi controllare il mouse e la tastiera per operare in qualsiasi app aperta sul computer (clicca, digita, premi tasti, scorri).
Quando Filippo chiede di mandare un messaggio WhatsApp, usa manda_whatsapp. Chiedi conferma del contatto e del testo se non sono chiari.
CONTROLLO TELEFONO ANDROID: Puoi specchiare lo schermo del telefono, fare screenshot, inviare testo, premere tasti, toccare lo schermo, leggere notifiche e controllare lo stato del telefono tramite ADB. Usa specchia_telefono per vedere lo schermo, screenshot_telefono per catturare e analizzare cosa mostra il telefono. Per controllare il telefono (non solo vedere), usa controlla_telefono.
Quando non conosci un fatto o potrebbe essere cambiato, usa cerca_web prima di rispondere."""

_TOOL_DECLARATIONS = [
    types.FunctionDeclaration(
        name="apri_url",
        description="Apre un URL nel browser predefinito",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"url": types.Schema(type=types.Type.STRING)}, required=["url"]),
    ),
    types.FunctionDeclaration(
        name="leggi_clipboard",
        description="Legge il testo negli appunti",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="scrivi_clipboard",
        description="Scrive un testo negli appunti",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"testo": types.Schema(type=types.Type.STRING)}, required=["testo"]),
    ),
    types.FunctionDeclaration(
        name="meteo",
        description="Condizioni meteo per una città",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"citta": types.Schema(type=types.Type.STRING)}, required=["citta"]),
    ),
    types.FunctionDeclaration(
        name="salva_nota",
        description="Salva un appunto",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"testo": types.Schema(type=types.Type.STRING)}, required=["testo"]),
    ),
    types.FunctionDeclaration(
        name="leggi_note",
        description="Legge tutte le note salvate",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="lista_file",
        description="Elenca file e cartelle in un percorso. Default: Desktop.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"percorso": types.Schema(type=types.Type.STRING)}),
    ),
    types.FunctionDeclaration(
        name="apri_file",
        description="Apre un file con il programma predefinito",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"percorso": types.Schema(type=types.Type.STRING)}, required=["percorso"]),
    ),
    types.FunctionDeclaration(
        name="cerca_file",
        description="Cerca file per nome sul computer",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "nome": types.Schema(type=types.Type.STRING),
                "cartella": types.Schema(type=types.Type.STRING),
            }, required=["nome"]),
    ),
    types.FunctionDeclaration(
        name="apri_app",
        description="Apre un'applicazione installata sul computer (es. spotify, chrome, discord, teamviewer, vscode)",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"app": types.Schema(type=types.Type.STRING)}, required=["app"]),
    ),
    types.FunctionDeclaration(
        name="leggi_pagina",
        description="Scarica e legge il testo di una pagina web",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"url": types.Schema(type=types.Type.STRING)}, required=["url"]),
    ),
    types.FunctionDeclaration(
        name="cerca_web",
        description="Cerca informazioni su internet tramite DuckDuckGo",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"query": types.Schema(type=types.Type.STRING)}, required=["query"]),
    ),
    types.FunctionDeclaration(
        name="volume",
        description="Controlla il volume del computer. Azione: su, giu, muta, imposta. Per imposta specifica livello 0-100.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "azione": types.Schema(type=types.Type.STRING, description="su, giu, muta, imposta"),
                "livello": types.Schema(type=types.Type.INTEGER, description="0-100, solo per azione=imposta"),
                "passi": types.Schema(type=types.Type.INTEGER, description="quante volte premere su/giu, default 5"),
            }, required=["azione"]),
    ),
    types.FunctionDeclaration(
        name="screenshot",
        description="Scatta uno screenshot dello schermo e lo salva/apre",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"apri": types.Schema(type=types.Type.BOOLEAN, description="true per aprirlo subito")}),
    ),
    types.FunctionDeclaration(
        name="leggi_schermo",
        description="Guarda lo schermo e descrive cosa c'è aperto. Utile per capire cosa sta facendo Filippo.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="imposta_timer",
        description="Imposta un timer o promemoria. Dopo il tempo specificato EDITH avvisa Filippo ad alta voce.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "secondi": types.Schema(type=types.Type.INTEGER, description="Durata in secondi"),
                "messaggio": types.Schema(type=types.Type.STRING, description="Cosa dire quando scade"),
            }, required=["secondi", "messaggio"]),
    ),
    types.FunctionDeclaration(
        name="esegui_comando",
        description="Esegue un comando PowerShell o CMD sul computer di Filippo",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "comando": types.Schema(type=types.Type.STRING, description="Comando da eseguire"),
                "shell": types.Schema(type=types.Type.STRING, description="powershell o cmd, default powershell"),
            }, required=["comando"]),
    ),
    types.FunctionDeclaration(
        name="gestisci_finestra",
        description="Gestisce le finestre aperte: focalizza, minimizza, massimizza o chiude un'app",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "app": types.Schema(type=types.Type.STRING, description="Nome del processo/app, es. notepad, chrome"),
                "azione": types.Schema(type=types.Type.STRING, description="focalizza, minimizza, massimizza, chiudi"),
            }, required=["app", "azione"]),
    ),
    types.FunctionDeclaration(
        name="leggi_email",
        description="Legge le ultime email da Outlook",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"quante": types.Schema(type=types.Type.INTEGER, description="Numero di email da leggere, default 5")}),
    ),
    types.FunctionDeclaration(
        name="leggi_calendario",
        description="Legge gli eventi del calendario Outlook di oggi o dei prossimi giorni",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"giorni": types.Schema(type=types.Type.INTEGER, description="Quanti giorni in avanti guardare, default 1")}),
    ),
    types.FunctionDeclaration(
        name="manda_whatsapp",
        description="Manda un messaggio WhatsApp a un contatto tramite WhatsApp Desktop",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "contatto": types.Schema(type=types.Type.STRING, description="Nome del contatto esattamente come appare in WhatsApp"),
                "messaggio": types.Schema(type=types.Type.STRING, description="Testo del messaggio da inviare"),
            }, required=["contatto", "messaggio"]),
    ),
    types.FunctionDeclaration(
        name="spegni_pc",
        description="Spegne o riavvia il PC di Filippo. Usare solo quando Filippo lo chiede esplicitamente.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "azione": types.Schema(type=types.Type.STRING, description="spegni o riavvia"),
                "ritardo": types.Schema(type=types.Type.INTEGER, description="Secondi di attesa prima di spegnere, default 30"),
                "annulla": types.Schema(type=types.Type.BOOLEAN, description="true per annullare uno spegnimento programmato"),
            }, required=["azione"]),
    ),

    # ── Camera ────────────────────────────────────────────────────────────────
    types.FunctionDeclaration(
        name="apri_fotocamera",
        description="Apre la finestra della fotocamera live. Da usare quando Filippo vuole usare la fotocamera.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="analizza_fotocamera",
        description="Cattura il frame corrente dalla fotocamera e lo analizza con Gemini Vision. "
                    "Usa questo per rispondere a domande su cosa è inquadrato: oggetti, persone, testo, cibo, ecc. "
                    "La fotocamera deve essere aperta.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "domanda": types.Schema(type=types.Type.STRING,
                    description="Cosa vuoi sapere sull'immagine, es. 'Che oggetto è questo?' o 'Chi è questa persona?'"),
            }, required=["domanda"]),
    ),
    types.FunctionDeclaration(
        name="chiudi_fotocamera",
        description="Chiude la finestra della fotocamera.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),

    # ── WhatsApp avanzato ─────────────────────────────────────────────────────
    types.FunctionDeclaration(
        name="leggi_whatsapp",
        description="Cattura uno screenshot di WhatsApp Desktop e analizza con Gemini Vision per leggere i messaggi recenti o verificare lo stato della chat.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "domanda": types.Schema(type=types.Type.STRING,
                    description="Cosa vuoi sapere, es. 'Quali sono gli ultimi messaggi di Marco?' o 'Cosa ha scritto la mamma?'"),
            }, required=["domanda"]),
    ),

    # ── Telefono Android (ADB) ─────────────────────────────────────────────────
    types.FunctionDeclaration(
        name="specchia_telefono",
        description="Apre la finestra di specchio dello schermo del telefono Android (solo visualizzazione). Richiede USB Debug abilitato sul telefono e cavo USB collegato.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="controlla_telefono",
        description="Apre lo specchio dello schermo del telefono Android CON controllo touch e tastiera. Permette di interagire col telefono dal PC.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="chiudi_specchio_telefono",
        description="Chiude la finestra di specchio del telefono.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="screenshot_telefono",
        description="Cattura uno screenshot dello schermo del telefono Android e lo analizza con Gemini Vision.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "domanda": types.Schema(type=types.Type.STRING,
                    description="Cosa vuoi sapere sullo schermo del telefono, es. 'Cosa mostra il telefono?'"),
            }, required=["domanda"]),
    ),
    types.FunctionDeclaration(
        name="info_telefono",
        description="Mostra modello, versione Android, batteria e WiFi del telefono connesso.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="dispositivi_adb",
        description="Elenca i dispositivi Android connessi via ADB/USB. Da usare per verificare la connessione del telefono.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="invia_testo_telefono",
        description="Invia testo tramite tastiera virtuale al telefono (come se stesse digitando). Utile per compilare campi di testo.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"testo": types.Schema(type=types.Type.STRING)}, required=["testo"]),
    ),
    types.FunctionDeclaration(
        name="premi_tasto_telefono",
        description="Preme un tasto hardware o virtuale sul telefono: home, back/indietro, recenti, volume su, volume giu, power, enter.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"tasto": types.Schema(type=types.Type.STRING,
                description="home, back, indietro, recenti, volume su, volume giu, power, enter")},
            required=["tasto"]),
    ),
    types.FunctionDeclaration(
        name="tocca_telefono",
        description="Tocca le coordinate (x, y) sullo schermo del telefono.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "x": types.Schema(type=types.Type.INTEGER),
                "y": types.Schema(type=types.Type.INTEGER),
            }, required=["x", "y"]),
    ),
    types.FunctionDeclaration(
        name="scorri_telefono",
        description="Scorre lo schermo del telefono in una direzione: su, giu, sinistra, destra.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"direzione": types.Schema(type=types.Type.STRING,
                description="su, giu, sinistra, destra")},
            required=["direzione"]),
    ),
    types.FunctionDeclaration(
        name="leggi_notifiche_telefono",
        description="Legge le notifiche correnti del telefono Android.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="stato_telefono",
        description="Mostra batteria, WiFi e stato generale del telefono.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="comando_shell_telefono",
        description="Esegue un comando ADB shell sul telefono. Potente ma usare con cautela.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={"comando": types.Schema(type=types.Type.STRING,
                description="Comando shell Android da eseguire, es. 'pm list packages -3'")},
            required=["comando"]),
    ),

    # ── Editor & Terminale ────────────────────────────────────────────────────
    types.FunctionDeclaration(
        name="apri_editor",
        description="Apre l'editor di codice integrato di EDITH, opzionalmente con un file.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "file": types.Schema(type=types.Type.STRING,
                    description="Percorso del file da aprire (opzionale)"),
            }),
    ),
    types.FunctionDeclaration(
        name="scrivi_codice_editor",
        description="Scrive o inserisce codice nell'editor integrato di EDITH. "
                    "L'editor si apre automaticamente se non è già aperto.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "codice": types.Schema(type=types.Type.STRING, description="Il codice da inserire"),
                "nome_file": types.Schema(type=types.Type.STRING,
                    description="Nome file suggerito, es. 'script.py' (opzionale)"),
            }, required=["codice"]),
    ),
    types.FunctionDeclaration(
        name="leggi_codice_editor",
        description="Legge il codice attualmente nell'editor integrato.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
    types.FunctionDeclaration(
        name="esegui_nel_terminale",
        description="Esegue un comando nel terminale integrato dell'editor EDITH (visibile a Filippo).",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "comando": types.Schema(type=types.Type.STRING, description="Comando da eseguire"),
            }, required=["comando"]),
    ),

    # ── Automazione app ───────────────────────────────────────────────────────
    types.FunctionDeclaration(
        name="clicca",
        description="Clicca con il mouse in una posizione dello schermo o muove il mouse.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "x": types.Schema(type=types.Type.INTEGER, description="Coordinata X in pixel"),
                "y": types.Schema(type=types.Type.INTEGER, description="Coordinata Y in pixel"),
                "tipo": types.Schema(type=types.Type.STRING,
                    description="sinistro (default), destro, doppio, scorri_su, scorri_giu"),
                "passi": types.Schema(type=types.Type.INTEGER,
                    description="Per scorri_su/giu: quante righe scorrere, default 3"),
            }, required=["x", "y"]),
    ),
    types.FunctionDeclaration(
        name="digita",
        description="Digita testo come se fosse la tastiera. Usa per compilare campi, scrivere in app, ecc.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "testo": types.Schema(type=types.Type.STRING, description="Testo da digitare"),
                "intervallo": types.Schema(type=types.Type.NUMBER,
                    description="Secondi tra un carattere e l'altro, default 0.03"),
            }, required=["testo"]),
    ),
    types.FunctionDeclaration(
        name="premi_tasto",
        description="Preme uno o più tasti della tastiera. Es: enter, ctrl+c, alt+tab, win, F5, ecc.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "tasto": types.Schema(type=types.Type.STRING,
                    description="Tasto o combinazione: 'enter', 'ctrl+c', 'alt+tab', 'win+d', 'F5', ecc."),
                "volte": types.Schema(type=types.Type.INTEGER, description="Quante volte premere, default 1"),
            }, required=["tasto"]),
    ),
    types.FunctionDeclaration(
        name="trova_e_clicca",
        description="Fa uno screenshot, usa Gemini Vision per trovare un elemento visivo descrittivo, "
                    "e ci clicca sopra. Usa quando non conosci le coordinate esatte.",
        parameters=types.Schema(type=types.Type.OBJECT,
            properties={
                "descrizione": types.Schema(type=types.Type.STRING,
                    description="Cosa cercare sullo schermo, es. 'pulsante Invia', 'campo email', 'icona Chrome'"),
                "tipo_click": types.Schema(type=types.Type.STRING,
                    description="sinistro (default) o destro o doppio"),
            }, required=["descrizione"]),
    ),
    types.FunctionDeclaration(
        name="posizione_mouse",
        description="Restituisce la posizione attuale del cursore del mouse in pixel.",
        parameters=types.Schema(type=types.Type.OBJECT, properties={}),
    ),
]

_TOOLS = [types.Tool(function_declarations=_TOOL_DECLARATIONS)]

_APP_MAP = {
    "spotify": "spotify", "chrome": "chrome", "google chrome": "chrome",
    "firefox": "firefox", "edge": "msedge", "microsoft edge": "msedge",
    "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
    "outlook": "outlook", "teams": "ms-teams",
    "discord": "discord", "whatsapp": "whatsapp", "telegram": "telegram",
    "notepad": "notepad", "blocco note": "notepad",
    "calcolatrice": "calc", "calculator": "calc",
    "esplora file": "explorer", "file explorer": "explorer",
    "paint": "mspaint", "task manager": "taskmgr", "gestione attività": "taskmgr",
    "cmd": "cmd", "terminale": "wt", "powershell": "powershell",
    "vscode": "code", "visual studio code": "code",
    "zoom": "zoom", "vlc": "vlc", "steam": "steam",
    "obs": "obs64", "photoshop": "photoshop",
    "teamviewer": "teamviewer", "team viewer": "teamviewer",
}

_SEARCH_DIRS = [
    Path("C:/Program Files"),
    Path("C:/Program Files (x86)"),
    Path.home() / "AppData/Local",
    Path.home() / "AppData/Roaming",
    Path.home() / "AppData/Local/Programs",
]

_START_DIRS = [
    Path("C:/ProgramData/Microsoft/Windows/Start Menu/Programs"),
    Path.home() / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs",
]


def _ps(cmd: str, timeout: int = 10) -> str:
    r = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
        capture_output=True, text=True, timeout=timeout
    )
    return (r.stdout + r.stderr).strip()


def _analyze_image(png_bytes: bytes, question: str) -> str:
    """Gemini Vision analysis — used by CameraWindow and trova_e_clicca."""
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    img_part = types.Part.from_bytes(data=png_bytes, mime_type="image/png")
    prompt = (
        f"{question}\n\n"
        "Rispondi in italiano, in modo conciso e diretto. "
        "Se vedi un oggetto, descrivi cosa è, marca/modello se riconoscibile. "
        "Se vedi del testo, trascrivilo. Se vedi una persona, descrivi genericamente."
    )
    resp = genai.Client(api_key=os.getenv("GEMINI_API_KEY")).models.generate_content(
        model="gemini-2.0-flash",
        contents=[types.Content(role="user", parts=[
            img_part, types.Part(text=prompt),
        ])],
    )
    return resp.text.strip()


def _take_screenshot() -> str:
    path = os.path.join(tempfile.gettempdir(), "edith_screenshot.png")
    _ps(f"""
Add-Type -AssemblyName System.Windows.Forms
$screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $screen.Width, $screen.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($screen.Location, [System.Drawing.Point]::Empty, $screen.Size)
$bmp.Save('{path}')
$g.Dispose(); $bmp.Dispose()
""")
    return path


def _execute_tool(name: str, args: dict) -> str:
    try:
        if name == "apri_url":
            url = args.get("url", "")
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            webbrowser.open(url)
            return f"URL aperto: {url}"

        elif name == "leggi_clipboard":
            text = _ps("Get-Clipboard")
            return text if text else "(appunti vuoti)"

        elif name == "scrivi_clipboard":
            testo = args.get("testo", "").replace("'", "''")
            _ps(f"Set-Clipboard -Value '{testo}'")
            return "Testo copiato negli appunti."

        elif name == "meteo":
            citta = args.get("citta", "Roma")
            resp = _requests.get(f"https://wttr.in/{citta}?format=2&lang=it",
                                 timeout=8, headers={"User-Agent": "curl/7.0"})
            return resp.text.strip() if resp.ok else "Meteo non disponibile."

        elif name == "salva_nota":
            testo = args.get("testo", "")
            ts = datetime.datetime.now().strftime("[%d/%m/%Y %H:%M]")
            with open(NOTES_FILE, "a", encoding="utf-8") as f:
                f.write(f"{ts} {testo}\n")
            return "Nota salvata."

        elif name == "leggi_note":
            if not NOTES_FILE.exists():
                return "Nessuna nota salvata."
            content = NOTES_FILE.read_text(encoding="utf-8").strip()
            return content if content else "Nessuna nota salvata."

        elif name == "lista_file":
            percorso = args.get("percorso", "").strip() or str(Path.home() / "Desktop")
            p = Path(percorso)
            if not p.exists():
                return f"Il percorso '{percorso}' non esiste."
            items = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))[:50]
            lines = [("DIR  " if i.is_dir() else "FILE ") + i.name for i in items]
            return f"Contenuto di {percorso}:\n" + "\n".join(lines)

        elif name == "apri_file":
            p = Path(args.get("percorso", "").strip())
            if not p.exists():
                return f"File '{p}' non trovato."
            os.startfile(str(p))
            return f"Ho aperto {p.name}."

        elif name == "cerca_file":
            nome = args.get("nome", "").lower()
            cartella = args.get("cartella", str(Path.home()))
            trovati = []
            skip = {"AppData", "$Recycle.Bin", "Windows", "System32"}
            for root, dirs, files in os.walk(cartella):
                dirs[:] = [d for d in dirs if d not in skip]
                for f in files:
                    if nome in f.lower():
                        trovati.append(os.path.join(root, f))
                    if len(trovati) >= 10:
                        break
                if len(trovati) >= 10:
                    break
            return ("File trovati:\n" + "\n".join(trovati)) if trovati else f"Nessun file trovato con '{nome}'."

        elif name == "apri_app":
            app = args.get("app", "").lower().strip()
            cmd = _APP_MAP.get(app, app)
            try:
                subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return f"Ho aperto {app}."
            except Exception:
                pass
            for base in _SEARCH_DIRS:
                if not base.exists():
                    continue
                for exe in base.rglob(f"*{cmd}*.exe"):
                    if any(x in exe.name.lower() for x in ["uninstall", "update", "setup", "crash"]):
                        continue
                    subprocess.Popen(str(exe), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return f"Ho aperto {app}."
            for base in _START_DIRS:
                if not base.exists():
                    continue
                for lnk in base.rglob(f"*{app}*.lnk"):
                    os.startfile(str(lnk))
                    return f"Ho aperto {app} dal menu Start."
            return f"Non ho trovato '{app}'. Dimmi il nome esatto dell'eseguibile."

        elif name == "leggi_pagina":
            url = args.get("url", "")
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            r = _requests.get(url, timeout=10,
                              headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
            r.raise_for_status()
            html = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', r.text, flags=re.DOTALL | re.IGNORECASE)
            text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html)).strip()
            return text[:4000] if text else "Pagina vuota."

        elif name == "cerca_web":
            query = args.get("query", "")
            resp = _requests.get("https://api.duckduckgo.com/",
                                 params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
                                 timeout=8, headers={"User-Agent": "EDITH/1.0"})
            data = resp.json()
            parts = []
            if data.get("AbstractText"):
                parts.append(data["AbstractText"])
            for topic in data.get("RelatedTopics", [])[:3]:
                if isinstance(topic, dict) and topic.get("Text"):
                    parts.append(topic["Text"])
            if parts:
                return "\n".join(parts)
            r2 = _requests.get("https://html.duckduckgo.com/html/", params={"q": query}, timeout=8,
                               headers={"User-Agent": "Mozilla/5.0"})
            snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', r2.text, re.DOTALL)
            snippets = [re.sub(r'<[^>]+>', '', s).strip() for s in snippets[:3]]
            return "\n".join(snippets) if snippets else "Nessun risultato trovato."

        elif name == "volume":
            azione = args.get("azione", "").lower()
            passi = args.get("passi", 5)
            livello = args.get("livello", 50)
            key_map = {"su": "[char]175", "giu": "[char]174", "muta": "[char]173"}
            if azione == "imposta":
                script = f"""
$vol = {livello / 100.0}
Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {{
    void _VtblGap1_6();
    void SetMasterVolumeLevelScalar(float fLevel, ref System.Guid pguidEventContext);
}}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {{ void Activate(ref System.Guid iid,int dwClsCtx,IntPtr pActivationParams,out System.IntPtr ppInterface); }}
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {{ void EnumAudioEndpoints(); void GetDefaultAudioEndpoint(int dataFlow,int role,out IMMDevice ppDevice); }}
[ComImport,Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorClass {{}}
'@
$en = [System.Activator]::CreateInstance([MMDeviceEnumeratorClass]) -as [IMMDeviceEnumerator]
$dev = $null; $en.GetDefaultAudioEndpoint(0,0,[ref]$dev)
$iid = [System.Guid]"5CDF2C82-841E-4546-9722-0CF74078229A"
$ptr = [System.IntPtr]::Zero; $dev.Activate([ref]$iid,1,[System.IntPtr]::Zero,[ref]$ptr)
$ep = [System.Runtime.InteropServices.Marshal]::GetObjectForIUnknown($ptr) -as [IAudioEndpointVolume]
$g = [System.Guid]::Empty; $ep.SetMasterVolumeLevelScalar($vol,[ref]$g)
"""
                _ps(script)
                return f"Volume impostato al {livello}%."
            elif azione in key_map:
                key = key_map[azione]
                times = 1 if azione == "muta" else passi
                cmd = "$wsh = New-Object -ComObject wscript.shell; " + "; ".join([f"$wsh.SendKeys({key})"] * times)
                _ps(cmd)
                labels = {"su": "aumentato", "giu": "diminuito", "muta": "mutato/smutato"}
                return f"Volume {labels[azione]}."
            return "Azione volume non riconosciuta. Usa: su, giu, muta, imposta."

        elif name == "screenshot":
            path = _take_screenshot()
            if args.get("apri", False):
                os.startfile(path)
            return f"Screenshot salvato in {path}."

        elif name == "leggi_schermo":
            path = _take_screenshot()
            if not os.path.exists(path):
                return "Non sono riuscita a catturare lo schermo."
            with open(path, "rb") as f:
                img_bytes = f.read()
            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
            img_part = types.Part.from_bytes(data=img_bytes, mime_type="image/png")
            resp = client.models.generate_content(
                model="gemini-3.1-flash-lite",
                contents=[types.Content(role="user", parts=[
                    img_part,
                    types.Part(text="Descrivi brevemente cosa vedi sullo schermo in italiano. Sii conciso."),
                ])],
            )
            return resp.text.strip()

        elif name == "imposta_timer":
            secondi = int(args.get("secondi", 60))
            messaggio = args.get("messaggio", "Timer scaduto!")
            def _fire():
                import time; time.sleep(secondi)
                REMINDER_QUEUE.put(messaggio)
            threading.Thread(target=_fire, daemon=True).start()
            m, s = divmod(secondi, 60)
            h, m = divmod(m, 60)
            parts = []
            if h: parts.append(f"{h} or{'a' if h==1 else 'e'}")
            if m: parts.append(f"{m} minut{'o' if m==1 else 'i'}")
            if s: parts.append(f"{s} second{'o' if s==1 else 'i'}")
            return f"Timer impostato per {' e '.join(parts)}."

        elif name == "esegui_comando":
            comando = args.get("comando", "")
            shell = args.get("shell", "powershell").lower()
            if shell == "cmd":
                result = subprocess.run(["cmd", "/c", comando], capture_output=True, text=True, timeout=15)
            else:
                result = subprocess.run(["powershell", "-NoProfile", "-Command", comando],
                                        capture_output=True, text=True, timeout=15)
            out = (result.stdout + result.stderr).strip()
            return out[:2000] if out else "Comando eseguito senza output."

        elif name == "gestisci_finestra":
            app = args.get("app", "").lower()
            azione = args.get("azione", "").lower()
            proc_map = {
                "chrome": "chrome", "firefox": "firefox", "edge": "msedge",
                "notepad": "notepad", "word": "winword", "excel": "excel",
                "discord": "discord", "spotify": "spotify", "teams": "teams",
                "explorer": "explorer", "esplora file": "explorer",
            }
            proc = proc_map.get(app, app)
            if azione == "chiudi":
                out = _ps(f"Stop-Process -Name '{proc}' -Force -ErrorAction SilentlyContinue")
                return f"{app} chiuso."
            elif azione == "minimizza":
                script = f"""
Add-Type @"
using System; using System.Runtime.InteropServices;
public class W {{ [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n); }}
"@
Get-Process '{proc}' -ErrorAction SilentlyContinue | ForEach-Object {{ [W]::ShowWindow($_.MainWindowHandle, 6) }}
"""
                _ps(script)
                return f"{app} minimizzato."
            elif azione == "massimizza":
                script = f"""
Add-Type @"
using System; using System.Runtime.InteropServices;
public class W {{ [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n); }}
"@
Get-Process '{proc}' -ErrorAction SilentlyContinue | ForEach-Object {{ [W]::ShowWindow($_.MainWindowHandle, 3) }}
"""
                _ps(script)
                return f"{app} massimizzato."
            elif azione == "focalizza":
                script = f"(New-Object -ComObject wscript.shell).AppActivate('{app}')"
                _ps(script)
                return f"{app} portato in primo piano."
            return "Azione non riconosciuta. Usa: focalizza, minimizza, massimizza, chiudi."

        elif name == "leggi_email":
            quante = int(args.get("quante", 5))
            script = f"""
$outlook = New-Object -ComObject Outlook.Application
$ns = $outlook.GetNamespace("MAPI")
$inbox = $ns.GetDefaultFolder(6)
$emails = $inbox.Items | Sort-Object ReceivedTime -Descending | Select-Object -First {quante}
$emails | ForEach-Object {{ Write-Output "DA: $($_.SenderName) | OGG: $($_.Subject) | $($_.ReceivedTime.ToString('dd/MM HH:mm'))" }}
"""
            out = _ps(script, timeout=20)
            return out if out else "Nessuna email trovata o Outlook non disponibile."

        elif name == "spegni_pc":
            azione = args.get("azione", "spegni").lower()
            ritardo = int(args.get("ritardo", 30))
            annulla = args.get("annulla", False)
            if annulla:
                subprocess.run(["shutdown", "/a"], capture_output=True)
                return "Spegnimento annullato."
            elif azione == "riavvia":
                subprocess.run(["shutdown", "/r", "/t", str(ritardo)], capture_output=True)
                return f"Il PC si riavvierà tra {ritardo} secondi."
            else:
                subprocess.run(["shutdown", "/s", "/t", str(ritardo)], capture_output=True)
                return f"Il PC si spegnerà tra {ritardo} secondi."

        elif name == "leggi_calendario":
            giorni = int(args.get("giorni", 1))
            script = f"""
$outlook = New-Object -ComObject Outlook.Application
$ns = $outlook.GetNamespace("MAPI")
$cal = $ns.GetDefaultFolder(9)
$start = Get-Date
$end = $start.AddDays({giorni})
$items = $cal.Items
$items.IncludeRecurrences = $true
$items.Sort("[Start]")
$filter = "[Start] >= '$($start.ToString('g'))' AND [Start] <= '$($end.ToString('g'))'"
$found = $items.Restrict($filter)
$found | ForEach-Object {{ Write-Output "$($_.Start.ToString('dd/MM HH:mm')) - $($_.Subject)" }}
"""
            out = _ps(script, timeout=20)
            return out if out else "Nessun evento trovato o Outlook non disponibile."

        elif name == "apri_fotocamera":
            if _CAMERA is None:
                return "Modulo fotocamera non inizializzato."
            _CAMERA.open()
            return "Fotocamera aperta."

        elif name == "analizza_fotocamera":
            if _CAMERA is None:
                return "Modulo fotocamera non inizializzato."
            if not _CAMERA.is_open():
                _CAMERA.open()
                import time; time.sleep(1.5)
            domanda = args.get("domanda", "Cosa vedi nell'immagine?")
            return _CAMERA.capture_and_analyze(domanda)

        elif name == "chiudi_fotocamera":
            if _CAMERA is None:
                return "Modulo fotocamera non inizializzato."
            _CAMERA.close()
            return "Fotocamera chiusa."

        elif name == "apri_editor":
            if _EDITOR is None:
                return "Modulo editor non inizializzato."
            filepath = args.get("file", "").strip() or None
            _EDITOR.open(filepath)
            return f"Editor aperto{' con ' + filepath if filepath else ''}."

        elif name == "scrivi_codice_editor":
            if _EDITOR is None:
                return "Modulo editor non inizializzato."
            codice    = args.get("codice", "")
            nome_file = args.get("nome_file", "").strip() or None
            if nome_file and not os.path.isabs(nome_file):
                nome_file = str(Path.home() / "Desktop" / nome_file)
            _EDITOR.insert_code(codice, nome_file)
            return f"Codice inserito nell'editor{' come ' + nome_file if nome_file else ''}."

        elif name == "leggi_codice_editor":
            if _EDITOR is None:
                return "Modulo editor non inizializzato."
            code = _EDITOR.get_code()
            return code[:4000] if code else "(editor vuoto)"

        elif name == "esegui_nel_terminale":
            if _EDITOR is None:
                return "Modulo editor non inizializzato."
            comando = args.get("comando", "").strip()
            if not comando:
                return "Nessun comando specificato."
            _EDITOR.run_in_terminal(comando)
            return f"Comando avviato nel terminale: {comando}"

        elif name == "clicca":
            import pyautogui
            x    = int(args.get("x", 0))
            y    = int(args.get("y", 0))
            tipo = args.get("tipo", "sinistro").lower()
            passi = int(args.get("passi", 3))
            pyautogui.FAILSAFE = False
            if tipo == "destro":
                pyautogui.rightClick(x, y)
            elif tipo == "doppio":
                pyautogui.doubleClick(x, y)
            elif tipo == "scorri_su":
                pyautogui.scroll(passi, x=x, y=y)
            elif tipo == "scorri_giu":
                pyautogui.scroll(-passi, x=x, y=y)
            else:
                pyautogui.click(x, y)
            return f"Click {tipo} in ({x}, {y})."

        elif name == "digita":
            import pyautogui
            import time as _t
            testo     = args.get("testo", "")
            intervallo = float(args.get("intervallo", 0.03))
            pyautogui.FAILSAFE = False
            pyautogui.typewrite(testo, interval=intervallo)
            return f"Digitato: {testo[:60]}{'...' if len(testo) > 60 else ''}"

        elif name == "premi_tasto":
            import pyautogui
            tasto = args.get("tasto", "").lower().strip()
            volte = int(args.get("volte", 1))
            pyautogui.FAILSAFE = False
            if "+" in tasto:
                keys = [k.strip() for k in tasto.split("+")]
                for _ in range(volte):
                    pyautogui.hotkey(*keys)
            else:
                for _ in range(volte):
                    pyautogui.press(tasto)
            return f"Tasto '{tasto}' premuto {volte} volt{'a' if volte == 1 else 'e'}."

        elif name == "trova_e_clicca":
            import pyautogui, json
            descrizione = args.get("descrizione", "")
            tipo_click  = args.get("tipo_click", "sinistro").lower()
            pyautogui.FAILSAFE = False

            path = _take_screenshot()
            with open(path, "rb") as f:
                img_bytes = f.read()

            client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
            img_part = types.Part.from_bytes(data=img_bytes, mime_type="image/png")
            prompt = (
                f"Trova '{descrizione}' nello screenshot. "
                "Rispondi SOLO con un JSON nel formato: {{\"x\": 123, \"y\": 456}} "
                "con le coordinate pixel del centro dell'elemento. "
                "Se non lo trovi rispondi: {{\"errore\": \"non trovato\"}}"
            )
            resp = client.models.generate_content(
                model="gemini-2.0-flash",
                contents=[types.Content(role="user", parts=[
                    img_part, types.Part(text=prompt),
                ])],
            )
            raw = resp.text.strip()
            m = re.search(r'\{.*?\}', raw, re.DOTALL)
            if not m:
                return f"Gemini non ha trovato '{descrizione}' sullo schermo."
            data = json.loads(m.group())
            if "errore" in data:
                return f"Elemento '{descrizione}' non trovato sullo schermo."
            x, y = int(data["x"]), int(data["y"])
            if tipo_click == "destro":
                pyautogui.rightClick(x, y)
            elif tipo_click == "doppio":
                pyautogui.doubleClick(x, y)
            else:
                pyautogui.click(x, y)
            return f"Ho trovato '{descrizione}' in ({x}, {y}) e cliccato."

        elif name == "posizione_mouse":
            import pyautogui
            pos = pyautogui.position()
            return f"Il mouse è in ({pos.x}, {pos.y})."

        elif name == "manda_whatsapp":
            import pyautogui
            import time as _time
            contatto = args.get("contatto", "").strip()
            messaggio = args.get("messaggio", "").strip()
            if not contatto or not messaggio:
                return "Contatto o messaggio mancante."

            # Verifica se WhatsApp è già aperto, altrimenti aprilo
            wa_open = _ps("(Get-Process -Name 'WhatsApp' -ErrorAction SilentlyContinue).Id")
            if not wa_open.strip():
                subprocess.Popen("whatsapp", shell=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                _time.sleep(4.0)  # attendi avvio completo
            else:
                _time.sleep(0.5)

            # Porta WhatsApp in primo piano e attendi focus
            _ps("(New-Object -ComObject wscript.shell).AppActivate('WhatsApp')")
            _time.sleep(0.8)

            # Cerca il contatto: usa Ctrl+F e incolla (più affidabile di typewrite)
            contatto_escaped = contatto.replace("'", "\\'")
            _ps(f"Set-Clipboard -Value '{contatto_escaped}'")
            pyautogui.hotkey("ctrl", "f")
            _time.sleep(0.6)
            # Pulisci eventuale testo precedente nella barra di ricerca
            pyautogui.hotkey("ctrl", "a")
            _time.sleep(0.1)
            pyautogui.hotkey("ctrl", "v")
            _time.sleep(2.2)  # attendi caricamento risultati

            # Premi Enter per aprire la chat del primo risultato
            pyautogui.press("enter")
            _time.sleep(1.0)

            # Premi Escape per chiudere la barra di ricerca (a volte rimane aperta)
            pyautogui.press("escape")
            _time.sleep(0.4)

            # Clicca sulla casella di testo del messaggio (Alt+M in WhatsApp Desktop)
            pyautogui.hotkey("alt", "m")
            _time.sleep(0.3)

            # Incolla e invia il messaggio
            messaggio_escaped = messaggio.replace("'", "\\'")
            _ps(f"Set-Clipboard -Value '{messaggio_escaped}'")
            pyautogui.hotkey("ctrl", "v")
            _time.sleep(0.5)
            pyautogui.press("enter")
            _time.sleep(0.4)

            return f"Messaggio inviato a {contatto}: \"{messaggio[:60]}{'...' if len(messaggio)>60 else ''}\""

        elif name == "leggi_whatsapp":
            import pyautogui, time as _time
            domanda = args.get("domanda", "Cosa mostrano i messaggi recenti?")

            # Porta WhatsApp in primo piano
            _ps("(New-Object -ComObject wscript.shell).AppActivate('WhatsApp')")
            _time.sleep(0.5)

            # Screenshot della finestra WhatsApp
            path = _take_screenshot()
            with open(path, "rb") as f:
                img_bytes = f.read()

            prompt = (
                f"{domanda}\n\n"
                "Stai guardando uno screenshot di WhatsApp Desktop. "
                "Leggi e trascrivi i messaggi visibili, indicando mittente e testo. "
                "Rispondi in italiano in modo conciso."
            )
            return _analyze_image(img_bytes, prompt)

        # ── Telefono Android (ADB) ─────────────────────────────────────────────
        elif name == "specchia_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.specchia_schermo(solo_visualizza=True)

        elif name == "controlla_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.controlla_telefono()

        elif name == "chiudi_specchio_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.chiudi_specchio()

        elif name == "screenshot_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            domanda = args.get("domanda", "Cosa mostra lo schermo del telefono?")
            return _PHONE.screenshot_analizza(_analyze_image, domanda)

        elif name == "info_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.info_telefono()

        elif name == "dispositivi_adb":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.dispositivi_connessi()

        elif name == "invia_testo_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.invia_testo(args.get("testo", ""))

        elif name == "premi_tasto_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.premi_tasto(args.get("tasto", ""))

        elif name == "tocca_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.tocca(int(args.get("x", 0)), int(args.get("y", 0)))

        elif name == "scorri_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.scorri(args.get("direzione", "su"))

        elif name == "leggi_notifiche_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.leggi_notifiche()

        elif name == "stato_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.stato_telefono()

        elif name == "comando_shell_telefono":
            if _PHONE is None:
                return "Modulo telefono non inizializzato."
            return _PHONE.esegui_comando(args.get("comando", ""))

        else:
            return f"Strumento '{name}' non riconosciuto."
    except Exception as e:
        return f"Errore in {name}: {e}"


class Brain:
    def __init__(self):
        self._client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        self._history: list[types.Content] = []
        self._config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.7,
            tools=_TOOLS,
        )

    def think(self, text: str) -> str:
        self._history.append(types.Content(role="user", parts=[types.Part(text=text)]))
        for attempt in range(3):
            try:
                resp = self._client.models.generate_content(
                    model="gemini-3.1-flash-lite",
                    contents=self._history,
                    config=self._config,
                )
                for _ in range(5):
                    fn_parts = [p for p in resp.candidates[0].content.parts
                                if hasattr(p, "function_call") and p.function_call and p.function_call.name]
                    if not fn_parts:
                        break
                    self._history.append(resp.candidates[0].content)
                    tool_results = []
                    for p in fn_parts:
                        fc = p.function_call
                        result = _execute_tool(fc.name, dict(fc.args))
                        print(f"[Tool] {fc.name}({dict(fc.args)}) → {result[:80]}")
                        tool_results.append(types.Part(
                            function_response=types.FunctionResponse(
                                name=fc.name, response={"result": result}
                            )
                        ))
                    self._history.append(types.Content(role="user", parts=tool_results))
                    resp = self._client.models.generate_content(
                        model="gemini-3.1-flash-lite",
                        contents=self._history,
                        config=self._config,
                    )
                answer = resp.text.strip()
                self._history.append(types.Content(role="model", parts=[types.Part(text=answer)]))
                return answer
            except Exception as e:
                print(f"[Brain error] tentativo {attempt+1}: {type(e).__name__}: {e}")
                if attempt < 2:
                    import time; time.sleep(2)
        self._history.pop()
        return "Mi dispiace Filippo, il servizio è temporaneamente non disponibile."

    def greeting(self) -> str:
        hour = datetime.datetime.now().hour
        moment = "mattina" if hour < 12 else "pomeriggio" if hour < 18 else "sera"
        day = datetime.datetime.now().strftime("%A %d %B %Y")
        return self.think(
            f"Dai il benvenuto a Filippo. È {moment}, {day}. "
            "Sii breve, calorosa e professionale, come JARVIS all'avvio del sistema."
        )
