"""EDITH Editor & Terminale — code editor with integrated terminal."""

import tkinter as tk
from tkinter import filedialog
import subprocess
import threading
import queue
import os
import re

BG      = "#06080e"
BG2     = "#090e18"
BG3     = "#0d1524"
ACCENT  = "#00d4f0"
ACCENT2 = "#006880"
TEXT    = "#88bcd4"
TEXT_DIM= "#1e3e50"
TEXT_MID= "#3a6878"
WHITE   = "#cce8fa"
DANGER  = "#ff3e5c"
SUCCESS = "#00e8a8"
WARN    = "#ff9f4a"
BORDER  = "#0c1c28"

# ── Syntax patterns (Python) ──────────────────────────────────────────────────

_PATTERNS = [
    ("comment", r"#[^\n]*"),
    ("string3", r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\''),
    ("string1", r'"[^"\\\n]*(\\.[^"\\\n]*)*"|\'[^\'\\\n]*(\\.[^\'\\\n]*)*\''),
    ("number",  r'\b0x[0-9a-fA-F]+|\b\d+\.?\d*([eE][+-]?\d+)?'),
    ("decorator", r'@\w+'),
    ("keyword", r'\b(?:def|class|import|from|return|if|else|elif|for|while|try|'
                r'except|finally|with|as|pass|break|continue|True|False|None|'
                r'and|or|not|in|is|lambda|yield|async|await|global|nonlocal|raise|del|assert)\b'),
    ("builtin", r'\b(?:print|len|range|type|str|int|float|list|dict|set|tuple|bool|'
                r'open|enumerate|zip|map|filter|super|isinstance|hasattr|getattr|'
                r'setattr|repr|id|hex|bin|abs|max|min|sum|sorted|reversed|any|all|'
                r'input|object|property|staticmethod|classmethod)\b'),
    ("funcname",r'(?<=def )\w+'),
    ("classname",r'(?<=class )\w+'),
]

_TAG_COLORS = {
    "keyword":   "#569cd6",
    "builtin":   "#4ec9b0",
    "string3":   "#ce9178",
    "string1":   "#ce9178",
    "number":    "#b5cea8",
    "comment":   "#6a9955",
    "decorator": "#c586c0",
    "funcname":  "#dcdcaa",
    "classname": "#4ec9b0",
    "edith":     ACCENT,
}


class EditorTerminal:
    def __init__(self):
        self._window       = None
        self._current_file = None
        self._process      = None
        self._out_queue    = queue.Queue()
        self._history      = []
        self._hist_idx     = -1
        self._cwd          = os.path.expanduser("~")

    # ── Public API ────────────────────────────────────────────────────────────

    def open(self, filepath: str | None = None):
        if self._window and self._window.winfo_exists():
            self._window.lift()
            if filepath:
                self._window.after(50, lambda: self._load_file(filepath))
            return
        self._window = tk.Toplevel()
        self._window.title("EDITH · Editor & Terminale")
        self._window.configure(bg=BG)
        self._window.geometry("1150x720")
        self._window.minsize(700, 500)
        self._window.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build()
        if filepath:
            self._window.after(100, lambda: self._load_file(filepath))

    def close(self):
        self._on_close()

    def is_open(self) -> bool:
        return self._window is not None and self._window.winfo_exists()

    def insert_code(self, code: str, filename: str | None = None):
        """EDITH writes code into the editor."""
        if not self.is_open():
            self.open()
            self._window.after(150, lambda: self._do_insert(code, filename))
        else:
            self._do_insert(code, filename)

    def _do_insert(self, code: str, filename: str | None):
        self._editor.delete("1.0", "end")
        self._editor.insert("1.0", code, "edith")
        if filename:
            self._current_file = filename
            self._filepath_var.set(filename)
            self._window.title(f"EDITH · {os.path.basename(filename)}")
        self._update_linenos()
        self._highlight()

    def get_code(self) -> str:
        if not self.is_open():
            return ""
        return self._editor.get("1.0", "end-1c")

    def run_in_terminal(self, cmd: str):
        """EDITH runs a command in the integrated terminal."""
        if not self.is_open():
            self.open()
            self._window.after(200, lambda: self._execute(cmd, echo=True))
        else:
            self._execute(cmd, echo=True)

    # ── Build ─────────────────────────────────────────────────────────────────

    def _build(self):
        # Top stripe
        tk.Frame(self._window, bg=ACCENT, height=2).pack(fill="x")

        # ── Title bar ─────────────────────────────────────────────────────────
        bar = tk.Frame(self._window, bg=BG2, height=42)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        tk.Label(bar, text="EDITH  ·  EDITOR & TERMINALE",
                 bg=BG2, fg=WHITE,
                 font=("Bahnschrift", 11, "bold")).pack(side="left", padx=14, pady=10)

        # Toolbar buttons
        for label, cmd in [("NUOVO", self._new_file),
                            ("APRI",  self._open_file),
                            ("SALVA", self._save_file),
                            ("ESEGUI ▶", self._run_current)]:
            b = tk.Label(bar, text=label, bg=BG2, fg=ACCENT2,
                          font=("Segoe UI", 8, "bold"), cursor="hand2", padx=10)
            b.pack(side="right", pady=12)
            b.bind("<Button-1>", lambda e, c=cmd: c())
            b.bind("<Enter>", lambda e, w=b: w.config(fg=ACCENT))
            b.bind("<Leave>", lambda e, w=b: w.config(fg=ACCENT2))

        tk.Frame(self._window, bg=BORDER, height=1).pack(fill="x")

        # File path breadcrumb
        self._filepath_var = tk.StringVar(value="Nessun file — premi NUOVO o APRI")
        tk.Label(self._window, textvariable=self._filepath_var,
                 bg=BG, fg=TEXT_DIM, font=("Consolas", 8),
                 anchor="w").pack(fill="x", padx=10, pady=(3, 1))

        tk.Frame(self._window, bg=BORDER, height=1).pack(fill="x")

        # ── Paned: editor (top) + terminal (bottom) ───────────────────────────
        self._paned = tk.PanedWindow(self._window, orient="vertical",
                                      bg=BG2, sashwidth=5,
                                      sashrelief="flat", sashpad=0)
        self._paned.pack(fill="both", expand=True)

        # --- Editor panel ---
        ed_frame = tk.Frame(self._paned, bg=BG)
        self._paned.add(ed_frame, minsize=180, stretch="always")

        ed_inner = tk.Frame(ed_frame, bg=BG)
        ed_inner.pack(fill="both", expand=True)

        # Line numbers
        self._line_nums = tk.Text(
            ed_inner, width=5, bg=BG2, fg=TEXT_MID,
            font=("Consolas", 12), state="disabled",
            relief="flat", bd=0, padx=6, pady=4,
            selectbackground=BG2, cursor="arrow",
        )
        self._line_nums.pack(side="left", fill="y")
        tk.Frame(ed_inner, bg=BORDER, width=1).pack(side="left", fill="y")

        # Code editor
        self._editor = tk.Text(
            ed_inner, bg=BG3, fg=WHITE,
            insertbackground=ACCENT,
            font=("Consolas", 12), relief="flat", bd=0,
            padx=10, pady=4, undo=True,
            selectbackground=ACCENT2, selectforeground=WHITE,
            wrap="none", tabs=("    ",),
        )
        self._editor.pack(side="left", fill="both", expand=True)

        # Vertical scrollbar
        vsb = tk.Scrollbar(ed_inner, orient="vertical",
                            bg=BG2, troughcolor=BG, activebackground=ACCENT2,
                            command=self._on_vsb)
        vsb.pack(side="right", fill="y")
        self._editor.configure(
            yscrollcommand=lambda *a: (vsb.set(*a), self._sync_linenos())
        )

        # Horizontal scrollbar
        hsb = tk.Scrollbar(ed_frame, orient="horizontal",
                            bg=BG2, troughcolor=BG, activebackground=ACCENT2,
                            command=self._editor.xview)
        hsb.pack(fill="x")
        self._editor.configure(xscrollcommand=hsb.set)

        # Syntax tags
        for tag, color in _TAG_COLORS.items():
            self._editor.tag_config(tag, foreground=color)

        self._editor.bind("<KeyRelease>", self._on_key)
        self._editor.bind("<Tab>", self._on_tab)

        # --- Terminal panel ---
        term_frame = tk.Frame(self._paned, bg=BG)
        self._paned.add(term_frame, minsize=120, stretch="never")

        # Terminal header
        thdr = tk.Frame(term_frame, bg=BG2, height=26)
        thdr.pack(fill="x")
        thdr.pack_propagate(False)
        tk.Label(thdr, text="TERMINALE", bg=BG2, fg=TEXT_DIM,
                 font=("Segoe UI", 7, "bold")).pack(side="left", padx=10, pady=5)

        kill_btn = tk.Label(thdr, text="STOP ■", bg=BG2, fg=TEXT_DIM,
                             font=("Segoe UI", 7), cursor="hand2")
        kill_btn.pack(side="right", padx=10)
        kill_btn.bind("<Button-1>", lambda e: self._kill_process())

        clr_btn = tk.Label(thdr, text="PULISCI", bg=BG2, fg=TEXT_DIM,
                            font=("Segoe UI", 7), cursor="hand2")
        clr_btn.pack(side="right", padx=4)
        clr_btn.bind("<Button-1>", lambda e: self._clear_term())

        tk.Frame(term_frame, bg=BORDER, height=1).pack(fill="x")

        # Terminal output
        self._term_out = tk.Text(
            term_frame, bg=BG, fg=SUCCESS,
            font=("Consolas", 11), relief="flat", bd=0,
            state="disabled", padx=8, pady=4,
            selectbackground=ACCENT2, selectforeground=WHITE,
            wrap="word",
        )
        self._term_out.pack(fill="both", expand=True)
        self._term_out.tag_config("err",    foreground=DANGER)
        self._term_out.tag_config("meta",   foreground=WARN)
        self._term_out.tag_config("prompt", foreground=ACCENT)

        # Terminal input row
        tk.Frame(term_frame, bg=BORDER, height=1).pack(fill="x")
        inp_row = tk.Frame(term_frame, bg=BG2, height=34)
        inp_row.pack(fill="x")
        inp_row.pack_propagate(False)

        tk.Label(inp_row, text="❯", bg=BG2, fg=ACCENT,
                 font=("Consolas", 13)).pack(side="left", padx=(10, 4), pady=7)

        self._cwd_lbl = tk.Label(inp_row, text="~", bg=BG2, fg=TEXT_DIM,
                                   font=("Consolas", 9))
        self._cwd_lbl.pack(side="left")

        tk.Label(inp_row, text=" ❯ ", bg=BG2, fg=ACCENT2,
                 font=("Consolas", 10)).pack(side="left")

        self._term_in = tk.Entry(inp_row, bg=BG2, fg=WHITE,
                                  insertbackground=ACCENT,
                                  font=("Consolas", 11), relief="flat", bd=0)
        self._term_in.pack(side="left", fill="x", expand=True, pady=7)
        self._term_in.bind("<Return>",   self._on_term_enter)
        self._term_in.bind("<Up>",       self._hist_up)
        self._term_in.bind("<Down>",     self._hist_down)
        self._term_in.bind("<Tab>",      self._tab_complete)

        self._term_print(f"EDITH Terminal — {self._cwd}\n", "prompt")
        self._poll_output()

    # ── Editor helpers ────────────────────────────────────────────────────────

    def _on_tab(self, event):
        self._editor.insert("insert", "    ")
        return "break"

    def _on_key(self, event=None):
        self._update_linenos()
        self._highlight()

    def _on_vsb(self, *args):
        self._editor.yview(*args)
        self._sync_linenos()

    def _sync_linenos(self):
        self._line_nums.yview_moveto(self._editor.yview()[0])

    def _update_linenos(self):
        self._line_nums.config(state="normal")
        self._line_nums.delete("1.0", "end")
        n = self._editor.get("1.0", "end").count("\n")
        self._line_nums.insert("1.0", "\n".join(str(i + 1) for i in range(n)))
        self._line_nums.config(state="disabled")
        self._sync_linenos()

    def _highlight(self):
        code = self._editor.get("1.0", "end")
        for tag in _TAG_COLORS:
            if tag != "edith":
                self._editor.tag_remove(tag, "1.0", "end")
        for tag, pat in _PATTERNS:
            for m in re.finditer(pat, code):
                s = f"1.0+{m.start()}c"
                e = f"1.0+{m.end()}c"
                self._editor.tag_add(tag, s, e)

    # ── File ops ──────────────────────────────────────────────────────────────

    def _new_file(self):
        self._editor.delete("1.0", "end")
        self._current_file = None
        self._filepath_var.set("Nuovo file")
        self._window.title("EDITH · Editor & Terminale")
        self._update_linenos()

    def _open_file(self):
        path = filedialog.askopenfilename(
            title="Apri file",
            filetypes=[("Python", "*.py"), ("Testo", "*.txt"),
                       ("Tutti", "*.*")],
        )
        if path:
            self._load_file(path)

    def _load_file(self, path: str):
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self._editor.delete("1.0", "end")
            self._editor.insert("1.0", content)
            self._current_file = path
            self._cwd = os.path.dirname(path) or self._cwd
            self._update_cwd_display()
            self._filepath_var.set(path)
            self._window.title(f"EDITH · {os.path.basename(path)}")
            self._update_linenos()
            self._highlight()
        except Exception as ex:
            self._term_print(f"Errore apertura: {ex}\n", "err")

    def _save_file(self):
        if not self._current_file:
            path = filedialog.asksaveasfilename(
                defaultextension=".py",
                filetypes=[("Python", "*.py"), ("Testo", "*.txt"),
                           ("Tutti", "*.*")],
            )
            if not path:
                return
            self._current_file = path
            self._filepath_var.set(path)
        content = self._editor.get("1.0", "end-1c")
        with open(self._current_file, "w", encoding="utf-8") as f:
            f.write(content)
        self._window.title(f"EDITH · {os.path.basename(self._current_file)}")
        self._term_print(f"✓ Salvato: {self._current_file}\n", "meta")

    def _run_current(self):
        if not self._current_file:
            self._save_file()
        if self._current_file and self._current_file.endswith(".py"):
            self._execute(f'python "{self._current_file}"', echo=True)
        elif self._current_file:
            self._term_print("Solo file .py sono eseguibili direttamente.\n", "meta")

    # ── Terminal ──────────────────────────────────────────────────────────────

    def _on_term_enter(self, event=None):
        cmd = self._term_in.get().strip()
        if not cmd:
            return
        self._term_in.delete(0, "end")
        if self._history and self._history[-1] != cmd:
            self._history.append(cmd)
        elif not self._history:
            self._history.append(cmd)
        self._hist_idx = -1
        self._execute(cmd, echo=True)

    def _execute(self, cmd: str, echo: bool = False):
        if echo:
            self._term_print(f"❯ {cmd}\n", "prompt")

        # Handle cd locally
        cd_match = re.match(r'^cd\s+"?(.+?)"?\s*$', cmd.strip())
        if cd_match:
            target = os.path.expanduser(cd_match.group(1))
            if not os.path.isabs(target):
                target = os.path.join(self._cwd, target)
            if os.path.isdir(target):
                self._cwd = os.path.normpath(target)
                self._update_cwd_display()
                self._term_print(f"→ {self._cwd}\n", "meta")
            else:
                self._term_print(f"Cartella non trovata: {target}\n", "err")
            return

        def run():
            try:
                proc = subprocess.Popen(
                    cmd, shell=True,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1, cwd=self._cwd,
                    encoding="utf-8", errors="replace",
                )
                self._process = proc
                for line in proc.stdout:
                    self._out_queue.put(("out", line))
                proc.wait()
                tag = "meta" if proc.returncode == 0 else "err"
                self._out_queue.put((tag, f"[exit {proc.returncode}]\n"))
            except Exception as ex:
                self._out_queue.put(("err", f"Errore: {ex}\n"))

        threading.Thread(target=run, daemon=True).start()

    def _hist_up(self, event=None):
        if not self._history:
            return
        self._hist_idx = min(self._hist_idx + 1, len(self._history) - 1)
        self._term_in.delete(0, "end")
        self._term_in.insert(0, self._history[-(self._hist_idx + 1)])
        return "break"

    def _hist_down(self, event=None):
        if self._hist_idx <= 0:
            self._hist_idx = -1
            self._term_in.delete(0, "end")
            return "break"
        self._hist_idx -= 1
        self._term_in.delete(0, "end")
        self._term_in.insert(0, self._history[-(self._hist_idx + 1)])
        return "break"

    def _tab_complete(self, event=None):
        """Basic file/dir completion."""
        partial = self._term_in.get()
        parts   = partial.rsplit(" ", 1)
        prefix  = parts[-1] if parts else ""
        base    = os.path.join(self._cwd, prefix)
        import glob as _glob
        matches = _glob.glob(base + "*")
        if len(matches) == 1:
            completed = matches[0].replace("\\", "/")
            if os.path.isdir(matches[0]):
                completed += "/"
            self._term_in.delete(0, "end")
            self._term_in.insert(0, (parts[0] + " " + completed).lstrip(" ") if len(parts) > 1 else completed)
        return "break"

    def _kill_process(self):
        if self._process and self._process.poll() is None:
            self._process.kill()
            self._term_print("[Processo terminato forzatamente]\n", "err")

    def _poll_output(self):
        try:
            while True:
                kind, text = self._out_queue.get_nowait()
                tag = None if kind == "out" else kind
                self._term_print(text, tag)
        except queue.Empty:
            pass
        if self._window and self._window.winfo_exists():
            self._window.after(80, self._poll_output)

    def _term_print(self, text: str, tag: str | None = None):
        if not self._window or not self._window.winfo_exists():
            return
        self._term_out.config(state="normal")
        if tag:
            self._term_out.insert("end", text, tag)
        else:
            self._term_out.insert("end", text)
        self._term_out.see("end")
        self._term_out.config(state="disabled")

    def _clear_term(self):
        self._term_out.config(state="normal")
        self._term_out.delete("1.0", "end")
        self._term_out.config(state="disabled")

    def _update_cwd_display(self):
        home = os.path.expanduser("~")
        display = self._cwd.replace(home, "~")
        self._cwd_lbl.config(text=display)

    def _on_close(self):
        self._kill_process()
        if self._window and self._window.winfo_exists():
            self._window.destroy()
        self._window = None
