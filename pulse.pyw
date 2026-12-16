"""Claude Pulse - a tiny status bar for Claude Code.

A small pill at the top of your screen shows one dot per Claude Code session:
  orange (pulsing)  = Claude is working
  yellow            = Claude is waiting for you
  green             = done
  red               = stopped with an error
Hover over it: a list with each session's project, what Claude is doing now
and for how long. Drag to move the bar, right-click for a menu.

The data comes from pulse_hook.py (Claude Code hooks) via 127.0.0.1:47998.
Windows only; Python 3.8+ with tkinter.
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
import winsound

from translations import LANGUAGES, RTL, tr
from ctypes import wintypes

# pythonw has no console: give print output a safe place to go
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = open(os.devnull, "w")

user32 = ctypes.windll.user32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

PORT = 47998
KEY = "#FF00FE"            # transparent
BG = "#1E1F24"
EDGE = "#3A3B42"
TEXT = "#ECEAE4"
SUB = "#9A9893"
COLORS = {"working": "#D97757", "waiting": "#E8B44C", "done": "#6CC08B",
          "error": "#E05A4F", "idle": "#6B6B70"}
LABELS = {"working": "working", "waiting": "waiting for you", "done": "done",
          "error": "error", "idle": "idle"}
FONT = ("Segoe UI", 9)
BOLD = ("Segoe UI", 9, "bold")
PILL_H = 26
ROW_H = 46
PANEL_W = 380
DONE_KEEP = 30 * 60        # remove finished sessions after 30 min
IDLE_AFTER = 15 * 60       # 'working' with no news for 15 min = idle


CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
SIZES = [("Normal", 1.0), ("Large", 1.5), ("Extra large", 1.9)]


STATS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stats.json")


def load_stats():
    today = time.strftime("%Y-%m-%d")
    try:
        with open(STATS, encoding="utf-8") as f:
            st = json.load(f)
        if st.get("day") == today:
            return st
    except (OSError, ValueError):
        pass
    return {"day": today, "done": 0, "busy": 0.0}


def save_stats(st):
    try:
        with open(STATS, "w", encoding="utf-8") as f:
            json.dump(st, f)
    except OSError:
        pass


def fmt_busy(sec):
    sec = int(sec)
    if sec < 3600:
        return f"{sec // 60}m"
    return f"{sec // 3600}h {(sec % 3600) // 60}m"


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


def project_name(cwd, sid="", lang="en"):
    if sid == "_chat":
        return tr("Chat", lang)
    name = os.path.basename(str(cwd).rstrip("\\/")) or "Claude"
    if name.startswith("scratch-"):
        return tr("Session without a folder", lang)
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


def claude_button_names(auto, w):
    """Names of all buttons in the Claude window. Lets UI Automation search for
    the buttons itself (about 10x faster than walking every element)."""
    try:
        ui = auto.uiautomation._AutomationClient.instance().IUIAutomation
        found = w.Element.FindAll(4, ui.CreatePropertyCondition(30003, 50000))  # descendants, buttons
        return {n for n in (found.GetElement(i).CurrentName for i in range(found.Length)) if n}
    except Exception:
        return {c.Name for c, _ in auto.WalkControl(w, maxDepth=60)
                if c.ControlTypeName == "ButtonControl" and c.Name}


def chat_watcher(app):
    """Checks the Claude window to see whether a regular chat is answering
    (button 'Stop response') and reads the usage limit (button 'Usage: ...').
    Only reads button names, never chat text."""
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
                hwnd = claude_window()          # its title is '<chat> - Claude', so not a fixed name
                if not hwnd or user32.IsIconic(hwnd):
                    time.sleep(3)
                    continue
                w = auto.ControlFromHandle(hwnd)
                names = claude_button_names(auto, w)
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
            time.sleep(2.0)


def screens():
    """All monitors: (key, work area l, t, r, b), from left to right."""
    res = []

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                              ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(h, dc, rect, lp):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(h, ctypes.byref(mi)):
            m, w = mi.rcMonitor, mi.rcWork
            res.append((f"{m.left},{m.top}", (w.left, w.top, w.right, w.bottom),
                        bool(mi.dwFlags & 1)))
        return 1
    user32.EnumDisplayMonitors(None, None, proc(cb), 0)
    return sorted(res, key=lambda x: x[1][0])


def is_claude_title(title):
    """The Claude app's window is called 'Claude' or '<chat title> - Claude'."""
    t = (title or "").strip()
    return t == "Claude" or any(t.endswith(sep + "Claude") for sep in (" - ", " – ", " — "))


def _exe_name(pid):
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = wintypes.HANDLE
    h = k32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        n = wintypes.DWORD(520)
        ok = k32.QueryFullProcessImageNameW(wintypes.HANDLE(h), 0, buf, ctypes.byref(n))
        return os.path.basename(buf.value).lower() if ok else ""
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))


def claude_window():
    """The Claude desktop window, or 0. Its title follows the open chat ('<chat> - Claude'),
    so we look for a Chrome_WidgetWin_1 window with such a title owned by claude.exe."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if user32.IsWindowVisible(h):
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(h, cls, 64)
            if cls.value == "Chrome_WidgetWin_1":
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(h, title, 512)
                if is_claude_title(title.value):
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                    if _exe_name(pid.value) == "claude.exe":
                        found.append(h)
        return True
    user32.EnumWindows(cb, 0)
    return found[0] if found else 0


def focus_claude():
    """Brings the Claude desktop window to the front."""
    hwnd = claude_window()
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)              # SW_RESTORE
    user32.keybd_event(0x12, 0, 0, 0)           # tap Alt: Windows then allows the switch
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(0x12, 0, 2, 0)
    return True


class Recorder:
    """Collects canvas calls so the bar is only redrawn when something changed."""
    def __init__(self):
        self.ops = []

    def __getattr__(self, name):
        def call(*args, **kw):
            self.ops.append((name, args, tuple(sorted(kw.items()))))
        return call


class Bar:
    """A bar on one monitor."""
    def __init__(self, app, key, area):
        self.key, self.area = key, area
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.config(bg=KEY)
        self.win.attributes("-transparentcolor", KEY)
        self.c = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.c.pack()
        self.win.update_idletasks()
        self.hwnd = user32.GetAncestor(self.win.winfo_id(), 2)
        self.hovering = False
        self.leave_at = None
        self.press = None
        self.recenter()
        c = self.c
        c.bind("<Enter>", lambda e: app.on_enter(self))
        c.bind("<Leave>", lambda e: app.on_leave(self))
        c.bind("<ButtonPress-1>", lambda e: app.on_press(self, e))
        c.bind("<B1-Motion>", lambda e: app.on_drag(self, e))
        c.bind("<ButtonRelease-1>", lambda e: app.on_release(self, e))
        c.bind("<Button-3>", app.menu)

    def recenter(self):
        l, t, r, b = self.area
        self.cx, self.top = (l + r) // 2, t + 6


class Session:
    def __init__(self, sid, cwd):
        self.sid = sid
        self.cwd = cwd
        self.state = "idle"
        self.since = time.time()       # since when in this state
        self.last = time.time()        # last event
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
        self.stats = load_stats()
        self.q = queue.Queue()
        threading.Thread(target=chat_watcher, args=(self,), daemon=True).start()

        self.root = tk.Tk()
        self.root.withdraw()                # invisible; each bar is its own window
        self.set_size(float(self.cfg.get("size", 1.5)))
        self.bars = {}
        self.screen_list = []
        self.sync_bars()

        self.loop()
        self.root.mainloop()

    # ---------- events from the hooks ----------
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
        if ev == "_pin":                    # for scripts/tests: list open/closed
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
                self.leave_state(s)
                s.state = state
                s.since = time.time()

        if ev == "UserPromptSubmit":
            s.prompt = m.get("prompt", "")
            s.activity = ["Writing an answer"] if sid == "_chat" else ["Thinking"]
            self.leave_state(s)
            s.state = "working"
            s.since = time.time()
        elif ev in ("PreToolUse", "PostToolUse"):
            if s.state != "working":
                set_state("working")
            if ev == "PreToolUse":
                s.activity = m.get("act") or m.get("activity", "")
        elif ev in ("Notification", "PermissionRequest"):
            if s.state != "waiting" and self.cfg.get("sound", False):
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)   # does not block
            set_state("waiting")
            s.activity = m.get("message") or ["Waiting for you"]
            self.flash_until = time.time() + 6
        elif ev == "Stop":
            if s.state != "done":
                self.bump_stats(done=1)
            set_state("done")
            s.activity = ["Done"]
        elif ev == "StopFailure":
            set_state("error")
            s.activity = ["Stopped with an error"]
        elif ev == "SessionStart":
            set_state("idle")
            s.activity = ["New session"]

    def leave_state(self, s):
        """Adds the time a session spent working to today's total."""
        if s.state == "working":
            self.bump_stats(busy=time.time() - s.since)

    def bump_stats(self, done=0, busy=0.0):
        today = time.strftime("%Y-%m-%d")
        if self.stats.get("day") != today:
            self.stats = {"day": today, "done": 0, "busy": 0.0}
        self.stats["done"] += done
        self.stats["busy"] += max(0.0, min(busy, 4 * 3600))
        save_stats(self.stats)

    def today_text(self):
        busy = self.stats.get("busy", 0.0) + sum(
            time.time() - s.since for s in self.sessions.values() if s.state == "working")
        return self.T("Today: {0} done · {1} working", self.stats.get("done", 0), fmt_busy(busy))

    def cleanup(self):
        now = time.time()
        for sid, s in list(self.sessions.items()):
            if s.state in ("done", "error", "idle") and now - s.last > DONE_KEEP:
                del self.sessions[sid]
            elif s.state == "working" and now - s.last > IDLE_AFTER:
                s.state, s.since, s.activity = "idle", now, ["No news for a while"]

    # ---------- mouse ----------
    def on_enter(self, bar):
        bar.hovering = True
        bar.leave_at = None

    def on_leave(self, bar):
        bar.leave_at = time.time() + 0.35

    def on_press(self, bar, e):
        bar.press = (e.x_root, e.y_root, bar.cx, bar.top, False)

    def on_drag(self, bar, e):
        if not bar.press:
            return
        x0, y0, cx0, top0, moved = bar.press
        if not moved and abs(e.x_root - x0) + abs(e.y_root - y0) < 5:
            return
        bar.press = (x0, y0, cx0, top0, True)
        bar.cx = cx0 + (e.x_root - x0)
        bar.top = top0 + (e.y_root - y0)

    def on_release(self, bar, e):
        if bar.press and not bar.press[4]:
            if getattr(self, "rows_top", None) and self.rows_top <= e.y < self.rows_bottom:
                focus_claude()                   # click on a session: open Claude
            else:
                self.pinned = not self.pinned    # click on the pill: pin / unpin the list
        bar.press = None

    # ---------- monitors ----------
    def wanted_screens(self, lst):
        keys = [k for k, _, _ in lst]
        chosen = [k for k in self.cfg.get("screens", []) if k in keys]
        if not chosen:                       # default: the primary monitor
            chosen = [next((k for k, _, prim in lst if prim), keys[0])]
        return chosen

    def sync_bars(self):
        """Create/remove bars so they match the chosen monitors."""
        lst = screens()
        self.screen_list = lst
        areas = {k: a for k, a, _ in lst}
        want = self.wanted_screens(lst)
        for k in list(self.bars):
            if k not in want:
                self.bars.pop(k).win.destroy()
        for k in want:
            if k not in self.bars:
                self.bars[k] = Bar(self, k, areas[k])
            elif self.bars[k].area != areas[k]:
                self.bars[k].area = areas[k]
                self.bars[k].recenter()

    def toggle_screen(self, key, on):
        lst = self.screen_list
        cur = self.wanted_screens(lst)
        new = [k for k, _, _ in lst if (k in cur and k != key) or (k == key and on)]
        if not new:                          # at least one monitor must stay on
            new = cur
        self.set_cfg(screens=new)
        self.sync_bars()

    def menu(self, e):
        T = self.T
        m = tk.Menu(self.root, tearoff=0, font=FONT)
        sm = tk.Menu(m, tearoff=0, font=FONT)
        self.v_size = tk.DoubleVar(value=self.z)
        for label, z in SIZES:
            sm.add_radiobutton(label=T(label), variable=self.v_size, value=z,
                               command=lambda zz=z: self.set_size(zz))
        m.add_cascade(label=T("Size"), menu=sm)
        scm = tk.Menu(m, tearoff=0, font=FONT)
        lst = self.screen_list
        on = self.wanted_screens(lst)
        self.v_screens = []
        n = len(lst)
        for i, (key, area, prim) in enumerate(lst):
            where = T("left") if i == 0 else (T("right") if i == n - 1 else T("middle"))
            label = T("Screen {0}", i + 1) + (f" ({where})" if n > 1 else "") + (T(" - primary") if prim else "")
            v = tk.BooleanVar(value=key in on)
            self.v_screens.append(v)
            scm.add_checkbutton(label=label, variable=v,
                                command=lambda kk=key, vv=v: self.toggle_screen(kk, vv.get()))
        m.add_cascade(label=T("Screens"), menu=scm)
        ok = chat_watch_available()
        self.v_chats = tk.BooleanVar(value=self.cfg.get("chats", True))
        m.add_checkbutton(label=T("Show regular chats too") + ("" if ok else T("  - not available")),
                          variable=self.v_chats, state="normal" if ok else "disabled",
                          command=lambda: self.set_cfg(chats=self.v_chats.get()))
        self.v_usage = tk.BooleanVar(value=self.cfg.get("usage", True))
        m.add_checkbutton(label=T("Show usage limit") + ("" if ok else T("  - not available")),
                          variable=self.v_usage, state="normal" if ok else "disabled",
                          command=lambda: self.set_cfg(usage=self.v_usage.get()))
        self.v_sound = tk.BooleanVar(value=self.cfg.get("sound", False))
        m.add_checkbutton(label=T("Sound when Claude needs you"), variable=self.v_sound,
                          command=lambda: self.set_cfg(sound=self.v_sound.get()))
        self.v_today = tk.BooleanVar(value=self.cfg.get("today", True))
        m.add_checkbutton(label=T("Show today's totals"), variable=self.v_today,
                          command=lambda: self.set_cfg(today=self.v_today.get()))
        m.add_checkbutton(label=T("Keep list open"), onvalue=True, offvalue=False,
                          variable=tk.BooleanVar(value=self.pinned),
                          command=lambda: setattr(self, "pinned", not self.pinned))
        m.add_command(label=T("Clear finished sessions"), command=self.clear_done)
        m.add_command(label=T("Clear all sessions"), command=self.sessions.clear)
        m.add_command(label=T("Back to top centre"), command=self.recenter)
        lm = tk.Menu(m, tearoff=0, font=FONT)
        self.v_lang = tk.StringVar(value=self.cfg.get("lang", "en"))
        for code, name in LANGUAGES:
            lm.add_radiobutton(label=name, variable=self.v_lang, value=code,
                               command=lambda cc=code: self.set_cfg(lang=cc))
        lang_label = "Language" if self.cfg.get("lang", "en") == "en" else T("Language") + "  (Language)"
        m.add_cascade(label=lang_label, menu=lm)
        m.add_separator()
        m.add_command(label=T("Quit"), command=self.quit)
        m.tk_popup(e.x_root, e.y_root)

    def T(self, text, *args):
        return tr(text, self.cfg.get("lang", "en"), *args)

    def act_text(self, a):
        """Activity in the chosen language (a list [key, arg] or plain text)."""
        if isinstance(a, list) and a:
            args = [self.T(x[1:]) if isinstance(x, str) and x.startswith("@") else x
                    for x in a[1:] if x is not None]
            return self.T(a[0], *args)
        return a or ""

    def set_cfg(self, **kw):
        self.cfg.update(kw)
        save_config(kw)

    def clear_done(self):
        for sid, s in list(self.sessions.items()):
            if s.state in ("done", "error", "idle"):
                del self.sessions[sid]

    def recenter(self):
        for bar in self.bars.values():
            bar.recenter()

    def quit(self):
        try:
            self.server.close()
        except OSError:
            pass
        self.root.destroy()

    # ---------- drawing ----------
    def round_rect(self, x0, y0, x1, y1, r, **kw):
        c = self.cur.c
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
               x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return c.create_polygon(pts, smooth=True, **kw)

    def fit(self, text, width):
        """Shortens text with ... so it fits in 'width' pixels."""
        if self._font.measure(text) <= width:
            return text
        while text and self._font.measure(text + "...") > width:
            text = text[:-1]
        return text.rstrip() + "..."

    def dot_color(self, s):
        col = COLORS[s.state]
        if s.state == "working" and (self.tick // 8) % 2:
            return "#A9573F"               # soft pulse
        return col

    def usage_short(self):
        if not self.usage or not self.cfg.get("usage", True):
            return ""
        mm = re.search(r"(\d+)%", self.usage)
        return f"{mm.group(1)}%" if mm else ""

    def summary(self, items):
        u = self.usage_short()
        base = self._summary(items)
        if not u:
            return base
        if self.cfg.get("lang", "en") in RTL:     # right-to-left: most important part on the right
            return f"{self.T('limit {0}', u)}  ·  {base}"
        return f"{base}  ·  {self.T('limit {0}', u)}"

    def _summary(self, items):
        if not items:
            return "Claude Pulse"
        counts = {}
        for s in items:
            counts[s.state] = counts.get(s.state, 0) + 1
        parts = []
        for st in ("waiting", "working", "error", "done", "idle"):
            if st in counts:
                parts.append(f"{counts[st]} {self.T(LABELS[st])}")
        if self.cfg.get("lang", "en") in RTL:
            parts.reverse()
        return "  ·  ".join(parts)

    def k(self, n):
        return int(round(n * self.z))

    def set_size(self, z):
        self.z = z
        # only the bar gets bigger; the text always stays the same size
        self.font = ("Segoe UI", 9)
        self.bold = ("Segoe UI", 9, "bold")
        import tkinter.font as tkfont
        self._font = tkfont.Font(font=self.font)
        self._bold = tkfont.Font(font=self.bold)
        save_config({"size": z})

    def draw(self, bar):
        real = bar.c
        c = Recorder()
        self.cur = type("Cur", (), {"c": c})
        k = self.k
        items = sorted(self.sessions.values(), key=lambda s: s.order)
        text = self.summary(items)
        pill_h = k(PILL_H)
        row_h = k(ROW_H)
        # pill
        tw = self._bold.measure(text)
        dots = min(len(items), 8)
        step = k(14)
        pill_w = step + dots * step + (k(6) if dots else 0) + tw + step
        expanded = (bar.hovering or self.pinned) and bool(items)
        w = max(pill_w, k(PANEL_W) if expanded else 0) + 2
        feet = []
        if self.cfg.get("today", True):
            feet.append(self.today_text())
        if self.usage and self.cfg.get("usage", True):
            feet.append(self.usage.replace("Usage: ", self.T("Limit: ")))
        foot_h = k(22) * len(feet) + (k(6) if feet else 0) if expanded else 0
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
        # list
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
                name = project_name(s.cwd, s.sid, self.cfg.get("lang", "en"))
                names[name] = names.get(name, 0) + 1
                if names[name] > 1:
                    name += f" #{names[name]}"
                tx = k(32)
                c.create_text(tx, y + k(17), text=name, anchor="w", font=self.bold, fill=TEXT)
                right = f"{self.T(LABELS[s.state])} · {fmt_age(now - s.since)}"
                c.create_text(w - m, y + k(17), text=right, anchor="e", font=self.font, fill=COLORS[s.state])
                act = self.act_text(s.activity)
                sub = act
                if s.prompt and s.state != "waiting":
                    sub = f"{act}  —  “{s.prompt}”" if act else f"“{s.prompt}”"
                sub = self.fit(sub, w - tx - m)
                c.create_text(tx, y + k(34), text=sub, anchor="w", font=self.font, fill=SUB)
            if foot_h:
                fy = y0 + k(6) + len(items) * row_h
                c.create_line(k(14), fy, w - k(14), fy, fill="#2B2C32")
                for n, line in enumerate(feet):
                    c.create_text(w // 2, fy + k(14) + n * k(22), text=self.fit(line, w - k(28)),
                                  anchor="center", font=self.font, fill=SUB)
            self.rows_top = y0 + k(6)
            self.rows_bottom = y0 + k(6) + len(items) * row_h
        if c.ops != getattr(bar, "last_ops", None) or (w, h) != getattr(bar, "last_size", None):
            real.delete("all")
            for name, args, kw in c.ops:
                getattr(real, name)(*args, **dict(kw))
            real.config(width=w, height=h)
            bar.last_ops, bar.last_size = c.ops, (w, h)
        geo = f"{w}x{h}+{int(bar.cx - w / 2)}+{int(bar.top)}"
        if geo != getattr(bar, "last_geo", None):
            bar.win.geometry(geo)
            bar.last_geo = geo

    # ---------- main loop ----------
    def loop(self):
        self.tick += 1
        self.poll()
        if self.tick % 20 == 0:
            self.cleanup()
        if self.tick % 80 == 0:
            self.sync_bars()                # monitors connected or disconnected
        for bar in list(self.bars.values()):
            if bar.leave_at and time.time() > bar.leave_at:
                bar.hovering = False
                bar.leave_at = None
            self.draw(bar)
            if self.tick % 20 == 0:
                user32.SetWindowPos(bar.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        self.root.after(60, self.loop)


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        srv.bind(("127.0.0.1", PORT))
    except OSError:
        sys.exit(0)                         # already running
    srv.listen(16)
    srv.setblocking(False)
    Pulse(srv)


if __name__ == "__main__":
    main()
