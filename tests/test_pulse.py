"""Tests for Claude Pulse, without a real Claude window.

Run: python tests/test_pulse.py  (Windows, Python 3.8+)"""
import importlib.util, json, math, os, queue, socket, subprocess, sys, threading, time, types
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PULSE = os.path.join(ROOT, "pulse.pyw")
sys.path.insert(0, ROOT)
results = []


def check(name, ok, info=""):
    results.append((name, bool(ok), info))


# ---------- fake uiautomation (Claude window) ----------
class FakeAuto(types.ModuleType):
    script = []           # lists of button names per scan

    def __init__(self):
        super().__init__("uiautomation")
        self.i = 0

    class UIAutomationInitializerInThread:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def WindowControl(self, **kw):
        class W:
            NativeWindowHandle = 0
            def Exists(s, *a): return True
        return W()

    def ControlFromHandle(self, h):
        return self.WindowControl()

    def WalkControl(self, w, maxDepth=0):
        names = FakeAuto.script[min(self.i, len(FakeAuto.script) - 1)]
        self.i += 1

        class C:
            def __init__(s, n): s.Name, s.ControlTypeName = n, "ButtonControl"
        for n in names:
            yield C(n), 1


fake = FakeAuto()
sys.modules["uiautomation"] = fake
USAGE = "Usage: 27% of 5-hour limit, Resets at 5:40 PM"
idle = ["Send", "Model: Opus 5.5 Max", USAGE]
busy = ["Stop response", "Model: Opus 5.5 Max", USAGE]
FakeAuto.script = [idle] * 3 + [busy] * 4 + [idle] * 50


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def server():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(8); s.setblocking(False)
    return s


def pump(app, secs, until=None):
    t0 = time.time()
    while time.time() - t0 < secs:
        app.root.update(); time.sleep(0.01)
        if until and until():
            return True
    return False


# make test windows (and speech bubbles) invisible
_top_init = tk.Toplevel.__init__
def _hidden_top(self, *a, **kw):
    _top_init(self, *a, **kw)
    self.attributes("-alpha", 0.0)
tk.Toplevel.__init__ = _hidden_top

# ================= PULSE =================
fake.i = 0
pm = load(PULSE, "pulse_t")
pm.load_config = lambda: {}
pm.claude_window = lambda: 1                   # pretend the Claude window is open
pm.save_config = lambda cfg: None
pm.save_stats = lambda st: None
pm.load_stats = lambda: {"day": time.strftime("%Y-%m-%d"), "done": 0, "busy": 0.0}
PAPP = []


def pulse_tests(self):
    app = PAPP[0]
    app.root.attributes("-alpha", 0.0)          # test window invisible
    H = app.handle
    H({"event": "UserPromptSubmit", "session": "a", "cwd": "C:/code/proj", "prompt": "do something"})
    check("Pulse: prompt -> working", app.sessions["a"].state == "working")
    H({"event": "PreToolUse", "session": "a", "cwd": "C:/code/proj", "activity": "Editing x.py"})
    check("Pulse: tool -> activity shown", app.sessions["a"].activity == "Editing x.py")
    H({"event": "Notification", "session": "a", "cwd": "C:/code/proj", "message": "permission"})
    check("Pulse: notification -> waiting for you", app.sessions["a"].state == "waiting")
    H({"event": "Stop", "session": "a", "cwd": "C:/code/proj"})
    check("Pulse: done -> green", app.sessions["a"].state == "done")
    H({"event": "SessionEnd", "session": "a"})
    check("Pulse: session end -> removed", "a" not in app.sessions)
    # hook script
    hook = load(os.path.join(os.path.dirname(PULSE), "pulse_hook.py"), "hook_t")
    cases = {("Edit", "C:/a/b/app.py"): ["Editing {0}", "app.py"],
             ("Bash", None): ["Running: {0}", "npm test"],
             ("mcp__blender-local__execute_blender_code", None): ["Using {0}", "blender local"]}
    for (tool, f), want in cases.items():
        got = hook.describe_tool(tool, {"file_path": f} if f else {"command": "npm test"})
        check(f"Hook describes {tool[:20]}", got == want, got)
    # chat watcher + usage limit
    ok = pump(app, 25, lambda: "_chat" in app.sessions and app.sessions["_chat"].state == "done")
    check("Pulse: chat appears and becomes 'done'", ok)
    check("Pulse: usage limit read (27%)", app.usage_short() == "27%", app.usage_short())
    check("Pulse: usage limit shown in the pill", "limit 27%" in app.summary(list(app.sessions.values())))
    # drawing at every size, with the list open
    for _, z in pm.SIZES:
        try:
            app.set_size(z); app.pinned = True; pump(app, 0.3)
            check(f"Pulse draws without errors at size {z}", True)
        except Exception as e:
            check(f"Pulse draws without errors at size {z}", False, repr(e))
    check("Pulse: text stays the same size", app.font == ("Segoe UI", 9))
    # no redraw when nothing changes
    bar0 = list(app.bars.values())[0]
    redraws = {"n": 0}
    orig_del = bar0.c.delete
    bar0.c.delete = lambda *a: (redraws.__setitem__("n", redraws["n"] + 1), orig_del(*a))
    app.pinned = False; app.sessions.clear(); pump(app, 0.5); redraws["n"] = 0
    pump(app, 2)
    check("Pulse does not redraw when nothing changes", redraws["n"] == 0, f"{redraws['n']} times")
    bar0.c.delete = orig_del

    # today's totals, sound, clicking
    pm_beeps = []
    pm.winsound.MessageBeep = lambda *a: pm_beeps.append(a)
    app.stats = {"day": time.strftime("%Y-%m-%d"), "done": 0, "busy": 0.0}
    app.cfg["sound"] = True
    H({"event": "UserPromptSubmit", "session": "t", "cwd": "C:/code/t", "prompt": "x"})
    app.sessions["t"].since -= 125
    H({"event": "Notification", "session": "t", "cwd": "C:/code/t", "message": "permission"})
    check("Sound when Claude needs you (on)", len(pm_beeps) == 1)
    H({"event": "UserPromptSubmit", "session": "t", "cwd": "C:/code/t", "prompt": "y"})
    app.sessions["t"].since -= 60
    H({"event": "Stop", "session": "t", "cwd": "C:/code/t"})
    check("Today: task counted", app.stats["done"] == 1, str(app.stats))
    check("Today: working time added (~3 min)", 170 <= app.stats["busy"] <= 200, str(round(app.stats["busy"])))
    check("Today text is correct", app.today_text() == "Today: 1 done · 3m working", app.today_text())
    app.cfg["sound"] = False
    H({"event": "Notification", "session": "t", "cwd": "C:/code/t", "message": "again"})
    check("No sound when that setting is off", len(pm_beeps) == 1)
    clicks = []
    pm.focus_claude = lambda: clicks.append(1) or True
    app.pinned = True; pump(app, 0.3)
    bar = list(app.bars.values())[0]
    class Ev:
        def __init__(s, y): s.y = y; s.x_root = 0; s.y_root = 0
    bar.press = (0, 0, bar.cx, bar.top, False)
    app.on_release(bar, Ev((app.rows_top + app.rows_bottom) // 2))
    check("Clicking a session opens Claude (and keeps the list open)", clicks == [1] and app.pinned)
    bar.press = (0, 0, bar.cx, bar.top, False)
    app.on_release(bar, Ev(5))
    check("Clicking the pill still pins/unpins the list", not app.pinned)
    app.pinned = True
    H({"event": "SessionEnd", "session": "t"})

    # languages
    import translations as tmod
    H({"event": "UserPromptSubmit", "session": "z", "cwd": "C:/code/x", "prompt": "p"})
    H({"event": "PreToolUse", "session": "z", "cwd": "C:/code/x", "act": ["Using {0}", "@a connector"]})
    for code, name in tmod.LANGUAGES:
        app.cfg["lang"] = code
        try:
            app.pinned = True; pump(app, 0.2)
            orig = tk.Menu.tk_popup; tk.Menu.tk_popup = lambda *a: None
            class E: x_root = 10; y_root = 10
            app.menu(E()); tk.Menu.tk_popup = orig
            check(f"Pulse draws and builds its menu in {name}", True)
        except Exception as e:
            check(f"Pulse draws and builds its menu in {name}", False, repr(e))
    app.cfg["lang"] = "nl"
    check("Pulse activity in Dutch", app.act_text(app.sessions["z"].activity) == "Gebruikt een koppeling",
          app.act_text(app.sessions["z"].activity))
    app.cfg["lang"] = "en"
    # screens on/off
    lst = pm.screens()
    check("Pulse: 1 bar by default (primary screen)", len(app.bars) == 1, f"{len(app.bars)} bars")
    for k, _, _ in lst:
        app.toggle_screen(k, True)
    pump(app, 0.5)
    check("Pulse: all screens on -> a bar on every screen", len(app.bars) == len(lst),
          f"{len(app.bars)} bars, {len(lst)} screens")
    ok_pos = all(b.area[0] <= b.cx <= b.area[2] for b in app.bars.values())
    check("Pulse: every bar is on its own screen", ok_pos)
    for k, _, _ in lst[1:]:
        app.toggle_screen(k, False)
    pump(app, 0.3)
    check("Pulse: turning screens off removes bars", len(app.bars) == 1)
    app.toggle_screen(lst[0][0], False)
    check("Pulse: the last screen cannot be turned off", len(app.bars) == 1)
    try:
        orig = tk.Menu.tk_popup; tk.Menu.tk_popup = lambda *a: None
        class E: x_root = 10; y_root = 10
        app.menu(E()); tk.Menu.tk_popup = orig
        check("Pulse: menu with Screens builds without errors", True)
    except Exception as e:
        check("Pulse: menu with Screens builds without errors", False, repr(e))
    app.root.destroy()


class TP(pm.Pulse):
    def __init__(self, srv):
        PAPP.append(self); super().__init__(srv)


tk.Tk.mainloop = lambda self: pulse_tests(self)
try:
    TP(server())
except tk.TclError:
    pass


ok = sum(1 for r in results if r[1])
for name, good, info in results:
    print(("OK   " if good else "FAIL ") + name + (f"  ({info})" if info else ""))
print(f"\n{ok}/{len(results)} passed")
sys.exit(0 if ok == len(results) else 1)
