"""Claude Code-hook voor Claude Pulse.

Claude Code roept dit script aan bij elk sessie-event (prompt, tool, melding,
klaar, ...). Het stuurt een korte samenvatting naar de statusbalk op
127.0.0.1:47998. Draait de balk niet, dan gebeurt er niets.
"""
import json
import os
import socket
import sys

PORT = 47998


def short_path(p):
    return os.path.basename(str(p).rstrip("\\/")) if p else ""


def describe_tool(name, inp):
    """Zet een tool-aanroep om in een korte, leesbare activiteit."""
    inp = inp if isinstance(inp, dict) else {}
    f = short_path(inp.get("file_path") or inp.get("notebook_path") or inp.get("path"))
    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return f"Bewerkt {f}" if f else "Bewerkt een bestand"
    if name == "Read":
        return f"Leest {f}" if f else "Leest een bestand"
    if name in ("Bash", "PowerShell"):
        cmd = " ".join(str(inp.get("command", "")).split())
        return "Voert uit: " + (cmd[:32] + "..." if len(cmd) > 35 else cmd)
    if name in ("Grep", "Glob"):
        return "Zoekt in bestanden"
    if name in ("WebFetch", "WebSearch"):
        return "Zoekt op het web"
    if name in ("Agent", "Task", "Workflow"):
        return "Helpers aan het werk"
    if name.startswith("mcp__"):
        server = name.split("__")[1] if name.count("__") >= 2 else name
        server = server.replace("-", " ").replace("_", " ").strip()
        if len(server) > 20 or any(c.isdigit() for c in server[:8]):
            server = "een koppeling"
        return f"Gebruikt {server}"
    return f"Gebruikt {name}"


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
        msg["activity"] = describe_tool(str(data.get("tool_name", "")), data.get("tool_input"))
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
