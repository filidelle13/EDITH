import tkinter as tk
import math
import datetime
import random

# ── Palette ───────────────────────────────────────────────────────────────────
BG       = "#06080e"
BG2      = "#090e18"
BG3      = "#0d1524"
ACCENT   = "#00d4f0"
ACCENT2  = "#006880"
ACCENT_G = "#001322"
SUCCESS  = "#00e8a8"
WARN     = "#ff9f4a"
INFO     = "#f0c844"
DANGER   = "#ff3e5c"
TEXT     = "#88bcd4"
TEXT_DIM = "#1e3e50"
TEXT_MID = "#3a6878"
BORDER   = "#0c1c28"
WHITE    = "#cce8fa"
GRID_COL = "#0a1520"

FULL_WIN    = (1060, 680)
MINI_WIN    = (230, 250)
FULL_CANVAS = (320, 580)
MINI_CANVAS = (230, 220)

STATUS_COLORS = {
    "STANDBY": ACCENT2,
    "ASCOLTO": SUCCESS,
    "PENSO":   INFO,
    "PARLO":   WARN,
    "ERRORE":  DANGER,
}

HINTS = {
    "STANDBY": 'dì  "ehi EDITH"  per iniziare',
    "ASCOLTO": "sto ascoltando...",
    "PENSO":   "elaborazione in corso...",
    "PARLO":   "EDITH sta parlando...",
    "ERRORE":  "errore rilevato",
}


class HUDWindow:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("EDITH")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", False)

        self._drag_x = 0
        self._drag_y = 0
        self._angle     = 0.0
        self._angle2    = 0.0
        self._pulse     = 0.0
        self._pulse_dir = 1
        self._scan_y    = 0.0
        self._status    = "STANDBY"
        self._running   = True
        self._mic_level = 0.0
        self._mini      = False
        self._streams: list = []   # [angle, start_r, end_r]
        self._input_focused = False

        self._on_click_callback = None
        self._text_callback     = None

        ww, wh = FULL_WIN
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{ww}x{wh}+{(sw-ww)//2}+{(sh-wh)//2}")

        self._build()
        self._animate()

    # ── Build ─────────────────────────────────────────────────────────────────
    def _build(self):
        # Top accent stripe (2px)
        self._accent_stripe = tk.Frame(self.root, bg=ACCENT, height=2)
        self._accent_stripe.pack(fill="x")

        # Title bar
        self._title_bar = tk.Frame(self.root, bg=BG2, height=44)
        self._title_bar.pack(fill="x")
        self._title_bar.pack_propagate(False)
        for w in (self._title_bar,):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>",     self._drag_move)

        # Logo
        logo = tk.Frame(self._title_bar, bg=BG2)
        logo.pack(side="left", padx=(18, 0), pady=0)
        logo.bind("<ButtonPress-1>", self._drag_start)
        logo.bind("<B1-Motion>",     self._drag_move)

        tk.Label(logo, text="EDITH", bg=BG2, fg=WHITE,
                 font=("Bahnschrift", 15, "bold")).pack(side="left")

        self._title_sub = tk.Label(logo,
                                   text="   ·   SISTEMA OPERATIVO PERSONALE",
                                   bg=BG2, fg=TEXT_DIM,
                                   font=("Segoe UI", 8))
        self._title_sub.pack(side="left")

        # Window controls
        ctrl = tk.Frame(self._title_bar, bg=BG2)
        ctrl.pack(side="right", padx=14)

        self._mini_btn = self._icon_btn(ctrl, "⊡", self.toggle_mini, hover_col=ACCENT)
        self._mini_btn.pack(side="left", padx=(0, 8))

        self._icon_btn(ctrl, "✕", self.root.destroy, hover_col=DANGER).pack(side="left")

        # Feature buttons (populated by edith.py via register_buttons)
        self._feature_bar = tk.Frame(self._title_bar, bg=BG2)
        self._feature_bar.pack(side="left", padx=(20, 0))

        # Thin divider
        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x")

        # Body
        self._body = tk.Frame(self.root, bg=BG)
        self._body.pack(fill="both", expand=True)

        # LEFT: reactor canvas
        cw, ch = FULL_CANVAS
        self.canvas = tk.Canvas(self._body, width=cw, height=ch,
                                bg=BG, highlightthickness=0, cursor="hand2")
        self.canvas.pack(side="left")
        self.canvas.bind("<Button-1>", self._on_canvas_click)

        # Vertical separator
        self._divider = tk.Frame(self._body, bg=BORDER, width=1)
        self._divider.pack(side="left", fill="y")

        # RIGHT: chat panel
        self._right_panel = tk.Frame(self._body, bg=BG2)
        self._right_panel.pack(side="left", fill="both", expand=True)

        # Chat header
        hdr = tk.Frame(self._right_panel, bg=BG2, height=42)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text="C O N V E R S A Z I O N E", bg=BG2, fg=TEXT_DIM,
                 font=("Segoe UI", 7, "bold")).pack(side="left", padx=18, pady=14)
        tk.Frame(self._right_panel, bg=BORDER, height=1).pack(fill="x")

        # Message log
        self.log = tk.Text(
            self._right_panel,
            bg=BG2, fg=TEXT,
            insertbackground=ACCENT,
            font=("Segoe UI", 11),
            relief="flat", bd=0,
            wrap="word",
            state="disabled",
            selectbackground=ACCENT_G,
            selectforeground=WHITE,
            padx=6, pady=4,
        )
        self.log.pack(fill="both", expand=True)
        self.log.tag_config("edith_hd", foreground=ACCENT,
                            font=("Segoe UI", 8, "bold"),
                            spacing1=14, spacing3=3)
        self.log.tag_config("edith_bd", foreground=TEXT,
                            font=("Segoe UI", 11),
                            lmargin1=14, lmargin2=14, spacing3=6)
        self.log.tag_config("user_hd",  foreground=SUCCESS,
                            font=("Segoe UI", 8, "bold"),
                            spacing1=14, spacing3=3)
        self.log.tag_config("user_bd",  foreground=WHITE,
                            font=("Segoe UI", 11),
                            lmargin1=14, lmargin2=14, spacing3=6)
        self.log.tag_config("ts", foreground=TEXT_DIM,
                             font=("Segoe UI", 7))

        tk.Frame(self._right_panel, bg=BORDER, height=1).pack(fill="x")

        # Rounded input area
        self._input_outer = tk.Frame(self._right_panel, bg=BG2, height=64)
        self._input_outer.pack(fill="x")
        self._input_outer.pack_propagate(False)

        self._input_canvas = tk.Canvas(self._input_outer, bg=BG2,
                                       highlightthickness=0)
        self._input_canvas.pack(fill="both", expand=True, padx=14, pady=10)

        self._text_input = tk.Entry(
            self._input_canvas, bg=BG3, fg=TEXT,
            insertbackground=ACCENT,
            font=("Segoe UI", 11),
            relief="flat", bd=0,
        )
        self._entry_id = self._input_canvas.create_window(
            0, 0, anchor="nw", window=self._text_input)

        self._send_id = self._input_canvas.create_text(
            0, 0, text="↵", fill=ACCENT2,
            font=("Segoe UI", 18), anchor="e", tags="send")
        self._input_canvas.tag_bind("send", "<Button-1>", self._on_text_submit)
        self._input_canvas.tag_bind("send", "<Enter>",
            lambda e: self._input_canvas.itemconfig("send", fill=ACCENT))
        self._input_canvas.tag_bind("send", "<Leave>",
            lambda e: self._input_canvas.itemconfig("send", fill=ACCENT2))

        self._input_canvas.bind("<Configure>", self._on_input_resize)
        self._text_input.bind("<Return>",   self._on_text_submit)
        self._text_input.bind("<KP_Enter>", self._on_text_submit)
        self._text_input.bind("<FocusIn>",
            lambda e: self._set_input_focus(True))
        self._text_input.bind("<FocusOut>",
            lambda e: self._set_input_focus(False))

        # Status bar
        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x")
        self._status_bar = tk.Frame(self.root, bg=BG2, height=30)
        self._status_bar.pack(fill="x")
        self._status_bar.pack_propagate(False)

        sl = tk.Frame(self._status_bar, bg=BG2)
        sl.pack(side="left", padx=16, pady=0)
        self._dot_lbl = tk.Label(sl, text="●", bg=BG2, fg=ACCENT2,
                                 font=("Segoe UI", 8))
        self._dot_lbl.pack(side="left")
        self._status_lbl = tk.Label(sl, text="  STANDBY  ·  In attesa",
                                    bg=BG2, fg=TEXT_DIM,
                                    font=("Segoe UI", 8))
        self._status_lbl.pack(side="left")
        tk.Label(self._status_bar, text="EDITH v2  ·  Filippo",
                 bg=BG2, fg=TEXT_DIM,
                 font=("Segoe UI", 8)).pack(side="right", padx=16)

    # ── Helper: icon button ────────────────────────────────────────────────────
    def _icon_btn(self, parent, text, command, hover_col=ACCENT):
        lbl = tk.Label(parent, text=text, bg=BG2, fg=TEXT_MID,
                       font=("Segoe UI", 13), cursor="hand2")
        lbl.bind("<Button-1>", lambda e: command())
        lbl.bind("<Enter>",    lambda e: lbl.config(fg=hover_col))
        lbl.bind("<Leave>",    lambda e: lbl.config(fg=TEXT_MID))
        return lbl

    # ── Input resize / redraw ─────────────────────────────────────────────────
    def _on_input_resize(self, event=None):
        c = self._input_canvas
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 20 or h < 10:
            return
        c.delete("input_bg")
        r = 10
        col = ACCENT2 if self._input_focused else BORDER
        pts = [r,1, w-r,1, w-1,r, w-1,h-r, w-r,h-1, r,h-1, 1,h-r, 1,r]
        c.create_polygon(pts, smooth=True, fill=BG3, outline=col,
                         width=1, tags="input_bg")
        entry_h = self._text_input.winfo_reqheight()
        ey = max(0, (h - entry_h) // 2)
        c.coords(self._entry_id, 14, ey)
        c.itemconfig(self._entry_id, width=max(10, w - 52))
        c.coords(self._send_id, w - 12, h // 2)
        c.lift("send")

    def _set_input_focus(self, focused: bool):
        self._input_focused = focused
        self._on_input_resize()

    # ── Animation ─────────────────────────────────────────────────────────────
    def _animate(self):
        if not self._running:
            return
        self._angle  = (self._angle  + 1.4) % 360
        self._angle2 = (self._angle2 - 0.85) % 360
        self._pulse += 0.032 * self._pulse_dir
        if   self._pulse >= 1.0: self._pulse_dir = -1
        elif self._pulse <= 0.0: self._pulse_dir =  1

        H = int(self.canvas.cget("height"))
        self._scan_y = (self._scan_y + 1.6) % H

        # Data streams
        if random.random() < 0.07:
            self._streams.append([random.uniform(0, 360), 0.0, 22.0])
        self._streams = [
            [a, sr + 3.0, er + 3.0]
            for a, sr, er in self._streams if sr < 200
        ]

        self._draw_reactor()
        self.root.after(26, self._animate)

    # ── Reactor ───────────────────────────────────────────────────────────────
    def _draw_reactor(self):
        c = self.canvas
        c.delete("all")
        W = int(c.cget("width"))
        H = int(c.cget("height"))
        cx = W / 2
        cy = H * 0.46
        R  = min(W, H) * 0.32
        col = STATUS_COLORS.get(self._status, ACCENT2)

        # ── 1. Hex grid background
        self._draw_hex_grid(c, W, H)

        # ── 2. Scan line
        sy = self._scan_y
        c.create_line(0, sy, W, sy, fill=self._mix(col, BG, 0.91), width=1)
        if sy > 3:
            c.create_line(0, sy-2, W, sy-2, fill=self._mix(col, BG, 0.97), width=1)

        # ── 3. Data streams (radial lines from center outward)
        for angle, sr, er in self._streams:
            a  = math.radians(angle)
            x1 = cx + sr * math.cos(a)
            y1 = cy + sr * math.sin(a)
            x2 = cx + min(er, R * 1.55) * math.cos(a)
            y2 = cy + min(er, R * 1.55) * math.sin(a)
            c.create_line(x1, y1, x2, y2,
                          fill=self._mix(col, BG, 0.76), width=1)

        # ── 4. Outer status ring (large, pulsing)
        or_ = R * 1.38 + self._pulse * 5
        c.create_oval(cx-or_, cy-or_, cx+or_, cy+or_,
                      outline=self._mix(col, BG, 0.87), width=1, fill="")

        # ── 5. Glow halo (6 concentric layers)
        for extra, width, t in [
            (26, 12, 0.03),
            (18,  8, 0.06),
            (12,  5, 0.11),
            ( 7,  3, 0.20),
            ( 3,  2, 0.32),
            ( 1,  1, 0.55),
        ]:
            gr = R + extra
            gc = self._mix(col, BG, 1.0 - t)
            c.create_oval(cx-gr, cy-gr, cx+gr, cy+gr,
                          outline=gc, width=width, fill="")

        # ── 6. Outer dashed ring (rotating)
        self._arc(c, cx, cy, R, self._angle, col, dash=(7, 5), width=1)

        # ── 7. Orbit arcs ring 1 (counter-rotating, 4 arcs)
        for i in range(4):
            start = self._angle2 + i * 90 + 12
            self._arc_span(c, cx, cy, R * 0.76, start, 58, col, width=2)

        # ── 8. Orbit arcs ring 2 (co-rotating, 6 arcs, dimmer)
        for i in range(6):
            start = self._angle * 0.45 + i * 60 + 5
            self._arc_span(c, cx, cy, R * 0.56, start, 36, ACCENT2, width=1)

        # ── 9. Inner rotating hexagon
        hex_r = R * 0.43
        hex_pts = []
        for i in range(6):
            a = math.radians(self._angle * 0.12 + i * 60)
            hex_pts += [cx + hex_r * math.cos(a), cy + hex_r * math.sin(a)]
        c.create_polygon(hex_pts, outline=self._mix(col, BG, 0.62),
                         fill="", width=1)

        # ── 10. Particle dots (two rings: outer 8 + inner 6)
        for ring_r, n_pts, speed, dr_big, dr_sml in [
            (R,        8,  1.25, 3, 2),
            (R * 0.60, 6, -0.80, 2, 1),
        ]:
            for i in range(n_pts):
                a  = math.radians(self._angle * speed + i * (360 / n_pts))
                dx = cx + ring_r * math.cos(a)
                dy = cy + ring_r * math.sin(a)
                bright = (i % 2 == 0)
                dr = dr_big if bright else dr_sml
                dc = col   if bright else self._mix(col, BG, 0.52)
                c.create_oval(dx-dr, dy-dr, dx+dr, dy+dr,
                              fill=dc, outline="")

        # ── 11. Pulsing inner glow ring
        ir = R * 0.29 + self._pulse * 9
        c.create_oval(cx-ir, cy-ir, cx+ir, cy+ir,
                      outline=self._mix(col, BG, 0.40), width=2, fill="")
        ir2 = ir - 2
        fill_col = self._mix(col, BG, 0.92)
        c.create_oval(cx-ir2, cy-ir2, cx+ir2, cy+ir2,
                      outline="", fill=fill_col)

        # ── 12. Core circle
        cr = R * 0.17
        c.create_oval(cx-cr, cy-cr, cx+cr, cy+cr,
                      outline=col, width=1,
                      fill=self._mix(col, BG, 0.78))

        # ── 13. Status text in center
        c.create_text(cx, cy, text=self._status,
                      fill=col, font=("Consolas", 9, "bold"))

        # ── 14. Corner brackets with tick accent
        s = 14
        for bx, by, dx, dy in [
            (8, 8, 1, 1), (W-8, 8, -1, 1),
            (8, H-8, 1, -1), (W-8, H-8, -1, -1),
        ]:
            c.create_line(bx, by, bx+dx*s, by, fill=TEXT_DIM, width=1)
            c.create_line(bx, by, bx, by+dy*s, fill=TEXT_DIM, width=1)
            c.create_line(bx+dx*5, by, bx+dx*5, by+dy*5,
                          fill=self._mix(col, BG, 0.65), width=1)

        # ── 15. Hint text
        c.create_text(cx, H - 42, text=HINTS.get(self._status, ""),
                      fill=TEXT_DIM, font=("Segoe UI", 8))

        # ── 16. Mic level bar (ASCOLTO only)
        if self._status == "ASCOLTO":
            bar_w = min(W - 44, 180)
            bar_h = 3
            bx = cx - bar_w / 2
            by = H - 22
            c.create_rectangle(bx, by, bx+bar_w, by+bar_h,
                                outline=TEXT_DIM, fill=BG3, width=1)
            filled = bar_w * self._mic_level
            if filled > 1:
                bc = SUCCESS if self._mic_level < 0.7 else WARN
                c.create_rectangle(bx+1, by+1, bx+filled, by+bar_h-1,
                                   outline="", fill=bc)

    def _draw_hex_grid(self, c, W, H):
        size = 26
        dx = size * math.sqrt(3)
        dy = size * 1.5
        col = GRID_COL
        cols = int(W / dx) + 3
        rows = int(H / dy) + 3
        for row in range(rows):
            for col_ in range(cols):
                x = col_ * dx + (row % 2) * dx * 0.5 - dx
                y = row * dy - size
                pts = []
                for i in range(6):
                    a = math.radians(30 + i * 60)
                    pts += [x + size * math.cos(a), y + size * math.sin(a)]
                c.create_polygon(pts, outline=col, fill="", width=1)

    # ── Drawing helpers ───────────────────────────────────────────────────────
    def _arc(self, c, cx, cy, r, start_deg, color, dash=(), width=1):
        pts = []
        for i in range(361):
            a = math.radians(start_deg + i)
            pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
        c.create_line(*pts, fill=color, width=width,
                      dash=dash if dash else ())

    def _arc_span(self, c, cx, cy, r, start_deg, span_deg, color, width=1):
        pts = []
        for i in range(int(span_deg) + 1):
            a = math.radians(start_deg + i)
            pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
        if len(pts) >= 4:
            c.create_line(*pts, fill=color, width=width)

    @staticmethod
    def _mix(hex1: str, hex2: str, t: float) -> str:
        r1,g1,b1 = int(hex1[1:3],16), int(hex1[3:5],16), int(hex1[5:7],16)
        r2,g2,b2 = int(hex2[1:3],16), int(hex2[3:5],16), int(hex2[5:7],16)
        r = int(r1*(1-t) + r2*t)
        g = int(g1*(1-t) + g2*t)
        b = int(b1*(1-t) + b2*t)
        return f"#{r:02x}{g:02x}{b:02x}"

    # ── Mini mode ─────────────────────────────────────────────────────────────
    def toggle_mini(self):
        self._mini = not self._mini
        self.root.after(0, self._apply_mini)

    def _apply_mini(self):
        if self._mini:
            cw, ch = MINI_CANVAS
            ww, wh = MINI_WIN
            self._right_panel.pack_forget()
            self._divider.pack_forget()
            self._title_sub.pack_forget()
            self._status_bar.pack_forget()
            self._mini_btn.config(text="⊞")
            self.root.overrideredirect(False)
        else:
            cw, ch = FULL_CANVAS
            ww, wh = FULL_WIN
            self._divider.pack(side="left", fill="y", after=self.canvas)
            self._right_panel.pack(side="left", fill="both", expand=True,
                                   after=self._divider)
            self._title_sub.pack(side="left")
            self._status_bar.pack(fill="x")
            self._mini_btn.config(text="⊡")
            self.root.overrideredirect(True)

        self.canvas.config(width=cw, height=ch)
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{ww}x{wh}+{(sw-ww)//2}+{(sh-wh)//2}")

    # ── Public API (thread-safe) ───────────────────────────────────────────────
    def set_status(self, status: str):
        self._status = status.upper()
        col = STATUS_COLORS.get(self._status, ACCENT2)
        labels = {
            "STANDBY": "In attesa di comando",
            "ASCOLTO": "Ascolto in corso...",
            "PENSO":   "Elaborazione in corso...",
            "PARLO":   "EDITH sta parlando...",
            "ERRORE":  "Errore rilevato.",
        }
        txt = f"  {self._status}  ·  {labels.get(self._status, '')}"
        self.root.after(0, lambda: (
            self._dot_lbl.config(fg=col),
            self._status_lbl.config(text=txt, fg=self._mix(col, TEXT_DIM, 0.35)),
            self._accent_stripe.config(bg=col),
        ))

    def add_message(self, role: str, text: str):
        def _do():
            self.log.config(state="normal")
            ts = datetime.datetime.now().strftime("%H:%M")
            if role == "EDITH":
                self.log.insert("end", f" EDITH  ", "edith_hd")
                self.log.insert("end", ts + "\n", "ts")
                self.log.insert("end", f" {text}\n\n", "edith_bd")
            else:
                self.log.insert("end", f" TU  ", "user_hd")
                self.log.insert("end", ts + "\n", "ts")
                self.log.insert("end", f" {text}\n\n", "user_bd")
            self.log.see("end")
            self.log.config(state="disabled")
        self.root.after(0, _do)

    def add_feature_button(self, label: str, command, tooltip: str = ""):
        """Add a small labeled button to the title bar feature strip."""
        btn = tk.Label(
            self._feature_bar, text=label,
            bg=BG2, fg=TEXT_MID,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2", padx=10, pady=2,
        )
        btn.pack(side="left")
        btn.bind("<Button-1>", lambda e: command())
        btn.bind("<Enter>", lambda e: btn.config(fg=ACCENT, bg="#0d1a26"))
        btn.bind("<Leave>", lambda e: btn.config(fg=TEXT_MID, bg=BG2))
        return btn

    def set_click_callback(self, fn):
        self._on_click_callback = fn

    def set_text_callback(self, fn):
        self._text_callback = fn

    def _on_text_submit(self, event=None):
        text = self._text_input.get().strip()
        if not text:
            return
        self._text_input.delete(0, "end")
        if self._text_callback:
            self._text_callback(text)

    def set_mic_level(self, level: float):
        self._mic_level = max(0.0, min(1.0, level))

    def _on_canvas_click(self, event):
        if self._on_click_callback:
            self._on_click_callback()

    # ── Drag ──────────────────────────────────────────────────────────────────
    def _drag_start(self, e):
        self._drag_x = e.x
        self._drag_y = e.y

    def _drag_move(self, e):
        x = self.root.winfo_x() + e.x - self._drag_x
        y = self.root.winfo_y() + e.y - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    # ── Run ───────────────────────────────────────────────────────────────────
    def run(self):
        self.root.mainloop()
        self._running = False
