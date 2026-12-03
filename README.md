# twomins

A small desktop app for the two-minute start: pick the task you're avoiding, shrink it to the
smallest physical action, run two minutes, and stop guilt-free, or keep going into flow.
Based on the video transcript in `docs/two-minute-start-transcript.txt`.

It is a starting tool, not a to-do list. It counts starts, not completions.

## Words

- **Task**: the whole blurry pile ("Send ebay item"). It stays until it's done or you let it go.
- **Start**: one go at a task, from Enter to stopping. A task can have many starts; the weekly
  numbers count starts. (In the code and database: a *session*.)
- **Actions**: the one to three small physical things you type for a start ("find box", then
  "print label"). (In the code: *steps*.)
- **Flow**: time after the beep when you chose to keep going.

## How a start goes

1. **Super+T.** "What are you avoiding?" Type it messy, or pick one from the list (the few
   tasks you've touched in the last two weeks; type to find older ones). Top right: your
   starts, flows, tasks done and time for the last 7 days. With nothing waiting, it says so.
   - **At work** (switch, Alt+W, or the tray menu): shows only work tasks; unticked you
     see only personal ones. It starts unticked every time the app starts, and unticks itself
     after the laptop has slept for 4+ hours. **See all** (Alt+A) shows both, just this once.
2. **The actions screen.** The task name is at the top (click it to rename), with a
   Personal/Work chip next to it (click or Alt+W to move the task to the other side). Type the smallest
   next physical action. If it feels too small to count, you got it right.
   - Under two minutes? Line up one or two more in the dashed boxes.
   - ↓↑ or click to reuse an earlier action. F2 renames it (typos), ⇧Del hides it from
     the list; right-click for both. Hidden or renamed, its time still counts.
   - Quiet hints: "Make it physical" for vague steps, "Split it" (Alt+S) for two actions in
     one. Alt+H if the step feels too big: it asks for half of it.
3. **Enter starts the timer.** "Started ✓" straight away: that's the win. The small window
   sits in the corner, always on top. N opens a notepad to offload things.
4. **The beep.** The clock keeps counting while you choose (or ignore it):
   - **Keep going**: the window turns purple and counts up silently. That's flow, and it's
     counted as its own reward.
   - **+2 min** (+): another round with a beep.
   - **Stop for now** (Esc): always a win. The task stays in your list for next time.
   - **Whole task done** (⇧D, any time): five seconds to undo with U.

Tasks leave the list when they're done, when they fade (untouched for two weeks), or when you
let them go (⇧Del in the list). History is kept either way.

## History
**History** next to the ⚙ in the picker, Ctrl+H, or **History…** in the tray menu. Every task
you've started, newest first (open, done or let go), with a search box at the top that matches
task names, actions and notes. Choose one to see each start: when, how long, flow, done, the
actions and any notes. It's for looking back, not managing: nothing in it edits anything.

## Keys

| Key | Means, on every screen |
|---|---|
| Enter | the main thing: choose · start · save · keep going |
| Esc | one step back or cancel: close · back · cancel a rename · **stop the timer** (shown on the Stop button) · undo "done" |
| ↓↑ | move through a list (picker tasks, earlier actions) |
| F2 | rename the highlighted thing (task, or earlier action) |
| ⇧Del | hide the highlighted thing: "let go" a task, hide an earlier action. Nothing is deleted. Like Shift+Del removing a browser suggestion; only while an action is unedited |
| Alt+H / Alt+S | step tools: half it / split two actions |
| Alt+W / Alt+A | work switch for what's in front of you: "At work" in the picker, the task's Personal/Work chip on the actions screen / see all (this popup only) |
| Ctrl+R | pick a task for me |
| Ctrl+, | settings (also the ⚙ in the picker's corner and the tray menu) |
| Ctrl+H | history (also "History" next to the ⚙, and the tray menu) |
| ⇧D / ⇧S | whole task done / stop (⇧S is an alias for Esc). Not Ctrl+D/Ctrl+S: those mean close and save elsewhere and get pressed by reflex |
| N · + · U | timer only (no text box there): note · another round (= and 2 work too) · undo |

Stop is Esc, done needs Shift (⇧D), and the beep doesn't take your keyboard, so a stray key
typed into another window can't end a session. Super+T brings a running timer forward.

## Install

**You need:** Linux with Python 3.11 or newer, `git`, and `sudo` for the system packages.
Tested day to day on **Fedora with GNOME (Wayland)**. Ubuntu 24.04 passes an automated install
test in a container but hasn't been used for real yet. Anything else may work; see the table.

```bash
git clone https://github.com/colonelkablam/twomins.git ~/Projects/twomins
cd ~/Projects/twomins
./install.sh
```

The installer:
- installs the system packages it needs (asks for your password),
- makes a Python virtual environment in `.venv` inside the folder (keep the folder: the app
  runs from it),
- adds **twomins** to the app menu and starts it in the tray when you log in,
- sets the **Super+T** hotkey (pick another: `TWOMIN_KEY='<Super><Shift>t' ./install.sh`).

Anything it can't do on your system is listed at the end, with what to do by hand.
**Fedora:** the tray icon needs a one-off log out and back in after the first install, then
run `./install.sh` once more.

Then press **Super+T** and type what you're avoiding.

| | Packages | Super+T and tray | Checked |
|---|---|---|---|
| **Fedora** (38+), GNOME | automatic (dnf) | automatic (tray after one log out, see above) | daily use; container test |
| **Ubuntu** (24.04+), GNOME | automatic (apt) | automatic. Ubuntu's tray support is built in | container test only |
| Ubuntu 22.04 | | | not supported (Python 3.10; needs 3.11+) |
| Other distros or desktops | skipped, with a list of what to install | menu and autostart work everywhere; set the shortcut by hand (the installer prints the command) | not yet |

### Uninstall
    ./uninstall.sh

Removes the menu entry, autostart, icon and hotkey. Keeps your data
(`~/.local/share/twomin`) and the system packages; delete the folder afterwards if you like.

## Update
    cd ~/Projects/twomins && git pull
    .venv/bin/twomin --quit; setsid -f .venv/bin/twomin --tray >/dev/null 2>&1

The install is editable, so a restart picks up new code. The database upgrades itself on
first launch. Re-run `./install.sh` only if the installer itself changed.

Quick test without waiting two minutes: `.venv/bin/twomin --quit; .venv/bin/twomin --seconds 10`
(then restart the tray as above).

## Settings and reset
⚙ in the picker's bottom-right corner, **Settings…** in the tray menu, or Ctrl+, . **Reset all
data** deletes every task, start and note; you have to type `clear data` first, and a backup
copy is always saved to `~/.local/share/twomin/backups/twomin-<date>-<time>.db`. To undo a
reset, quit twomins and copy that file back over `~/.local/share/twomin/twomin.db`.

## Config and data
- `~/.config/twomin/config.toml`: `seconds = 120`
- `~/.local/share/twomin/twomin.db`: SQLite (tasks, sessions = starts, notes)
- Font: Atkinson Hyperlegible Next, bundled (`twomin/assets/`, SIL Open Font License)

## Development
    .venv/bin/python tests/test_core.py

See `CLAUDE.md` for architecture, design principles and the roadmap.

## Licence
MIT, see `LICENSE`. The bundled font, Atkinson Hyperlegible Next, is under the SIL Open Font
License (`twomin/assets/AtkinsonHyperlegibleNext-OFL.txt`).
