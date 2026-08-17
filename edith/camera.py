"""EDITH Camera — Live webcam with Gemini Vision analysis."""

import tkinter as tk
import threading
import queue
import io
import os
import datetime

try:
    import cv2
    _CV2_OK = True
except ImportError:
    _CV2_OK = False

try:
    from PIL import Image, ImageTk
    _PIL_OK = True
except ImportError:
    _PIL_OK = False

BG      = "#06080e"
BG2     = "#090e18"
BG3     = "#0d1524"
ACCENT  = "#00d4f0"
ACCENT2 = "#006880"
TEXT    = "#88bcd4"
TEXT_DIM= "#1e3e50"
WHITE   = "#cce8fa"
DANGER  = "#ff3e5c"
SUCCESS = "#00e8a8"
WARN    = "#ff9f4a"
BORDER  = "#0c1c28"


class CameraWindow:
    def __init__(self):
        self._cap           = None
        self._running       = False
        self._window        = None
        self._photo         = None
        self._current_frame = None
        self._analyze_cb    = None
        self._result_q      = queue.Queue()
        self._auto_mode     = False
        self._auto_interval = 5000   # ms
        self._auto_job      = None
        self._history       = []     # list of (timestamp, result)

    def set_analyze_callback(self, fn):
        self._analyze_cb = fn

    # ── Public open/close ─────────────────────────────────────────────────────

    def open(self):
        if not _CV2_OK or not _PIL_OK:
            self._show_error("Installa opencv-python e Pillow:\npip install opencv-python Pillow")
            return
        if self._window and self._window.winfo_exists():
            self._window.lift()
            return

        self._cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self._cap.isOpened():
            self._show_error("Fotocamera non trovata o non accessibile.")
            return

        self._running = True
        self._window  = tk.Toplevel()
        self._window.title("EDITH · Fotocamera Live")
        self._window.configure(bg=BG)
        self._window.resizable(False, False)
        self._window.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._update_frame()
        self._poll_results()

    def close(self):
        self._auto_mode = False
        if self._auto_job and self._window and self._window.winfo_exists():
            self._window.after_cancel(self._auto_job)
        self._auto_job = None
        self._running  = False
        if self._cap:
            self._cap.release()
            self._cap = None
        if self._window and self._window.winfo_exists():
            self._window.destroy()
        self._window = None

    def is_open(self):
        return self._window is not None and self._window.winfo_exists()

    def capture_and_analyze(self, question: str) -> str:
        if not self.is_open() or self._current_frame is None:
            return "Fotocamera non aperta."
        frame = self._current_frame.copy()
        return self._run_analysis(frame, question)

    # ── Build UI ──────────────────────────────────────────────────────────────

    def _build(self):
        # Top accent stripe
        tk.Frame(self._window, bg=ACCENT, height=2).pack(fill="x")

        # Title bar
        bar = tk.Frame(self._window, bg=BG2, height=40)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        tk.Label(bar, text="EDITH  ·  FOTOCAMERA LIVE",
                 bg=BG2, fg=WHITE,
                 font=("Bahnschrift", 11, "bold")).pack(side="left", padx=14, pady=8)

        close_lbl = tk.Label(bar, text="✕", bg=BG2, fg=TEXT_DIM,
                              font=("Segoe UI", 13), cursor="hand2")
        close_lbl.pack(side="right", padx=14)
        close_lbl.bind("<Button-1>", lambda e: self.close())
        close_lbl.bind("<Enter>", lambda e: close_lbl.config(fg=DANGER))
        close_lbl.bind("<Leave>", lambda e: close_lbl.config(fg=TEXT_DIM))

        tk.Frame(self._window, bg=BORDER, height=1).pack(fill="x")

        # Camera canvas — 640×480
        self._canvas = tk.Canvas(self._window, width=640, height=480,
                                  bg="black", highlightthickness=0)
        self._canvas.pack()

        # Overlay status text on canvas
        self._canvas_status = self._canvas.create_text(
            8, 8, anchor="nw", text="", fill=ACCENT,
            font=("Segoe UI", 8)
        )

        tk.Frame(self._window, bg=BORDER, height=1).pack(fill="x")

        # Controls row 1: question + analyze
        ctrl = tk.Frame(self._window, bg=BG2, height=52)
        ctrl.pack(fill="x")
        ctrl.pack_propagate(False)

        self._entry = tk.Entry(ctrl, bg=BG3, fg=WHITE,
                                insertbackground=ACCENT,
                                font=("Segoe UI", 11), relief="flat", bd=0,
                                width=30)
        self._entry.pack(side="left", padx=14, pady=12, ipady=4)
        self._entry.insert(0, "Cosa vuoi sapere?")
        self._entry.bind("<FocusIn>",  self._entry_focus_in)
        self._entry.bind("<FocusOut>", self._entry_focus_out)
        self._entry.bind("<Return>",   self._on_analyze)

        btn_analyze = tk.Label(ctrl, text="  ANALIZZA  ", bg=ACCENT, fg=BG,
                                font=("Segoe UI", 9, "bold"), cursor="hand2",
                                padx=6, pady=5)
        btn_analyze.pack(side="left")
        btn_analyze.bind("<Button-1>", self._on_analyze)
        btn_analyze.bind("<Enter>", lambda e: btn_analyze.config(bg=WHITE))
        btn_analyze.bind("<Leave>", lambda e: btn_analyze.config(bg=ACCENT))

        # Auto mode toggle
        self._auto_btn = tk.Label(ctrl, text="  AUTO OFF  ", bg=BG3, fg=TEXT,
                                   font=("Segoe UI", 9, "bold"), cursor="hand2",
                                   padx=6, pady=5)
        self._auto_btn.pack(side="left", padx=(8, 0))
        self._auto_btn.bind("<Button-1>", self._toggle_auto)
        self._auto_btn.bind("<Enter>", lambda e: self._auto_btn.config(fg=WHITE))
        self._auto_btn.bind("<Leave>", lambda e: self._auto_btn.config(
            fg=SUCCESS if self._auto_mode else TEXT))

        # Save screenshot button
        btn_save = tk.Label(ctrl, text="  📷  ", bg=BG3, fg=WARN,
                             font=("Segoe UI", 10), cursor="hand2",
                             padx=4, pady=5)
        btn_save.pack(side="left", padx=(8, 0))
        btn_save.bind("<Button-1>", self._save_screenshot)
        btn_save.bind("<Enter>", lambda e: btn_save.config(bg=BG2))
        btn_save.bind("<Leave>", lambda e: btn_save.config(bg=BG3))

        self._status_lbl = tk.Label(ctrl, text="", bg=BG2, fg=ACCENT,
                                     font=("Segoe UI", 8))
        self._status_lbl.pack(side="left", padx=12)

        tk.Frame(self._window, bg=BORDER, height=1).pack(fill="x")

        # Result area (scrollable, shows history)
        result_frame = tk.Frame(self._window, bg=BG)
        result_frame.pack(fill="x")

        scrollbar = tk.Scrollbar(result_frame, bg=BG2, troughcolor=BG,
                                  highlightthickness=0, bd=0)
        scrollbar.pack(side="right", fill="y")

        self._result_txt = tk.Text(result_frame, bg=BG, fg=TEXT,
                                    font=("Segoe UI", 9), relief="flat", bd=0,
                                    height=6, wrap="word", state="disabled",
                                    padx=14, pady=8,
                                    yscrollcommand=scrollbar.set)
        self._result_txt.pack(fill="x", side="left", expand=True)
        scrollbar.config(command=self._result_txt.yview)

        self._result_txt.tag_config("ts", foreground=TEXT_DIM, font=("Segoe UI", 7))
        self._result_txt.tag_config("result", foreground=TEXT)
        self._result_txt.tag_config("auto", foreground=ACCENT2, font=("Segoe UI", 7))

    # ── Frame update ──────────────────────────────────────────────────────────

    def _update_frame(self):
        if not self._running or not self._cap:
            return
        ret, frame = self._cap.read()
        if ret:
            self._current_frame = frame.copy()
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb).resize((640, 480))
            self._photo = ImageTk.PhotoImage(img)
            self._canvas.create_image(0, 0, anchor="nw", image=self._photo)
            # Keep overlay on top
            self._canvas.tag_raise(self._canvas_status)
        if self._running and self._window and self._window.winfo_exists():
            self._window.after(33, self._update_frame)

    # ── Auto mode ─────────────────────────────────────────────────────────────

    def _toggle_auto(self, event=None):
        self._auto_mode = not self._auto_mode
        if self._auto_mode:
            self._auto_btn.config(text="  AUTO ON  ", bg=SUCCESS, fg=BG)
            self._canvas.itemconfig(self._canvas_status, text="● AUTO")
            self._schedule_auto()
        else:
            if self._auto_job and self._window and self._window.winfo_exists():
                self._window.after_cancel(self._auto_job)
            self._auto_job = None
            self._auto_btn.config(text="  AUTO OFF  ", bg=BG3, fg=TEXT)
            self._canvas.itemconfig(self._canvas_status, text="")

    def _schedule_auto(self):
        if not self._auto_mode:
            return
        self._auto_job = self._window.after(self._auto_interval, self._run_auto)

    def _run_auto(self):
        if not self._auto_mode or not self._running:
            return
        if self._current_frame is not None:
            frame = self._current_frame.copy()
            question = self._entry.get().strip()
            if not question or question == "Cosa vuoi sapere?":
                question = "Descrivi brevemente cosa vedi nell'immagine."
            self._status_lbl.config(text="Auto analisi...")
            threading.Thread(target=self._analyze_thread,
                             args=(frame, question, True), daemon=True).start()
        self._schedule_auto()

    # ── Screenshot save ───────────────────────────────────────────────────────

    def _save_screenshot(self, event=None):
        if self._current_frame is None:
            return
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(desktop, f"EDITH_cam_{ts}.png")
        try:
            cv2.imwrite(path, self._current_frame)
            self._status_lbl.config(text=f"Salvato: {os.path.basename(path)}")
            self._window.after(3000, lambda: self._status_lbl.config(text=""))
        except Exception as ex:
            self._status_lbl.config(text=f"Errore salvataggio: {ex}")

    # ── Analysis ──────────────────────────────────────────────────────────────

    def _entry_focus_in(self, e):
        if self._entry.get() == "Cosa vuoi sapere?":
            self._entry.delete(0, "end")

    def _entry_focus_out(self, e):
        if not self._entry.get().strip():
            self._entry.insert(0, "Cosa vuoi sapere?")

    def _on_analyze(self, event=None):
        question = self._entry.get().strip()
        if question == "Cosa vuoi sapere?":
            question = "Cosa vedi? Descrivi in dettaglio cosa è presente nell'immagine."
        if self._current_frame is None:
            return
        frame = self._current_frame.copy()
        self._status_lbl.config(text="Analisi in corso...")
        threading.Thread(target=self._analyze_thread,
                         args=(frame, question, False), daemon=True).start()

    def _analyze_thread(self, frame, question, is_auto=False):
        result = self._run_analysis(frame, question)
        self._result_q.put((result, is_auto))

    def _run_analysis(self, frame, question: str) -> str:
        if not self._analyze_cb:
            return "Callback di analisi non impostata."
        try:
            rgb  = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img  = Image.fromarray(rgb)
            buf  = io.BytesIO()
            img.save(buf, format="PNG")
            png_bytes = buf.getvalue()
            return self._analyze_cb(png_bytes, question)
        except Exception as ex:
            return f"Errore analisi: {ex}"

    def _poll_results(self):
        try:
            while True:
                item = self._result_q.get_nowait()
                result, is_auto = item
                self._status_lbl.config(text="")
                self._append_result(result, is_auto)
        except queue.Empty:
            pass
        if self._window and self._window.winfo_exists():
            self._window.after(200, self._poll_results)

    def _append_result(self, text: str, is_auto: bool):
        self._result_txt.config(state="normal")
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        label = "AUTO" if is_auto else "ANALISI"
        self._result_txt.insert("end", f"[{ts}] {label}\n", "ts")
        self._result_txt.insert("end", text + "\n\n", "result")
        self._result_txt.see("end")
        self._result_txt.config(state="disabled")
        self._history.append((ts, text))
        if len(self._history) > 20:
            self._history.pop(0)

    def get_last_result(self) -> str:
        if self._history:
            return self._history[-1][1]
        return ""

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _show_error(self, msg: str):
        win = tk.Toplevel()
        win.title("EDITH · Errore Fotocamera")
        win.configure(bg=BG)
        win.geometry("360x140")
        tk.Frame(win, bg=DANGER, height=2).pack(fill="x")
        tk.Label(win, text=msg, bg=BG, fg=TEXT,
                 font=("Segoe UI", 10), wraplength=320,
                 justify="left").pack(padx=20, pady=20)
