# Claude Pulse

**A tiny always-on-top status bar for [Claude Code](https://claude.com/claude-code) on Windows.** See at a glance what each of your Claude Code sessions is doing: working, waiting for you, or done. No more switching windows to check.

![Claude Pulse status bar with three sessions](docs/pulse.png)

[English](#english) · [Nederlands](#nederlands)

> Unofficial fan project. Not made by or affiliated with Anthropic.

## English

**Install** (Windows + [Python 3.8+](https://www.python.org/downloads/)): download `claude-pulse.zip` from [Releases](../../releases), unzip it and double-click **`install.bat`**. Add `-Autostart` to start it with Windows. Remove it with `uninstall.bat`.

**How it works**
- A small pill at the top of your screen shows one dot per session: **orange** (pulsing) = working, **yellow** = waiting for you, **green** = done, **red** = stopped with an error
- Hover to see every session: project, what Claude is doing right now (*Editing app.py*, *Running: npm test*, ...), your last prompt and how long it has been in that state
- The border flashes yellow when a session needs you
- Click to keep the list open, drag to move it, right-click for a menu (size: normal, large, extra large)
- Multiple monitors: choose on which screens the bar appears, one or several at once
- Uses Claude Code hooks (`SessionStart`, `UserPromptSubmit`, `PreToolUse`, `Notification`, `Stop`, `StopFailure`, `SessionEnd`). They run **async**, so Claude never waits on them
- **Optional:** with the `uiautomation` package installed (`pip install uiautomation`) it also shows regular Claude **chats** (not only Code sessions) and your **usage limit**, by reading button names (*Stop response*, *Usage: …*) from the Claude desktop window. It never reads chat text. Toggle both in the right-click menu
- Everything stays on your computer (`127.0.0.1:47998`). Single Python file, standard library only

The installer adds the hooks to `~/.claude/settings.json`, keeps your existing settings and saves a backup first (`settings.json.pulse-backup`).

## Nederlands

Een klein balkje bovenaan je scherm dat toont wat elke Claude Code-sessie aan het doen is.

### Installeren

Je hebt **Windows** en **Python 3.8 of nieuwer** nodig ([python.org](https://www.python.org/downloads/), vink *Add python.exe to PATH* aan).

1. Download `claude-pulse.zip` bij [Releases](../../releases) en pak hem uit.
2. Dubbelklik op **`install.bat`**. Wil je dat hij meestart met Windows, gebruik dan `.\install.bat -Autostart`.

Claude Pulse komt in `%USERPROFILE%\ClaudePulse` te staan en verschijnt bovenaan in het midden van je scherm. Start daarna een nieuwe Claude Code-sessie. Verwijderen doe je met `uninstall.bat` in die map.

### Gebruik

| Kleur | Betekenis |
|---|---|
| 🟠 oranje (knippert) | Claude is bezig |
| 🟡 geel | Claude wacht op jou (toestemming of een vraag) |
| 🟢 groen | Klaar |
| 🔴 rood | Gestopt met een fout |

- **Muis erboven**: de lijst met al je sessies klapt open.
- **Klikken**: de lijst blijft open. Nog eens klikken klapt hem weer dicht.
- **Slepen**: de balk verplaatsen.
- **Rechtermuisknop**: grootte kiezen (normaal, groot, extra groot), **Schermen** (op welke schermen de balk staat, één of meerdere tegelijk), klaar-sessies wissen, terug naar het midden, sluiten.

**Gewone chats en je limiet** (optioneel): installeer eerst het pakket `uiautomation` met `pip install uiautomation`. Daarna toont de balk ook je gewone Claude-chats als regel *Chat*, en je limiet (bijvoorbeeld *limiet 27%*). Hij kijkt daarvoor alleen naar de namen van knoppen in het Claude-venster, zoals *Stop response* en *Usage: …*. Wat je typt of wat Claude antwoordt, leest hij nooit. Je zet beide aan of uit via de rechtermuisknop. Dit kan stukgaan als de Claude-app verandert.

Klaar-sessies verdwijnen vanzelf na 30 minuten. Een sessie die 15 minuten niets meer meldt, wordt grijs ("stil").

### Bestanden

| Bestand | Waarvoor |
|---|---|
| `pulse.pyw` | De statusbalk (Python + tkinter) |
| `pulse_hook.py` | Claude Code-hook die de status doorstuurt |
| `claude_hooks.py` | Zet de hooks in Claude Code of haalt ze weg |
| `install.bat` / `install.ps1` | Installeren |
| `uninstall.bat` / `uninstall.ps1` | Verwijderen |

### Licentie

MIT, zie [LICENSE](LICENSE).
