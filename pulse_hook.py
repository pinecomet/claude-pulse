"""Claude Code hook for Claude Pulse.

Claude Code runs this script on every session event (prompt, tool,
notification, done, ...). It sends a short summary to the status bar on
127.0.0.1:47998. If the bar is not running, nothing happens.
"""
import json
import os
import socket
import sys

PORT = 47998


def short_path(p):
    return os.path.basename(str(p).rstrip("\\/")) if p else ""


def describe_tool(name, inp):
    """Turns a tool call into an activity: [text key, argument or None].
    Claude Pulse translates it into the chosen language."""
    inp = inp if isinstance(inp, dict) else {}
    f = short_path(inp.get("file_path") or inp.get("notebook_path") or inp.get("path"))
    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return ["Editing {0}", f] if f else ["Editing a file", None]
    if name == "Read":
        return ["Reading {0}", f] if f else ["Reading a file", None]
    if name in ("Bash", "PowerShell"):
        cmd = " ".join(str(inp.get("command", "")).split())
        return ["Running: {0}", cmd[:32] + "..." if len(cmd) > 35 else cmd]
    if name in ("Grep", "Glob"):
        return ["Searching files", None]
    if name in ("WebFetch", "WebSearch"):
        return ["Searching the web", None]
    if name in ("Agent", "Task", "Workflow"):
        return ["Helpers at work", None]
    if name.startswith("mcp__"):
        server = name.split("__")[1] if name.count("__") >= 2 else name
        server = server.replace("-", " ").replace("_", " ").strip()
        if len(server) > 20 or any(c.isdigit() for c in server[:8]):
            return ["Using {0}", "@a connector"]
        return ["Using {0}", server]
    return ["Using {0}", name]


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except ValueError:
        return
    event = data.get("hook_event_name") or (sys.argv[1] if len(sys.argv) > 1 else "")
    msg = {
        "event": event,
        "session": data.get("session_id", "?"),
        "cwd": data.get("cwd", ""),
    }
    if event == "UserPromptSubmit":
        msg["prompt"] = " ".join(str(data.get("prompt", "")).split())[:80]
    elif event in ("PreToolUse", "PostToolUse"):
        msg["act"] = describe_tool(str(data.get("tool_name", "")), data.get("tool_input"))
    elif event == "Notification":
        msg["message"] = " ".join(str(data.get("message", "")).split())[:80]
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.5) as s:
            s.sendall(json.dumps(msg).encode("utf-8"))
    except OSError:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
