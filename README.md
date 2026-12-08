# twomins

A small desktop app for the two-minute start: pick the task you're avoiding, shrink it to the
smallest physical action, run two minutes, and stop guilt-free, or keep going into flow.
Based on [The Two-Minute Start: How I Get Past ADHD Task Paralysis](https://youtu.be/5kxJjsetvho)
by Dr. Brandon Stewart (transcript in `docs/two-minute-start-transcript.txt`).

It is a starting tool, not a to-do list. It counts starts, not completions.

## Words

- **Task**: the whole thing you're avoiding, however big or vague ("Send ebay item"). It stays until it's done or you let it go.
- **Start**: one go at a task, from Enter to stopping. A task can have many starts; the weekly
  numbers count starts. (In the code and database: a *session*.)
- **Actions**: the one to three small physical things you type for a start ("find box", then
  "print label"). (In the code: *steps*.)
- **Flow**: time after the beep when you chose to keep going.

## How a start goes

1. **Super+T.** "What task are you avoiding?" Type it however it comes to you, or pick one from the list (the few
   tasks you've touched in the last two weeks; type to find older ones). Top right: your
   starts, flows, tasks done and time for the last 7 days. With nothing waiting, it says so.
   - **At work** (switch, Alt+W, or the tray menu): shows only work tasks; unticked you
     see only personal ones. It starts unticked every time the app starts, and unticks itself
     after the laptop has slept for 4+ hours. **See all** (Alt+A) shows both, just this once,
     with each task's side. Only one switch is on at a time: See all shows At work off, and
     turning See all off (or the next popup) puts you back on the side you were on.
2. **The actions screen.** The task name is at the top (click it to rename), with a
   Personal/Work chip next to it (click or Alt+W to move the task to the other side). Type the smallest
   next physical action. If it feels too small to count, you got it right.
   - Under two minutes? Line up one or two more in the dashed boxes.
   - ↓↑ or click to reuse an earlier action. F2 renames it (typos), ⇧Del hides it from
     the list; right-click for both. Hidden or renamed, its time still counts.
   - Quiet hints: "Make it physical" for vague steps, "Split it" (Alt+S) for two actions in
     one. Alt+H if the step feels too big: it asks for half of it.
   - Not now? **Keep for later** closes it. The task is saved from the moment you type it,
     and what you typed in the boxes is there next time. Nothing is counted either way.
3. **Enter starts the timer.** "Started ✓" straight away: that's the win. The small window
   sits in the corner, always on top. N opens a notepad to offload things. **M** (or –) shrinks
   it to a small strip with just the clock and your action; it opens up again at the beep, and
   the next timer remembers the choice.
4. **The beep.** The clock keeps counting while you choose (or ignore it):
   - **Keep going**: the window turns purple and counts up silently. That's flow, and it's
     counted as its own reward.
   - **+2 min** (+): another round with a beep.
   - **Stop for now** (Esc): always a win. The task stays in your list for next time.
   - **Whole task finished** (⇧D, any time; a quiet green button, so finishing the action
     isn't mistaken for finishing the task): five seconds to undo with U.

Tasks leave the list when they're done, when they fade (untouched for two weeks), or when you
let them go (⇧Del in the list). History is kept either way.

## The menu: tray / menu-bar icon, or ⋯ in the picker
On Linux, left-click the small "2" icon to open twomins and right-click for the menu; on a Mac,
click it for the menu. The menu has: start twomins, the At work switch, this week's count, then
**History…**, **How to use…** (tasks and starts, the four steps), **Settings…**, **About
twomins…** (credits, licence) and **Quit twomins**. The ⋯ in the picker's bottom-right corner
opens the same items, for when the tray icon is missing or hidden (a Mac's notch). An empty
picker links to **How it works** too.

## History
**History** next to the ⋯ in the picker, Ctrl+H, or **History…** in the tray menu. Every task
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
| ⇧Del (⇧⌫ on a Mac) | hide the highlighted thing: "let go" a task, hide an earlier action. Nothing is deleted. Like Shift+Del removing a browser suggestion; only while an action is unedited. Plain Delete on a task just says "⇧Del lets it go." until the next key |
| Alt+H / Alt+S | step tools: half it / split two actions |
| Alt+W / Alt+A | work switch for what's in front of you: "At work" in the picker, the task's Personal/Work chip on the actions screen / see all (this popup only) |
| Ctrl+R | pick a task for me |
| Ctrl+, | settings (also in the ⋯ menu in the picker's corner, and the tray menu) |
| Ctrl+H | history (also "History" next to the ⋯, and both menus) |
| ⇧D / ⇧S | whole task done / stop (⇧S is an alias for Esc). Not Ctrl+D/Ctrl+S: those mean close and save elsewhere and get pressed by reflex |
| N · M · + · U | timer only (no text box there): note · make small / big · another round (= and 2 work too) · undo |

Stop is Esc, done needs Shift (⇧D), and the beep doesn't take your keyboard, so a stray key
typed into another window can't end a session. Super+T brings a running timer forward.

**On a Mac:** Ctrl means the **Control** key, not ⌘, so the keys are the same as on Linux and
don't clash with macOS's own (⌘H hides an app). ⌘, also opens Settings. Alt is **Option**.
F2 is fn+F2. ⇧Del is ⇧⌫ (Shift + the delete key); the hints say so.

## Install

There are two ways to have a copy:
- **To use it** (`--release`): the newest release, and **Settings → Check for updates**
  moves you to the next one with one click. Start here if you're not changing the code.
- **To develop it** (no flag): whatever is on `main`. You update it with `git pull`.

### On a Mac

**You need:** macOS 12 or newer (Apple Silicon or Intel) and about 10 minutes.

1. Open **Terminal** (Spotlight: type "Terminal") and paste:
   ```bash
   git clone https://github.com/colonelkablam/twomins.git ~/twomins
   ```
   If the Mac has never used `git`, it offers to install Apple's "command line developer
   tools". Click **Install**, wait for it to finish, then paste the line again.
2. Then:
   ```bash
   cd ~/twomins && ./install.sh --release
   ```
   macOS's own Python is too old, so the installer asks to download a private copy with
   **uv** (from astral.sh). Press Enter. It doesn't change anything else on the Mac.
3. twomins is now in the **menu bar** (the round "2"), starts when you log in, and is in
   Spotlight. Click the icon, or open twomins from Spotlight, and type what you're avoiding.
4. **A hotkey (optional, once):** open the **Shortcuts** app and make a new shortcut. Add the
   action **Open App** and choose **twomins**. Click ⓘ (top right) → **Add Keyboard Shortcut**
   and press **Control+Option+T**.

macOS may ask once whether twomins can show notifications: say yes, so you get the beep message.
Keep the `~/twomins` folder: the app runs from it.

### On Linux

**You need:** Python 3.11 or newer, `git`, and `sudo` for the system packages.
Tested day to day on **Fedora with GNOME (Wayland)**. Ubuntu 24.04 passes an automated install
test but hasn't been used for real yet. Anything else may work; see the table.

```bash
git clone https://github.com/colonelkablam/twomins.git ~/Projects/twomins
cd ~/Projects/twomins
./install.sh --release        # or just ./install.sh for a development copy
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

| | Packages | Hotkey and tray | Checked |
|---|---|---|---|
| **Fedora** (38+), GNOME | automatic (dnf) | automatic (tray after one log out, see above) | daily use; CI |
| **Ubuntu** (24.04+), GNOME | automatic (apt) | automatic. Ubuntu's tray support is built in | CI only |
| **macOS** 12+ | Python via uv if needed | menu bar automatic; hotkey via Shortcuts (above) | CI (Apple Silicon and Intel); real Mac: first tries |
| Ubuntu 22.04 | | | not supported (Python 3.10; needs 3.11+) |
| Other distros or desktops | skipped, with a list of what to install | menu and autostart work everywhere; set the shortcut by hand (the installer prints the command) | not yet |

### Uninstall
Settings → **Uninstall** (click twice), or in a terminal:

    ./uninstall.sh

Removes the menu entry or app, autostart and hotkey. Keeps your data and the system packages,
unless you tick **Also delete my data** in Settings (then type `clear data`: backups go too).
Delete the twomins folder afterwards; Settings never deletes it, because on a development copy
it holds the code.

## Update
**A release copy:** Settings → **Check for updates** → **Update and restart**. It only
goes online when you click, backs up your data first, and links to what's new. Or in a
terminal: `~/twomins/.venv/bin/twomin --update`. `twomin --version` says which version you have.

**A development copy:**

    cd ~/Projects/twomins && git pull && .venv/bin/twomin --restart

The install is editable, so a restart picks up new code. The database upgrades itself on
first launch. Re-run `./install.sh` only if the installer itself changed.

Quick test without waiting two minutes: `.venv/bin/twomin --quit; .venv/bin/twomin --seconds 10`
(then `.venv/bin/twomin --restart` to bring the tray back).

## Settings, backups and reset
**Settings…** in the ⋯ menu (the picker's bottom-right corner) or the tray menu, or Ctrl+, .
If the window is shorter than its contents, **More below ↓** at the bottom says so.

- **Where things are:** your data (with its size and the backups' size), the settings file and
  the app folder, each with an **Open** button.
- **Backups:** **Back up now** saves a copy whenever you like. One is also saved every week
  (the last four weekly ones are kept; nothing else is ever pruned) and before every update,
  reset and restore, in the `backups` folder next to your data (see below).
  Settings lists the newest five (**Show all** for the rest); **Delete** (click twice) bins one
  you don't want; **Restore**
  (click twice) puts one back. What you had is saved first, so a restore can be undone too. A
  copy made by a newer twomins can't be restored into an older one.
- **Reset all data** deletes every task, start and note; you have to type `clear data` first,
  and a backup is saved first.
- **Uninstall:** see above.

## Config and data
| | Linux | macOS |
|---|---|---|
| Config (`seconds = 120`) | `~/.config/twomin/config.toml` | `~/Library/Application Support/twomin/config.toml` |
| Data (SQLite: tasks, sessions = starts, notes) | `~/.local/share/twomin/twomin.db` | `~/Library/Application Support/twomin/twomin.db` |
- Font: Atkinson Hyperlegible Next, bundled (`twomin/assets/`, SIL Open Font License)

## Development
    .venv/bin/python tests/test_core.py

GitHub Actions (`.github/workflows/ci.yml`) runs the install, the core tests and a scripted UI
run with screenshots on Ubuntu, Fedora and macOS (Apple Silicon and Intel) for every push.

**Releasing:** when CI is green on `main`, tag the tip of `main` and write a few lines of
release notes (they're what "What's new" opens):

    git checkout main && git pull
    git tag -a v0.4.1 -m "One line on what changed"
    git push origin v0.4.1
    # then GitHub → Releases → Draft a new release → choose the tag → notes → Publish

Release copies only ever see tags, so pushing to `main` never reaches them. A new tag needs a
new commit: two tags on one commit count as the same version. Fixes bump the last number
(0.4.**1**), features the middle one (0.**5**.0).

See `CLAUDE.md` for architecture, design principles and the roadmap.

## Licence
MIT, see `LICENSE`. The bundled font, Atkinson Hyperlegible Next, is under the SIL Open Font
License (`twomin/assets/AtkinsonHyperlegibleNext-OFL.txt`).
