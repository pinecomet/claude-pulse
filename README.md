# Claude Pulse

[![Tests](https://github.com/pinecomet/claude-pulse/actions/workflows/tests.yml/badge.svg)](https://github.com/pinecomet/claude-pulse/actions/workflows/tests.yml)

**A tiny always-on-top status bar for [Claude Code](https://claude.com/claude-code) on Windows.** See at a glance what each of your Claude Code sessions is doing: working, waiting for you, or done. No more switching windows to check.

![Claude Pulse status bar with three sessions](docs/pulse.png)

> Unofficial fan project. Not made by or affiliated with Anthropic.

## Install

You need **Windows** and **Python 3.8 or newer** ([python.org](https://www.python.org/downloads/), tick *Add python.exe to PATH*).

1. Download `claude-pulse.zip` from [Releases](../../releases) and unzip it.
2. Double-click **`install.bat`**. Use `.\install.bat -Autostart` to start it with Windows.

Claude Pulse is installed to `%USERPROFILE%\ClaudePulse` and appears at the top centre of your screen. Start a new Claude Code session to see it work. To remove it, run `uninstall.bat` in that folder.

## How it works

| Colour | Meaning |
|---|---|
| 🟠 orange (pulsing) | Claude is working |
| 🟡 yellow | Claude is waiting for you (permission or a question) |
| 🟢 green | Done |
| 🔴 red | Stopped with an error |

- **Hover**: the list of all your sessions opens, with the project, what Claude is doing right now (*Editing app.py*, *Running: npm test*, …), your last prompt and how long it has been in that state
- The border **flashes yellow** when a session needs you
- **Click the pill**: keeps the list open; click again to close it
- **Click a session**: brings the Claude window to the front
- **Today's totals** at the bottom of the list: how many tasks Claude finished today and how long it was working
- **Sound** (optional): a short Windows sound when a session needs you
- **Drag**: moves the bar
- **Right-click**: size (normal, large, extra large), **Screens** (show the bar on one or several monitors at once), **Language** (11 languages), sound, today's totals, clear finished sessions, back to top centre, quit

Finished sessions disappear after 30 minutes. A session that reports nothing for 15 minutes turns grey (*idle*).

**Regular chats and usage limit (optional):** install the `uiautomation` package (`pip install uiautomation`). The bar then also shows your regular Claude chats as a *Chat* row, and your usage limit (for example *limit 27%*). It only reads button names in the Claude desktop window, such as *Stop response* and *Usage: …*, never what you type or what Claude answers. Turn both on or off in the right-click menu. This may break when the Claude app changes.

## Claude Code integration

The installer adds hooks for `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `Notification`, `Stop`, `StopFailure` and `SessionEnd` to `~/.claude/settings.json`. Your existing settings are kept and a backup is saved first (`settings.json.pulse-backup`). The hooks run **async**, so Claude never waits for them. Everything stays on your computer (`127.0.0.1:47998`).

## Files

| File | Purpose |
|---|---|
| `pulse.pyw` | The status bar (Python + tkinter, standard library only) |
| `translations.py` | All texts in 11 languages |
| `pulse_hook.py` | Claude Code hook that sends the status to the bar |
| `claude_hooks.py` | Adds the hooks to Claude Code or removes them |
| `install.bat` / `install.ps1` | Install |
| `uninstall.bat` / `uninstall.ps1` | Uninstall |

## Language

Choose the language via right-click the bar → **Language**: English, 中文 (Mandarin Chinese), हिन्दी (Hindi), Español, Français, العربية (Arabic), বাংলা (Bengali), Português, Русский (Russian), اردو (Urdu) and Nederlands (Dutch). English is the default. The setting is remembered. Arabic and Urdu menus are fully right-to-left; inside the bar the order of numbers and English names in a sentence can look slightly off, because tkinter cannot lay out right-to-left text.

## Tests

Run `python tests/test_pulse.py` on Windows. The tests also run automatically on GitHub for every change.

## License

MIT, see [LICENSE](LICENSE).

Assisted by Claude (Anthropic).
