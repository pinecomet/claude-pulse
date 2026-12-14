"""Claude Pulse - een kleine statusbalk voor Claude Code.

Bovenaan je scherm staat een pilletje met een bolletje per Claude Code-sessie:
  oranje (knippert)  = Claude is bezig
  geel               = Claude wacht op jou
  groen              = klaar
  rood               = gestopt met een fout
Muis erboven: een lijst met per sessie het project, wat Claude nu doet en hoe lang.
Slepen verplaatst de balk, rechtermuisknop geeft een menu.

De gegevens komen van pulse_hook.py (Claude Code-hooks) via 127.0.0.1:47998.
Alleen Windows; Python 3.8+ met tkinter.
"""
import ctypes
import json
import os
import queue
import re
import threading
import socket
import sys
import time
import tkinter as tk
from ctypes import wintypes

# pythonw heeft geen console: geef print-uitvoer een veilige plek
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = open(os.devnull, "w")

user32 = ctypes.windll.user32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

PORT = 47998
KEY = "#FF00FE"            # doorzichtig
BG = "#1E1F24"
EDGE = "#3A3B42"
TEXT = "#ECEAE4"
SUB = "#9A9893"
COLORS = {"working": "#D97757", "waiting": "#E8B44C", "done": "#6CC08B",
          "error": "#E05A4F", "idle": "#6B6B70"}
LABELS = {"working": "bezig", "waiting": "wacht op jou", "done": "klaar",
          "error": "fout", "idle": "stil"}
FONT = ("Segoe UI", 9)
BOLD = ("Segoe UI", 9, "bold")
PILL_H = 26
ROW_H = 46
PANEL_W = 380
DONE_KEEP = 30 * 60        # klaar-sessies na 30 min weghalen
IDLE_AFTER = 15 * 60       # 'bezig' zonder nieuws na 15 min = stil


CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
SIZES = [("Normaal", 1.0), ("Groot", 1.5), ("Extra groot", 1.9)]


def load_config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    try:
        data = load_config()
        data.update(cfg)
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass


def fmt_age(sec):
    sec = int(max(0, sec))
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m {sec % 60:02d}s" if sec < 600 else f"{sec // 60}m"
    return f"{sec // 3600}u {(sec % 3600) // 60}m"


def project_name(cwd, sid=""):
    if sid == "_chat":
        return "Chat"
    name = os.path.basename(str(cwd).rstrip("\\/")) or "Claude"
    if name.startswith("scratch-"):
        return "Sessie zonder map"
    return name


def primary_work_area():
    class RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                    ("r", ctypes.c_long), ("b", ctypes.c_long)]
    r = RECT()
    user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.l, r.t, r.r, r.b


def chat_watch_available():
    try:
        import uiautomation  # noqa: F401
        return True
    except Exception:
        return False


def chat_watcher(app):
    """Kijkt in het Claude-venster of een gewone chat aan het antwoorden is
    (knop 'Stop response') en leest de limiet (knop 'Usage: ...').
    Leest alleen namen van knoppen, nooit chattekst."""
    if not chat_watch_available():
        return
    import uiautomation as auto
    with auto.UIAutomationInitializerInThread():
        busy = False
        while True:
            if not app.cfg.get("chats", True) and not app.cfg.get("usage", True):
                time.sleep(2)
                continue
            try:
                w = auto.WindowControl(searchDepth=1, ClassName="Chrome_WidgetWin_1", Name="Claude")
                if not w.Exists(0, 0):
                    time.sleep(3)
                    continue
                names = set()
                for c, _ in auto.WalkControl(w, maxDepth=60):
                    if c.ControlTypeName == "ButtonControl" and c.Name:
                        names.add(c.Name)
                usage = next((n for n in names if n.startswith("Usage:")), None)
                if usage:
                    app.q.put({"event": "_usage", "text": usage})
                now_busy = "Stop response" in names
                composer = any(n.startswith("Model: ") for n in names)
                if app.cfg.get("chats", True):
                    if now_busy and not busy:
                        app.q.put({"event": "UserPromptSubmit", "session": "_chat", "cwd": "", "prompt": ""})
                        busy = True
                    elif busy and not now_busy and composer:
                        app.q.put({"event": "Stop", "session": "_chat", "cwd": ""})
                        busy = False
            except Exception:
                pass
            time.sleep(1.5)


class Session:
    def __init__(self, sid, cwd):
        self.sid = sid
        self.cwd = cwd
        self.state = "idle"
        self.since = time.time()       # sinds wanneer in deze toestand
        self.last = time.time()        # laatste event
        self.activity = ""
        self.prompt = ""
        self.order = time.time()


class Pulse:
    def __init__(self, server):
        self.server = server
        self.sessions = {}
        self.expanded = False
        self.pinned = False
        self.hovering = False
        self.leave_at = None
        self.flash_until = 0
        self.tick = 0
        self.usage = ""
        self.cfg = load_config()
        self.q = queue.Queue()
        threading.Thread(target=chat_watcher, args=(self,), daemon=True).start()

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.config(bg=KEY)
        self.root.attributes("-transparentcolor", KEY)
        self.c = tk.Canvas(self.root, bg=KEY, highlightthickness=0, bd=0)
        self.c.pack()
        self.set_size(float(load_config().get("size", 1.5)))
        self.root.update_idletasks()
        self.hwnd = user32.GetAncestor(self.root.winfo_id(), 2)

        l, t, r, b = primary_work_area()
        self.cx = (l + r) // 2          # midden van de pil
        self.top = t + 6
        self.press = None

        self.c.bind("<Enter>", self.on_enter)
        self.c.bind("<Leave>", self.on_leave)
        self.c.bind("<ButtonPress-1>", self.on_press)
        self.c.bind("<B1-Motion>", self.on_drag)
        self.c.bind("<ButtonRelease-1>", self.on_release)
        self.c.bind("<Button-3>", self.menu)

        self.loop()
        self.root.mainloop()

    # ---------- events van de hooks ----------
    def poll(self):
        while True:
            try:
                m = self.q.get_nowait()
            except queue.Empty:
                break
            if m.get("event") == "_usage":
                self.usage = m["text"]
            else:
                self.handle(m)
        while True:
            try:
                conn, _ = self.server.accept()
            except (BlockingIOError, OSError):
                return
            data = b""
            try:
                conn.setblocking(True)
                conn.settimeout(0.3)
                while len(data) < 16384:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
            except OSError:
                pass
            finally:
                conn.close()
            try:
                self.handle(json.loads(data.decode("utf-8", "replace")))
            except ValueError:
                pass

    def handle(self, m):
        sid = str(m.get("session", "?"))
        ev = m.get("event", "")
        if ev == "_pin":                    # voor scripts/tests: lijst open/dicht
            self.pinned = bool(m.get("on", True))
            return
        if ev == "SessionEnd":
            self.sessions.pop(sid, None)
            return
        s = self.sessions.get(sid)
        if s is None:
            s = self.sessions[sid] = Session(sid, m.get("cwd", ""))
        s.last = time.time()
        if m.get("cwd"):
            s.cwd = m["cwd"]

        def set_state(state):
            if s.state != state:
                s.state = state
                s.since = time.time()

        if ev == "UserPromptSubmit":
            s.prompt = m.get("prompt", "")
            s.activity = "Schrijft een antwoord" if sid == "_chat" else "Denkt na"
            s.state = "working"
            s.since = time.time()
        elif ev in ("PreToolUse", "PostToolUse"):
            if s.state != "working":
                set_state("working")
            if ev == "PreToolUse":
                s.activity = m.get("activity", "")
        elif ev in ("Notification", "PermissionRequest"):
            set_state("waiting")
            s.activity = m.get("message") or "Wacht op jou"
            self.flash_until = time.time() + 6
        elif ev == "Stop":
            set_state("done")
            s.activity = "Klaar"
        elif ev == "StopFailure":
            set_state("error")
            s.activity = "Gestopt met een fout"
        elif ev == "SessionStart":
            set_state("idle")
            s.activity = "Nieuwe sessie"

    def cleanup(self):
        now = time.time()
        for sid, s in list(self.sessions.items()):
            if s.state in ("done", "error", "idle") and now - s.last > DONE_KEEP:
                del self.sessions[sid]
            elif s.state == "working" and now - s.last > IDLE_AFTER:
                s.state, s.since, s.activity = "idle", now, "Geen nieuws meer"

    # ---------- muis ----------
    def on_enter(self, e):
        self.hovering = True
        self.leave_at = None

    def on_leave(self, e):
        self.leave_at = time.time() + 0.35

    def on_press(self, e):
        self.press = (e.x_root, e.y_root, self.cx, self.top, False)

    def on_drag(self, e):
        if not self.press:
            return
        x0, y0, cx0, top0, moved = self.press
        if not moved and abs(e.x_root - x0) + abs(e.y_root - y0) < 5:
            return
        self.press = (x0, y0, cx0, top0, True)
        self.cx = cx0 + (e.x_root - x0)
        self.top = top0 + (e.y_root - y0)

    def on_release(self, e):
        if self.press and not self.press[4]:
            self.pinned = not self.pinned        # klik: lijst vastzetten / loslaten
        self.press = None

    def menu(self, e):
        m = tk.Menu(self.root, tearoff=0, font=FONT)
        sm = tk.Menu(m, tearoff=0, font=FONT)
        self.v_size = tk.DoubleVar(value=self.z)
        for label, z in SIZES:
            sm.add_radiobutton(label=label, variable=self.v_size, value=z,
                               command=lambda zz=z: self.set_size(zz))
        m.add_cascade(label="Grootte", menu=sm)
        ok = chat_watch_available()
        self.v_chats = tk.BooleanVar(value=self.cfg.get("chats", True))
        m.add_checkbutton(label="Gewone chats ook tonen" + ("" if ok else "  - niet beschikbaar"),
                          variable=self.v_chats, state="normal" if ok else "disabled",
                          command=lambda: self.set_cfg(chats=self.v_chats.get()))
        self.v_usage = tk.BooleanVar(value=self.cfg.get("usage", True))
        m.add_checkbutton(label="Limiet tonen" + ("" if ok else "  - niet beschikbaar"),
                          variable=self.v_usage, state="normal" if ok else "disabled",
                          command=lambda: self.set_cfg(usage=self.v_usage.get()))
        m.add_checkbutton(label="Lijst altijd open", onvalue=True, offvalue=False,
                          variable=tk.BooleanVar(value=self.pinned),
                          command=lambda: setattr(self, "pinned", not self.pinned))
        m.add_command(label="Klaar-sessies wissen", command=self.clear_done)
        m.add_command(label="Alle sessies wissen", command=self.sessions.clear)
        m.add_command(label="Terug naar boven in het midden", command=self.recenter)
        m.add_separator()
        m.add_command(label="Sluiten", command=self.quit)
        m.tk_popup(e.x_root, e.y_root)

    def set_cfg(self, **kw):
        self.cfg.update(kw)
        save_config(kw)

    def clear_done(self):
        for sid, s in list(self.sessions.items()):
            if s.state in ("done", "error", "idle"):
                del self.sessions[sid]

    def recenter(self):
        l, t, r, b = primary_work_area()
        self.cx, self.top = (l + r) // 2, t + 6

    def quit(self):
        try:
            self.server.close()
        except OSError:
            pass
        self.root.destroy()

    # ---------- tekenen ----------
    def round_rect(self, x0, y0, x1, y1, r, **kw):
        c = self.c
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
               x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return c.create_polygon(pts, smooth=True, **kw)

    def fit(self, text, width):
        """Kort tekst af met ... zodat hij in 'width' pixels past."""
        if self._font.measure(text) <= width:
            return text
        while text and self._font.measure(text + "...") > width:
            text = text[:-1]
        return text.rstrip() + "..."

    def dot_color(self, s):
        col = COLORS[s.state]
        if s.state == "working" and (self.tick // 8) % 2:
            return "#A9573F"               # zachte puls
        return col

    def usage_short(self):
        if not self.usage or not self.cfg.get("usage", True):
            return ""
        mm = re.search(r"(\d+)%", self.usage)
        return f"{mm.group(1)}%" if mm else ""

    def summary(self, items):
        u = self.usage_short()
        base = self._summary(items)
        return f"{base}  ·  limiet {u}" if u else base

    def _summary(self, items):
        if not items:
            return "Claude Pulse"
        counts = {}
        for s in items:
            counts[s.state] = counts.get(s.state, 0) + 1
        parts = []
        for st in ("waiting", "working", "error", "done", "idle"):
            if st in counts:
                parts.append(f"{counts[st]} {LABELS[st]}")
        return "  ·  ".join(parts)

    def k(self, n):
        return int(round(n * self.z))

    def set_size(self, z):
        self.z = z
        # alleen de balk wordt groter; de tekst blijft altijd even groot
        self.font = ("Segoe UI", 9)
        self.bold = ("Segoe UI", 9, "bold")
        import tkinter.font as tkfont
        self._font = tkfont.Font(font=self.font)
        save_config({"size": z})

    def draw(self):
        c = self.c
        k = self.k
        c.delete("all")
        items = sorted(self.sessions.values(), key=lambda s: s.order)
        text = self.summary(items)
        pill_h = k(PILL_H)
        row_h = k(ROW_H)
        # pil
        probe = c.create_text(0, 0, text=text, font=self.bold, anchor="nw")
        tw = c.bbox(probe)[2]
        c.delete(probe)
        dots = min(len(items), 8)
        step = k(14)
        pill_w = step + dots * step + (k(6) if dots else 0) + tw + step
        expanded = (self.hovering or self.pinned) and bool(items)
        w = max(pill_w, k(PANEL_W) if expanded else 0) + 2
        foot = self.usage.replace("Usage: ", "Limiet: ") if (self.usage and self.cfg.get("usage", True)) else ""
        foot_h = k(26) if (expanded and foot) else 0
        h = pill_h + 2 + ((k(8) + len(items) * row_h + k(6) + foot_h) if expanded else 0)
        px = (w - pill_w) // 2
        flash = time.time() < self.flash_until and (self.tick // 6) % 2 == 0
        self.round_rect(px, 1, px + pill_w, pill_h, k(12), fill=BG,
                        outline=COLORS["waiting"] if flash else EDGE, width=2 if flash else 1)
        x = px + step
        r = k(4)
        for s in items[:dots]:
            col = self.dot_color(s)
            c.create_oval(x - r, pill_h // 2 - r + 1, x + r, pill_h // 2 + r + 1, fill=col, outline=col)
            x += step
        if dots:
            x += k(6)
        has_wait = any(s.state == "waiting" for s in items)
        c.create_text(x - k(7), pill_h // 2 + 1, text=text, anchor="w", font=self.bold,
                      fill=COLORS["waiting"] if has_wait else (TEXT if items else SUB))
        # lijst
        if expanded:
            y0 = pill_h + k(6)
            self.round_rect(1, y0, w - 1, h - 1, k(12), fill=BG, outline=EDGE)
            now = time.time()
            names = {}
            m = k(14)
            for i, s in enumerate(items):
                y = y0 + k(6) + i * row_h
                if i:
                    c.create_line(m, y, w - m, y, fill="#2B2C32")
                col = self.dot_color(s)
                c.create_oval(m, y + k(12), m + k(10), y + k(22), fill=col, outline=col)
                name = project_name(s.cwd, s.sid)
                names[name] = names.get(name, 0) + 1
                if names[name] > 1:
                    name += f" #{names[name]}"
                tx = k(32)
                c.create_text(tx, y + k(17), text=name, anchor="w", font=self.bold, fill=TEXT)
                right = f"{LABELS[s.state]} · {fmt_age(now - s.since)}"
                c.create_text(w - m, y + k(17), text=right, anchor="e", font=self.font, fill=COLORS[s.state])
                sub = s.activity
                if s.prompt and s.state != "waiting":
                    sub = f"{s.activity}  —  “{s.prompt}”" if s.activity else f"“{s.prompt}”"
                sub = self.fit(sub, w - tx - m)
                c.create_text(tx, y + k(34), text=sub, anchor="w", font=self.font, fill=SUB)
            if foot_h:
                fy = y0 + k(6) + len(items) * row_h
                c.create_line(k(14), fy, w - k(14), fy, fill="#2B2C32")
                c.create_text(w // 2, fy + foot_h // 2 + 1, text=self.fit(foot, w - k(28)),
                              anchor="center", font=self.font, fill=SUB)
        c.config(width=w, height=h)
        self.root.geometry(f"{w}x{h}+{int(self.cx - w / 2)}+{int(self.top)}")

    # ---------- hoofdlus ----------
    def loop(self):
        self.tick += 1
        self.poll()
        if self.tick % 20 == 0:
            self.cleanup()
        if self.leave_at and time.time() > self.leave_at:
            self.hovering = False
            self.leave_at = None
        self.draw()
        if self.tick % 20 == 0:
            user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        self.root.after(60, self.loop)


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.bind(("127.0.0.1", PORT))
    except OSError:
        sys.exit(0)                         # draait al
    srv.listen(16)
    srv.setblocking(False)
    Pulse(srv)


if __name__ == "__main__":
    main()
