<p align="center">
  <img src="docs/banner.png" alt="Raven Monitor — Real-time PC hardware monitor">
</p>

<p align="center">
  <a href="https://github.com/raven93939/Raven-Monitor/releases"><img src="https://img.shields.io/github/v/release/raven93939/Raven-Monitor" alt="Latest release"></a>
  <a href="https://github.com/raven93939/Raven-Monitor/actions"><img src="https://github.com/raven93939/Raven-Monitor/actions/workflows/build-windows.yml/badge.svg" alt="Windows build status"></a>
  <a href="https://github.com/raven93939/Raven-Monitor/actions"><img src="https://github.com/raven93939/Raven-Monitor/actions/workflows/build-linux.yml/badge.svg" alt="Linux build status"></a>
  <a href="https://github.com/raven93939/Raven-Monitor/blob/main/LICENSE"><img src="https://img.shields.io/badge/licence-MIT-green" alt="Licence: MIT"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-0078D6" alt="Platform: Windows and Linux">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue" alt="Python 3.10+">
</p>

A HWiNFO-style real-time PC hardware monitor for Windows and Linux — live stats,
specs and graphs in one dark-themed desktop window, with a refreshed
modern look: grouped CPU, GPU, Memory, System and FPS panels in the
black-and-grey Graphite theme with a soft green accent, and
gradient-style fills under the charts.

![Raven Monitor overview in the Graphite theme — CPU, GPU and memory groups with live readings](docs/screenshot.png)

![Raven Monitor charts — CPU, GPU, RAM and FPS history](docs/screenshot-charts.png)

## Download (Windows)

**No Python needed — just download and double-click:**

1. Go to the [Releases page](https://github.com/raven93939/Raven-Monitor/releases)
   and download `RavenMonitor-v1.4.0-windows.zip` (or the latest
   `RavenMonitor-v*-windows.zip`) from the latest release.
2. Extract the zip anywhere, then double-click `RavenMonitor.exe`.
   That's it — FPS tracking works out of the box, because the zip
   includes PresentMon in `tools/PresentMon.exe` next to the exe.

Windows 10 / 11, 64-bit only. The exe is a single file — it does not
install anything and does not need Python. Your view choices are saved
to `config.json` next to the exe, and CSV logs go to a `logs/` folder
next to the exe. Keep the `tools/` folder next to `RavenMonitor.exe`
if you want FPS tracking — that is where the bundled PresentMon lives.

**Standalone exe:** the release also has `RavenMonitor.exe` on its
own, for anyone who already has PresentMon. With that download, FPS
tracking needs PresentMon installed separately — put
`PresentMon.exe` on your PATH, or in a `tools/` folder next to
`RavenMonitor.exe` (see "FPS tracking" below).

> **First run — SmartScreen:** the exe is not code-signed (signing
> certificates cost money), so Windows SmartScreen may warn that it
> is from an unknown publisher. Click **More info**, then **Run anyway**.
> Some antivirus software also flags unsigned PyInstaller exes as a
> false positive. If you would rather not run an unsigned exe, run
> from source instead (see "Install on Windows" below).

**Still needed separately — not bundled with the exe:**
- **CPU temperature on Windows** needs LibreHardwareMonitor running
  (see "CPU temperature on Windows" below). The `wmi` package the
  exe needs to talk to it *is* bundled, so no extra install there.
- **FPS tracking with the standalone exe only** needs PresentMon —
  see "FPS tracking" below. The recommended zip download already
  includes PresentMon 2.6.1 (MIT licence, Copyright (C) 2017-2024
  Intel Corporation — see [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)).

## Download (Linux)

**A separate download from the Windows exe — and it is not a
`.exe`. Linux uses a tar.gz with a Linux binary:**

1. Go to the [Releases page](https://github.com/raven93939/Raven-Monitor/releases)
   and download `RavenMonitor-v1.4.0-linux.tar.gz` (or the latest
   `RavenMonitor-v*-linux.tar.gz`) from the latest release.
2. Extract it anywhere, then run `./RavenMonitor` from a terminal
   (or double-click it in your file manager, if your desktop
   supports that). No install, no Python, no PresentMon needed.
   It needs a Linux system from 2024 or newer (glibc 2.39 or
   later — Ubuntu 24.04+, Fedora 40+, Debian 13+); older
   systems cannot run the bundled interface library.

```bash
tar -xzf RavenMonitor-v1.4.0-linux.tar.gz
./RavenMonitor
```

Your view choices are saved to `config.json` next to the binary,
and CSV logs go to a `logs/` folder next to it — same as Windows.

**No FPS tracking on Linux:** PresentMon is Windows-only, so the
Linux build has no FPS cards, no FPS chart and no FPS tracking
row at all — they are removed, not shown as N/A, and there are
no FPS toggles in Customise view. Everything else (CPU, GPU,
RAM, disk, network, charts, CSV logging) works the same. CSV
logs on Linux simply have no FPS columns. There is no MangoHud
or other Linux FPS replacement in this version.

## Features

- **System overview** — CPU model, cores / threads, RAM, GPU name and VRAM,
  motherboard, OS, disks and uptime.
- **Live cards** — CPU usage, CPU temperature, CPU clock, per-core
  CPU usage (average and busiest core), hottest CPU core, RAM used,
  GPU usage, GPU temperature, GPU hotspot, GPU VRAM, GPU clock,
  GPU power, GPU fan speed, disk read / write and network down / up.
- **Live graphs** — scrolling line charts for CPU usage,
  CPU temperature, GPU usage, GPU temperature, GPU hotspot and RAM
  usage (plus FPS and frame time on Windows), updating every second.
  The charts show the last minute by default; Settings offers
  5-minute and 30-minute windows too (see "Settings" below).
- **FPS tracking (Windows only)** — Current, Average, 1% Low and
  0.1% Low FPS plus frame time for any game, captured with
  PresentMon on Windows (see "FPS tracking" below). A frame-time
  graph shows every frame's time so stutters show up as spikes,
  and the session summary counts stuttered frames. Pick the game
  from your installed Steam library, use Detect, Browse... or
  just type a process name. Shows **N/A** when PresentMon is not
  installed or no game is being tracked. The Linux build has no
  FPS features at all — see "Download (Linux)".
- **In-game overlay** — a small always-on-top window with draggable
  metric boxes (FPS, temperatures, usage…) that floats over your
  game while you play, opened with the **Overlay** button or a
  shortcut (Ctrl+Alt+O by default, Windows only). Your box layout
  is saved and restored (see "In-game overlay" below).
- **Mini Mode** — a compact always-on-top strip (FPS, temperatures,
  usage at a glance) that sits in a corner of the screen while
  you play, like the Nvidia Overlay or Razer Cortex strip.
  Opened with the **Mini Mode** button or a shortcut (Ctrl+Alt+M
  by default, Windows only); drag it anywhere, pick which
  metrics it shows and how see-through it is (see "Mini Mode"
  below).
- **Top processes** — a Task Manager-style list of the hungriest
  processes by CPU or memory, refreshing every 5 seconds (see
  "Top processes" below).
- **Deeper sensors** — per-core CPU usage and temperatures where
  the platform exposes them, GPU hotspot / junction temperature
  where the backend reports it, and minimum / average / maximum
  per sensor since the app started, in **Sensor details** (see
  "How the sensors work" below). Anything a sensor cannot provide
  shows **N/A**, never a guessed number.
- **Customise what you see** — show or hide any card, chart or the
  system overview, so the window only shows what you care about
  (see "Customise what you see" below).
- **Session summaries** — when a game session ends, a summary pops
  up with play time, average FPS, 1% Low and 0.1% Low FPS, average
  / median / p95 / p99 frame time, stuttered frames, average and
  peak GPU / CPU temperatures, GPU / CPU usage and peak RAM usage.
  Past sessions are kept in **Sessions** and can be revisited any
  time (see "Session summaries" below). On Linux the summary
  covers hardware stats, with no FPS rows.
- **Upgrade advisor** — each session is checked against sustained
  problems (not one-off spikes): a GPU or CPU that runs hot for a
  large share of the session, a CPU bottleneck, a maxed-out GPU,
  nearly-full RAM or stuttering frame times each get a plain-English
  recommendation with what to do about it (see "Upgrade advisor"
  below).
- **Alert rules** — warnings while you play when readings stay
  past a line you set: one rule can watch several readings at
  once ("GPU temp above 80 °C and GPU usage above 90%"), and a
  rule that fires stays active until you press **Resume normal**
  (see "Alert rules" below).
- **Minimise to tray** — closing the window can hide Raven Monitor
  in the system tray instead of quitting, so it keeps monitoring
  while you play (see "Minimise to tray" below).
- **Shareable session reports** — turn any session into a
  ready-to-post card image, or copy a plain-text version for
  Discord or chat. **Compare sessions** puts two past sessions
  side by side with the differences highlighted (see "Sharing and
  comparing sessions" below).
- **Settings** — one window to turn features on or off, with a
  plain-English explanation of what each one does (see "Settings"
  below).
- **Update checker** — when the app starts it quietly checks
  GitHub for a newer version and shows a small note in the
  corner of the bottom bar when one is out. It sends no data
  about you or your PC, and can be turned off in Settings.
- **Benchmark mode** — one click runs a ~60-second load on
  your CPU, memory and disk, then scores this PC (CPU
  single-core and all-cores, memory, disk, plus one overall
  score). Runs are saved, so you can compare before and after
  an upgrade. Scores only mean something against other Raven
  Monitor runs on the same PC — not against other benchmark
  tools — and there is no 3D test: the GPU section shows
  temperature, clock and power during the run instead.
- **Controls** — refresh rate (1 s / 2 s / 5 s), pause / resume,
  clear history and dark theme.
- **CSV logging** — optional per-sample log in `logs/` with a timestamp,
  e.g. `logs/raven_monitor_20261205_203000.csv`.

## Requirements

- Windows 10 / 11, or Linux (64-bit, with a display and Tk — see below)
- Python 3.10+ (only when running from source)
- A supported GPU for GPU stats — NVIDIA, AMD, or Intel (otherwise
  GPU cards show **N/A**; see "GPU support" below)
- No other hardware or accounts needed

## Install on Windows (run from source)

Prefer the one-click exe? See [Download (Windows)](#download-windows)
above — the steps below are for running from Python source, e.g. if
you want to change the code.

```powershell
# 1. Clone the repo (or download it), then open a terminal in the folder
cd Raven-Monitor

# 2. Create a virtual environment
python -m venv .venv
.venv\Scripts\activate

# 3. Install the dependencies
pip install -r requirements.txt

# 4. Run it
python main.py
```

To build the exe yourself on Windows instead, just double-click
`build.bat` — it creates the virtual environment, installs the
dependencies and runs PyInstaller, producing `dist\RavenMonitor.exe`.

That's it — the app uses only `tkinter` (built into Python),
`matplotlib` for the charts and `psutil` for the stats. No PyQt,
no heavy installer.

To run it again later, just repeat steps 2–4
(`.venv\Scripts\activate`, then `python main.py`).

## Install on Linux (run from source)

Prefer the one-click Linux binary? See
[Download (Linux)](#download-linux) above — the steps below are
for running from Python source.

```bash
# 1. Clone the repo (or download it), then open a terminal in the folder
cd Raven-Monitor

# 2. Install Tk for tkinter (Debian / Ubuntu; other distros: python3-tk
#    or tk from your package manager)
sudo apt install python3-tk

# 3. Create a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 4. Install the dependencies
pip install -r requirements.txt

# 5. Run it
python main.py
```

## Customise what you see

Raven Monitor shows everything by default, but you can hide
anything you do not need, to reduce clutter.

1. Click **Customise view** near the top of the window. It opens
   a panel with a checkbox for the system overview, for every
   live card (CPU usage, CPU temp, CPU clock, CPU cores, CPU core
   temp, RAM, GPU usage, GPU temp, GPU hotspot, GPU VRAM, GPU clock,
   GPU power, GPU fan, disk, network — plus FPS now, Average FPS,
   1% Low FPS and Frame time on Windows only) and for every chart
   (CPU usage, CPU temperature, GPU usage, GPU temperature,
   GPU hotspot, RAM usage — plus FPS on Windows only).
   On Linux there are no FPS checkboxes at all.
2. Untick anything you want to hide. It disappears immediately —
   hidden card rows collapse, and the chart grid reflows to the
   charts that are left, with no empty blank cells.
3. Click **Show all** (or **Reset view**) to bring everything back.

**Example — FPS and GPU temperature only (Windows only):** in Customise view,
untick everything except the **GPU temp** card, the **FPS now**
card, and the **GPU temperature** and **FPS** charts. The window
then shows just those two cards and those two charts until you
change the toggles again.

Your choices are saved automatically to `config.json` in the
app folder and remembered when you restart the app. `config.json`
is git-ignored, so your personal view is never committed to the
repository. Deleting `config.json` — or editing it to something
invalid — simply resets the app to showing everything; it never
stops the app from starting.

Hiding a card or chart only hides it from view. Sensors are still
sampled in the background, and CSV logging still records all
values, so you can bring a metric back at any time without
losing its history for that session.

## Settings

Click **Settings** in the controls bar to open one window for
turning features on or off. Every setting has a plain-English
explanation of what it does, changes apply immediately, and
everything is saved to `config.json` (see "Customise what you
see" above for where it lives).

| Setting | Default | What it does |
|---|---|---|
| Temperature alerts | On | Turns the alert rules on or off. The rules themselves live under **Alert rules…** below. |
| Chart time window | 1 minute | How much history the charts show: the last minute, 5 minutes or 30 minutes. Longer windows show more of a session at a glance — the charts are downsampled for display, so they use barely any extra memory (a full 30-minute history is about 0.1 MB; drawing it adds a few MB while it is on screen). |
| Minimise to tray | Off | Closing the window hides Raven Monitor in the system tray instead of quitting. |
| Ask about a running game | On (Windows only) | When the app opens and a game looks like it is already running, ask whether to track it. |
| Record gaming sessions | On | Keeps a history of your finished sessions so you can look back and compare them. |
| Show session summary when a session ends | On | Pops up the summary when a game closes. Off means a quiet finish — sessions are still recorded and listed under **Sessions**. |
| Upgrade advisor recommendations | On | Adds plain-English upgrade advice to session summaries. Off means just the raw numbers. |
| In-game overlay | On | Shows the small always-on-top overlay window with live readings while you play. Off hides it entirely (the **Overlay** button then says so instead of opening it). |
| Overlay shortcut | On (Windows only) | Lets the shortcut below open and close the overlay at any time, even while you are in a game. Off means only the **Overlay** button works. |
| Overlay shortcut key | Ctrl+Alt+O (Windows only) | The key combination that opens and closes the overlay. Ctrl+Alt+O is the default because Ctrl+Shift+O is taken by AMD Software and Shift+Tab is Steam's overlay shortcut. If another program already uses your pick, the app says so in the status line and the button still works. |
| Mini Mode | On | Shows the small always-on-top strip with live readings (FPS, temperatures, usage) in a corner of the screen while you play. Off hides it entirely (the **Mini Mode** button then says so instead of opening it). |
| Mini Mode shortcut | On (Windows only) | Lets the shortcut below open and close Mini Mode at any time, even while you are in a game. Off means only the **Mini Mode** button works. |
| Mini Mode shortcut key | Ctrl+Alt+M (Windows only) | The key combination that opens and closes Mini Mode. Ctrl+Alt+M is the default because no common game or overlay claims it. If another program already uses your pick, the app says so in the status line and the button still works. |
| Mini Mode opacity | 90% | How see-through the Mini Mode strip is: 100% is fully solid, 70% is the most transparent it goes, so the strip stays readable against a bright game. |

Which cards and charts are shown is not in Settings — that stays
in **Customise view** at the top of the main window, and the
Settings window has a button that opens it for you.

## Alert rules

While you play, Raven Monitor watches your readings against
*rules* you can build yourself. Each rule is a plain-English
sentence made of one or more conditions — a sensor, "above" or
"below", and a threshold — joined by **all** (every condition
must hold) or **any** (any one is enough). For example:

- "Alert when GPU temp is above 80 °C and GPU usage is above 90%"
- "Alert when CPU temp is above 90 °C or RAM usage is above 90%"

The two built-in rules are the old temperature alerts, unchanged:
**GPU too hot** (GPU temp above 85 °C) and **CPU too hot** (CPU
temp above 90 °C). You can edit, disable or delete them like any
rule, and add your own. Conditions can watch GPU / CPU / GPU
hotspot temperatures, GPU / CPU / RAM usage, FPS and frame time.

A rule's conditions have to hold continuously for 10 seconds
before anything happens — a one-second spike while a game loads
does nothing. When a rule fires, a red banner appears under the
header naming the rule and the readings that tripped it
("GPU too hot — GPU temp is 87 °C (above 85 °C)"), and the event
is recorded: if a session is running, its summary shows how many
alerts fired during it. A rule can also show a tray notification
when it fires, if you tick that box and the tray icon is running.

**Latching:** a rule that fires stays active — banner up, marked
as waiting for you — until you press **Resume normal**. It does
not clear itself the moment a temperature dips for a second, so a
card that keeps bouncing over the line cannot spam you, and you
cannot miss an alert by looking away. Pressing Resume normal
clears it; if the readings are still past the line, the rule
needs another full 10 seconds before it can fire again. A rule
can be set to not latch instead — then it behaves the old way:
it fires once and re-arms as soon as its readings drop back,
and its banner hides itself when they do.

A sensor reading **N/A** can never alert. Turn alerts off in
Settings, or open **Alert rules…** from the Settings → Alerts
section to add, edit, enable, disable or delete rules (and
restore the two built-in ones). Rules are saved to `config.json`;
an old config without rules gets the built-in ones, with its old
GPU / CPU alert temperatures carried over, so updating never
silently changes your alert levels.

## Minimise to tray

With **Minimise to tray** on in Settings, closing the window
hides Raven Monitor in the system tray instead of quitting — it
keeps monitoring while you play. Right-click the tray icon for
**Show** (bring the window back) or **Quit** (exit properly).
The first time it hides, a small notification tells you it is
still running, so closing the window never looks like the app
vanished.

The tray needs the optional `pystray` package, which is not
installed by default:

```powershell
pip install pystray
```

If it is not installed — or the desktop has no system tray —
the option is greyed out in Settings, closing the window quits
normally, and nothing breaks. (It is commented out in
`requirements.txt`, like the Windows-only `wmi` package.)

## In-game overlay

Click **Overlay** in the tools bar (or press the shortcut) to
open a small always-on-top window that shows live readings
while a game runs — no need to alt-tab back to the main window.
It contains one box per metric: FPS, average FPS and frame time
on Windows, plus GPU temp, CPU temp, GPU / CPU usage, RAM usage,
GPU / CPU clock, GPU power and GPU fan on both platforms.

- **Add a box** — click **+ Add** in the overlay's header and
  pick a metric. Every metric can appear once.
- **Move a box** — drag it by its title bar (or anywhere on the
  box except its ✕ button) to anywhere inside the overlay window.
  Drag the header bar to move the whole window, and the ◢ grip
  in the bottom-right corner to resize it.
- **Remove a box** — click the ✕ on the box.
- Your layout — which boxes, where they are, and the window's
  size and position — is saved to `config.json` automatically
  and restored next time you open the overlay.

**The shortcut** — Ctrl+Alt+O by default — opens and closes
the overlay at any time, even while you are in a game. It is
Windows-only, and you can change the key (or turn the shortcut
off) in Settings → Overlay. Ctrl+Alt+O was chosen because
Ctrl+Shift+O is AMD Software's overlay shortcut and Shift+Tab
is Steam's. If another program already uses your chosen key,
the app says so in the status line and the **Overlay** button
keeps working. On Linux there is no global shortcut: use the
**Overlay** button instead.

**An honest limitation — please read this before expecting
magic:** the overlay is a normal always-on-top window, so it
shows over **borderless and windowed** games, but it **cannot
draw over exclusive-fullscreen games**. Drawing over a
fullscreen game would need a hook into the graphics API
(DirectX / Vulkan) — the approach MSI Afterburner and similar
tools use — which is a much bigger piece of work and can trip
anti-cheat systems. If your game runs in exclusive fullscreen,
switch it to borderless windowed mode and the overlay will
appear. The overlay reads the same live data as the main
window; it does not sample anything twice.

## Mini Mode

Click **Mini Mode** in the tools bar (or press the shortcut) to
open a small always-on-top strip — one row of readings, no
boxes to manage — that sits in a corner of the screen while
you play, in the style of the Nvidia Overlay or Razer Cortex
strip. It shows FPS and frame time on Windows, plus GPU temp,
CPU temp, GPU / CPU usage, RAM usage and GPU clock on both
platforms.

- **Move it** — drag the strip anywhere on screen. Its position
  is saved to `config.json` automatically and restored next
  time you open it.
- **Choose what it shows** — Settings → Mini Mode →
  **Mini Mode metrics…** opens a picker with one checkbox per
  metric. At least one metric always stays on.
- **How see-through it is** — Settings → Mini Mode opacity,
  from 70% (most transparent) to 100% (fully solid). It never
  goes below 70%, so the strip stays readable against a bright
  game.
- **Close it** — click the ✕ on the strip, the **Mini Mode**
  button again, or the shortcut.

**The shortcut** — Ctrl+Alt+M by default — opens and closes
Mini Mode at any time, even while you are in a game. It is
Windows-only, and you can change the key (or turn the shortcut
off) in Settings → Mini Mode. Ctrl+Alt+M was chosen because no
common game or overlay claims it, and it sits next to the
overlay's Ctrl+Alt+O. The overlay and Mini Mode have separate
shortcuts and separate hotkeys, so they never interfere: either,
both or neither can be open. If another program already uses
your chosen key, the app says so in the status line and the
**Mini Mode** button keeps working. On Linux there is no global
shortcut: use the **Mini Mode** button instead.

**The same honest limitation as the overlay:** Mini Mode is a
normal always-on-top window, so it shows over **borderless and
windowed** games, but it **cannot draw over exclusive-fullscreen
games**. Switch the game to borderless windowed mode and it
appears. Like the overlay, it reads the same live data as the
main window; it does not sample anything twice.

## Top processes

Click **Processes** in the tools bar to open a Task
Manager-style list of the hungriest processes on your PC —
name, CPU % and memory use — sorted by CPU or memory (click a
column heading to switch). It refreshes every 5 seconds, not
every second: listing every process is far heavier than reading
one sensor, and a 5-second cadence still catches a runaway
process while it is happening. The window shows how many
processes it saw and how long the refresh took.

One quirk to know about: CPU % may show 0.0% for every process
on the very first pass, because the reading is measured since
the previous check and there was no previous check yet. The
next refresh, 5 seconds later, shows real numbers — the window
says so, rather than pretending the first numbers are
meaningful.

## Sensor details

Click **Sensor details** in the tools bar for a live table of
minimum / average / maximum per sensor since the app started
(or since **Clear history**, which resets them): CPU usage, CPU
temp, GPU usage, GPU temp, GPU hotspot, RAM usage, and FPS on
Windows. Below that, every CPU core gets its own row with its
current usage and temperature (where a per-core temperature
sensor exists). A sensor with no readings shows —, never a
made-up zero. See "How the sensors work" below for which
sensors exist on which platform.

## How the sensors work

**How often:** every sensor in the table below is re-read once per
refresh tick — every 1, 2 or 5 seconds, whichever you pick in the
toolbar (default 1 second). FPS is the exception: PresentMon reports
one row per frame, so frame times are measured per frame, not per
tick — see [FPS tracking](#fps-tracking).

**What leaves your PC: nothing.** Raven Monitor makes no network
calls, collects no telemetry, and needs no account. Every number
comes from the sources in the table below — the operating system,
your drivers, or a local tool running on your own machine — and the
only files it writes are local ones (settings, session history, and
a CSV log only if you turn logging on). If a source cannot provide
a value, the card shows **N/A** rather than a guess.

| Sensor | How it is read |
|---|---|
| CPU usage, clock, RAM, disk, network, uptime | `psutil` |
| Per-core CPU usage | `psutil` (`cpu_percent(percpu=True)`) — all cores, both platforms |
| Per-core CPU temperatures | Intel `coretemp` "Core N" sensors on Linux; LibreHardwareMonitor "CPU Core #N" sensors on Windows. AMD on Linux has no per-core temperature sensor — only the package temperature (Tctl) is exposed — so per-core temps show **N/A** there, while the package temp still reads. |
| GPU hotspot / junction temperature | AMD `amd-smi` "junction" and `rocm-smi` "Temperature (Sensor junction)" on Linux; LibreHardwareMonitor "GPU Hot Spot" on Windows. `nvidia-smi` does **not** expose a hotspot reading, so NVIDIA cards show **N/A** for the hotspot — there is no honest way to get it from the NVIDIA driver tool. (LibreHardwareMonitor can report it for an NVIDIA card on Windows if it exposes the sensor.) |
| GPU stats (NVIDIA) | `nvidia-smi`, which ships with the NVIDIA driver. No extra software or login needed. |
| GPU stats (AMD) | `amd-smi` (newer AMD GPUs / ROCm 7+), or the older `rocm-smi` on Linux. LibreHardwareMonitor over WMI on Windows is a fallback. |
| GPU stats (Intel Arc / Data Center) | `xpu-smi` (Intel XPU Manager). LibreHardwareMonitor over WMI on Windows is a fallback. |
| GPU name / VRAM only (any vendor, no tool) | `Win32_VideoController` on Windows — name and VRAM only; live stats show **N/A**. |
| CPU temperature (Windows) | LibreHardwareMonitor (or OpenHardwareMonitor) running, read over WMI. See below. |
| CPU temperature (Linux) | `psutil.sensors_temperatures()` where the kernel exposes it. |
| Min / average / max per sensor | Tracked in the collector since the app started (or since **Clear history**); shown in **Sensor details**. A sensor with no readings has no entry — never a zero. |
| SSD health (SMART) | **Not included — see below.** |

### SSD health — why it is not included

SSD health (SMART % life remaining) was investigated and
deliberately left out. There is no dependency-free, safe,
cross-platform way to read it from Python: `psutil` does not
expose SMART data at all, and the usual tool — `smartctl` —
is an optional external program that needs administrator / root
access, is not installed by default on either platform, and
reads raw drive data. Bundling a SMART reader would mean a new
dependency, admin rights, and per-drive quirks, for one number
that most users check once in a blue moon. If enough people
ask for it, the honest way to add it is as an *optional*
external-tool integration (read `smartctl` output when it is
installed, show **N/A** when it is not) — not by faking a
value. Until then, the README says so plainly instead of
pretending the feature exists.

### GPU support

Raven Monitor tries the vendor tools in order — NVIDIA, then AMD,
then Intel — and fills in any gaps from LibreHardwareMonitor on
Windows. A field the available tools cannot provide stays **N/A**
rather than being guessed.

| GPU | Tool | Temp | Hotspot | Load | VRAM | Clock | Power | Fan |
|---|---|---|---|---|---|---|---|---|
| NVIDIA | `nvidia-smi` | Yes | No† | Yes | Yes | Yes | Yes | Yes |
| AMD | `amd-smi` (Linux / ROCm 7+) | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| AMD | `rocm-smi` (Linux, older) | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| AMD | LibreHardwareMonitor (Windows) | Yes | Yes | Yes | Best effort | Yes | Yes | Best effort |
| Intel Arc / Data Center | `xpu-smi` | Yes | No | Sometimes* | Yes | Sometimes* | Yes | Often N/A |
| Intel Arc | LibreHardwareMonitor (Windows) | Yes | Yes | Yes | Best effort | Yes | Yes | Best effort |
| Any, no tool installed | `Win32_VideoController` (Windows) | N/A | N/A | N/A | Name + VRAM only | N/A | N/A | N/A |

† `nvidia-smi` has no hotspot field, so the GPU hotspot card
and chart show **N/A** on NVIDIA — the only honest reading
there. LibreHardwareMonitor on Windows can report a hot spot
for an NVIDIA card if it exposes the sensor.

\* On some consumer Intel Arc drivers, utilisation, clock and fan
read **N/A** from `xpu-smi` — a driver telemetry limit, not a bug.
Power and memory usually still report.

AMD on Windows has no `amd-smi` in the standard Adrenalin driver,
so live AMD stats on Windows come from LibreHardwareMonitor (free,
open source — run it alongside Raven Monitor, as with CPU
temperature). VRAM and fan speed from LibreHardwareMonitor are
best-effort: VRAM is reported in GB and fan speed comes from the
fan-control percentage, so both can be approximate.

### CPU temperature on Windows — important

Ryzen CPUs do not expose temperature through the standard Windows APIs
that Python can read. Raven Monitor therefore tries LibreHardwareMonitor
over WMI, and if that is not available it honestly shows **N/A**
instead of inventing a number.

To get CPU temperature:

1. Download LibreHardwareMonitor (free, open source) and run it
   **as administrator** — right-click it and choose "Run as
   administrator" — and keep it open while Raven Monitor is
   open. Without elevation its WMI provider publishes no
   sensors, so CPU temperature stays N/A even though
   LibreHardwareMonitor is visibly running.
2. Restart Raven Monitor. CPU temperature should now appear.

If it still shows N/A, the Sensor details window says which
stage failed, and this PowerShell check shows what WMI
actually publishes:

```powershell
Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor | Where-Object SensorType -eq Temperature
```

No rows at all means LibreHardwareMonitor is not running
elevated (or not running); rows with no CPU temperature means
this PC reports none.

`pip install wmi` is only needed when running Raven Monitor
from source — the packaged app already bundles the `wmi`
package, and installing it into system Python can never affect
the frozen exe. (It is commented out in `requirements.txt` —
it is Windows-only.)

If LibreHardwareMonitor is not running, everything else still works —
only CPU temperature shows **N/A**.

## FPS tracking

Raven Monitor can track real frame rates for any game, on any PC —
nothing here is tied to a particular game, GPU, resolution or
target frame rate. All numbers come from live frame-presentation
events on your own machine.

PresentMon needs administrator rights (or membership in the
"Performance Log Users" group) to capture frames. If tracking
stops as soon as it starts, run Raven Monitor as administrator
(right-click it and choose "Run as administrator") — the app
tells you so before launching, and if PresentMon still fails it
quotes PresentMon's own error instead of guessing. The app
itself never asks for elevation on launch; that choice is yours.

### What it measures

| Card | Meaning |
|---|---|
| FPS now | Frames presented in the last 1 second. |
| Average FPS | 1000 divided by the mean frame time over the session — the standard PresentMon way of computing mean FPS. |
| 1% Low FPS | The FPS during the worst 1% of frames. Each frame contributes its own FPS (1000 / its frame time); the 1st percentile of those per-frame FPS values is the 1% Low. Computed over the current session (up to the most recent 10,000 frames). Needs at least 100 frames, otherwise it shows **N/A**. |
| 0.1% Low FPS | The FPS during the worst 0.1% of frames — the same idea, for the very worst hitches. Needs at least 1,000 frames (0.1% of 1,000 is one frame, so with fewer there is not even one frame in the tail to measure); otherwise it shows **N/A**. |
| Frame time | The most recent frame's time in ms (16.7 ms ≈ 60 FPS, 8.3 ms ≈ 120 FPS). |

### Frame-time graph and stutter

Next to the FPS chart is a **Frame time** chart: one point per
frame, in ms, over the same time window — a stutter shows up as
a spike, which is exactly what a hitch looks like on a chart.
The charts show the last minute by default; Settings offers
5-minute and 30-minute windows (the longer windows are
downsampled for display, so they stay fast and use barely any
extra memory).

The session summary also reports frame-time depth, all computed
over the session (up to the most recent 10,000 frames):

- **Median, p95 and p99 frame time** — the typical frame, and
  how bad the slow tail gets.
- **Stutter** — a frame counts as a stutter when it takes more
  than **twice the session median frame time** (the CapFrameX-style
  rule: a single hitch that takes twice as long as a typical
  frame is felt as a hitch). The summary shows how many frames
  stuttered and what share of frames that was. The upgrade
  advisor flags a session when **5% or more** of its frames
  stuttered; sessions recorded before stutter rates existed
  fall back to the old rule (1% Low under 60% of the average
  FPS).

### How it works

FPS is captured with **PresentMon** (free, open source, MIT licence,
from Intel / GameTechDev), which traces the Windows events raised
every time an application presents a frame. Raven Monitor runs the
PresentMon console application for your chosen process and reads
its CSV output live — one row per frame, using the
`MsBetweenPresents` column (the time between one Present call and
the previous one) as the frame time. Dropped frames (rendered but
never displayed) and the first frame of a capture are skipped.

### Setting it up

**If you downloaded the zip, you are done** — it already contains
PresentMon 2.6.1 in `tools/PresentMon.exe` next to `RavenMonitor.exe`,
so just run Raven Monitor as administrator (step 3 below) and start
tracking. No separate PresentMon download is needed.

If you use the standalone exe or run from source, install PresentMon
yourself:

1. Download PresentMon from the
   [GameTechDev/PresentMon releases](https://github.com/GameTechDev/PresentMon/releases)
   (the console application, e.g. `PresentMon-2.6.1-x64.exe`).
   PresentMon is **not** downloaded by the app itself.
2. Put `PresentMon.exe` on your PATH, or in a `tools/` folder next
   to the app — next to `RavenMonitor.exe` if you use the exe, or
   `Raven-Monitor/tools/PresentMon.exe` when running from source.
3. Run Raven Monitor **as administrator**, or add your Windows
   user to the "Performance Log Users" group — PresentMon needs
   that access to trace frame events, and without it you will see
   an access-denied error.
4. In the app, type a process name in the "Game / process" field
   (e.g. `game.exe`), or click **Detect** to fill in the
   foreground window's process, or click **Browse...** to pick the
   game's `.exe` file (only its name is used, since PresentMon
   matches by process name), or click **Games** to pick from your
   installed Steam games — see "Steam library" below — then click
   **Start FPS tracking**. Click **Stop FPS tracking** (or close
   the game) to stop.

   **If a game is already running** when you open Raven Monitor, the
   app asks about 1.5 seconds after launch: "`<name>` is running —
   track it for this session?" Click **Yes** and tracking starts
   for that game (the session starts too, so its summary pops up
   when the game closes). Click **No** and nothing happens — you
   will not be asked again until you restart the app, and you can
   still type a name, use **Detect** or **Browse...** instead.

   The prompt is deliberately conservative, so it does not cry wolf:
   it only fires when the foreground window covers (nearly) the whole
   monitor it is on and its process is not a known non-game app
   (system shell, browsers, game launchers, chat apps, editors, or
   Raven Monitor itself — see `detect_running_game()` in `fps.py`).
   No game name is ever hardcoded. A windowed game does not cover
   the screen, so it is never offered — use **Detect** or
   **Browse...** for those. A fullscreen app that is not on the
   exclusion list can still trigger the prompt, which is why it asks
   instead of starting tracking on its own.

FPS tracking is Windows-only. On other systems, or without
PresentMon installed, all FPS cards show **N/A** and the rest of
the app works normally. On Linux the FPS cards, chart and tracking
row are removed from the app entirely (see "Download (Linux)") —
there is nothing to show N/A, and no FPS columns in the CSV log.

### Steam library

Clicking **Games** in the "Game / process" row lists the games
Steam has installed on your PC, alphabetically, with their
install size when Steam records it. Type in the search box to
filter the list. Choosing a game fills in the process to track;
if that game is running right now, the app offers to start
tracking it immediately.

How it finds your games — entirely on your own machine, with no
network access and no Steam login: Raven Monitor reads Steam's
own `libraryfolders.vdf` file to find all your library folders,
then each library's `appmanifest_<id>.acf` files for the game
name, app ID and install folder. Steam itself is found from its
usual install folders (and the Windows registry). The exe to
track is picked from the game's install folder with a simple
heuristic: an exe whose name matches the game or folder name
wins, a top-level exe beats a nested one, and the largest file
breaks ties — while uninstallers, setup tools, launchers, crash
handlers, redistributables and similar helpers are skipped, as
are the redistributable folders themselves. The pick is always
shown in the target field, so if it ever chooses wrong you can
correct it with Detect / Browse... or by typing a name.

Limits: only games Steam has installed are listed — games from
other launchers, and games Steam has not finished downloading,
do not appear. A game whose install folder holds no plausible
exe cannot be picked (the app says so instead of guessing). The
picker is Windows-only, like FPS tracking itself: on Linux there
is no Games button, since there is nothing to track.

If a game is already running when you open Raven Monitor, the
launch prompt shows its proper Steam name ("Elden Ring") instead
of the raw exe name, when the running exe matches a game in
your Steam library.

### Limitations

- Some games and anti-cheat systems block ETW frame capture, or
  run in a mode PresentMon cannot see — those games will show
  **N/A** or no frames. This is a capture limit, not a bug.
- FPS numbers depend on the game, its settings, resolution and
  what is happening on screen; they are a measurement of that
  session, not a benchmark score.
- 1% Low is computed over the current tracking session only.
  Stopping and restarting tracking starts a new session.
- PresentMon captures one target process at a time. To track a
  different game, stop tracking and start it again with the new
  process name.

## Session summaries & upgrade advisor

### Session summaries

A session is one stretch of play. On Windows it starts
automatically when you start FPS tracking and ends when you stop
tracking or the game closes — the summary pops up by itself. On
any platform (including Linux, which has no FPS tracking) you can
also start and end one by hand with the **Start session** /
**End session** button in the controls bar.

The summary shows:

| Row | Meaning |
|---|---|
| Average FPS / 1% Low FPS / 0.1% Low FPS | Windows only, from the tracked game. On Linux these rows are omitted, not shown as N/A. |
| Avg frame time / Median / p95 / p99 | Windows only. How long frames took on average, typically, and in the slow tail. |
| Stutter | Windows only. How many frames took more than twice the median frame time, and what share of frames that was. |
| Avg / Peak GPU temp, Avg / Peak CPU temp | Session averages and worst moments. |
| Avg GPU usage, Avg CPU usage | How hard each part worked across the session. |
| Peak RAM usage | The highest RAM use reached. |
| Alerts | How many alert rules fired during the session (only shown when at least one fired). |

### Sharing and comparing sessions

**Share:** from a session summary, click **Share** to save a
dark-themed session card image (PNG, in the app's own look) to
wherever you choose, and copy a plain-text version to the
clipboard for pasting into Discord or any chat. You can also
share from the **Sessions** window by selecting one session.

**Compare:** in the **Sessions** window, select exactly two
sessions (Ctrl+click) and click **Compare**. They appear side by
side — older vs newer — with the difference for each metric and
a colour showing whether the newer session is better (green) or
worse (red). For temperatures and frame times, lower is better;
for FPS, higher is better. A metric one session has and the
other does not shows as "only in A" / "only in B", never as zero.

**Past sessions:** click **Sessions** in the controls bar to see
finished sessions (newest first) and open any of them again, with
its summary and recommendations. Sessions are saved to
`sessions.json` next to the app (the last 20 are kept), alongside
`config.json` — it is your data, git-ignored, and deleting it
simply clears the history. Closing the app mid-session still saves
that session, without a popup on the way out.

### Upgrade advisor

Every finished session is checked for sustained problems — not
one-off spikes. A three-second jump to 83 °C or one busy second at
100% CPU means nothing, so the advisor only flags a condition that
held for a meaningful share of the session, and only when there is
enough data to judge (sessions under a minute get no
recommendations at all). Each finding is plain English, with what
to do about it:

| Finding | When it flags | Advice |
|---|---|---|
| GPU running hot | GPU at or above 80 °C for 25%+ of the session | More case airflow, a stronger GPU fan curve, check dust filters. |
| CPU running hot | CPU at or above 85 °C for 25%+ of the session | Check cooler mounting / thermal paste, stronger CPU fan curve. |
| CPU is holding the GPU back | CPU at 95%+ for 50%+ of the session while the GPU averaged under 70% | A faster CPU would help; a better graphics card mostly would not. |
| GPU is the limit | GPU at 95%+ for 50%+ of the session and average FPS under 60 | Lower settings now; a graphics card upgrade is the long-term fix. |
| RAM is nearly full | RAM at 90%+ for 25%+ of the session | Adding more RAM would help. |
| Stuttering | 5%+ of frames took over twice the median frame time (older sessions: 1% Low FPS under 60% of the average FPS) | Lower the most demanding settings, close background apps. |
| Below 60 FPS on average | Average FPS under 60, without the GPU being pinned | Lower settings or try upscaling (DLSS / FSR) before buying anything. |

A sensor that reads **N/A** is never used to recommend anything —
if the GPU temperature is unknown, the "GPU running hot" rule
simply does not fire. On Linux the FPS rules cannot fire (no FPS
data), but the temperature, bottleneck and RAM rules still work.
All thresholds are named constants at the top of
`raven_monitor/advisor.py`, so they are easy to tune.

## What works where

| Feature | Windows | Linux |
|---|---:|---:|
| CPU / RAM / disk / network / uptime | Yes | Yes |
| Per-core CPU usage | Yes | Yes |
| Per-core CPU temperatures | Yes, with LibreHardwareMonitor | Intel `coretemp` only; AMD has no per-core sensor (package temp only) |
| GPU hotspot | Yes, with LibreHardwareMonitor (NVIDIA: **N/A** — `nvidia-smi` has no hotspot field) | AMD only (`amd-smi` / `rocm-smi` junction); NVIDIA and Intel: **N/A** |
| Min / average / max per sensor (Sensor details) | Yes | Yes |
| In-game overlay | Yes — hardware + FPS boxes; global shortcut Ctrl+Alt+O | Yes — hardware boxes only, no FPS; no global shortcut (use the **Overlay** button) |
| Mini Mode | Yes — hardware + FPS cells; global shortcut Ctrl+Alt+M | Yes — hardware cells only, no FPS; no global shortcut (use the **Mini Mode** button) |
| Top processes | Yes | Yes |
| GPU (NVIDIA, via `nvidia-smi`) | Yes | Yes, if `nvidia-smi` is installed |
| GPU (AMD, via `amd-smi` / `rocm-smi`) | Via LibreHardwareMonitor (see above) | Yes, if `amd-smi` / `rocm-smi` is installed |
| GPU (Intel Arc, via `xpu-smi`) | Yes, if `xpu-smi` is installed, else LibreHardwareMonitor | Yes, if `xpu-smi` is installed |
| GPU name / VRAM only (no tool) | Yes (`Win32_VideoController`) | No — needs a vendor tool |
| CPU temperature | With LibreHardwareMonitor (see above) | Where the kernel exposes a sensor |
| FPS tracking | Yes, with PresentMon (see above) | No — not included in the Linux build; no FPS cards, chart or tracking row |
| Steam game picker | Yes | No — hidden with the FPS row; sessions are labelled by hand instead |
| Session summaries | Yes — automatic with FPS tracking, or by hand | Yes — by hand with **Start session**; hardware stats only, no FPS rows |
| Upgrade advisor | Yes | Yes — hardware rules only (no FPS rules without FPS data) |
| Chart time windows (1 / 5 / 30 min) | Yes | Yes |
| Alert rules | Yes | Yes, wherever a temperature sensor is available |
| Minimise to tray | Yes, with the optional `pystray` package | With `pystray` and a system tray; otherwise the option is off and closing quits normally |
| Share session card / compare sessions | Yes | Yes |
| Settings window | Yes (game prompt setting is Windows-only) | Yes (no game prompt setting — no FPS tracking) |
| Motherboard name | Yes (WMI) | Best effort from DMI |
| GUI | Yes | Yes, with a display and Tk |

## Project layout

```text
Raven-Monitor/
├── main.py                    # Entry point: python main.py
├── build.bat                  # Double-click on Windows to build dist\RavenMonitor.exe
├── RavenMonitor.spec          # PyInstaller spec for the one-file Windows exe
├── RavenMonitor-linux.spec    # PyInstaller spec for the one-file Linux binary
├── .github/workflows/
│   ├── build-windows.yml      # Builds the Windows exe + zip on GitHub Actions
│   └── build-linux.yml        # Builds the Linux binary + tar.gz on GitHub Actions
├── config.json                # Your saved view choices (created on first change, git-ignored)
├── sessions.json              # Finished gaming sessions for the history view (git-ignored)
├── raven_monitor/
│   ├── __init__.py
│   ├── collector.py           # All sensor reading (psutil, vendor GPU tools, WMI)
│   ├── overlay.py             # In-game overlay: draggable metric boxes, layout save/load
│   ├── minimode.py            # Mini Mode: compact always-on-top strip, metrics / position / opacity
│   ├── hotkey.py              # Global shortcuts (Win32 RegisterHotKey, Windows only)
│   ├── processes.py           # Top processes: cached, throttled listing (psutil only)
│   ├── fps.py                 # FPS tracking via PresentMon (Windows)
│   ├── steam.py               # Steam library detection: VDF parsing, installed games, exe picking
│   ├── session.py             # Gaming session recording, summaries, sessions.json history
│   ├── advisor.py             # Upgrade advisor: sustained-problem rules over a session
│   ├── alerts.py              # Live temperature alerts: sustained-heat timing, re-arming
│   ├── compare.py             # Comparing two sessions side by side
│   ├── share.py               # Shareable session report: text version + PIL card image
│   ├── tray.py                # Minimise to tray (optional pystray backend)
│   ├── paths.py               # Project-root resolution (exe folder when frozen)
│   ├── settings.py            # Visibility toggles + feature settings: defaults, load/save config.json
│   └── app.py                 # tkinter + matplotlib UI, charts, controls, Customise view, Settings, overlay / processes / sensor-details windows
├── requirements.txt
├── README.md
├── THIRD-PARTY-NOTICES.txt  # PresentMon MIT licence (bundled in the zip)
├── LICENSE
└── logs/                      # CSV logs go here (git-ignored)
```

## Making a release (for the maintainer)

Releases are built automatically by GitHub Actions — no Windows
machine needed. To publish one:

```powershell
git tag v1.3.0
git push origin v1.3.0
```

Pushing a tag matching `v*.*.*` triggers both the Windows build
and the Linux build; a few minutes later a release called `v1.3.0`
appears on the
[Releases page](https://github.com/raven93939/Raven-Monitor/releases)
with `RavenMonitor.exe` and the `RavenMonitor-v1.3.0-windows.zip`
(bundled PresentMon) attached, plus the separate Linux download
`RavenMonitor-v1.3.0-linux.tar.gz` (a Linux binary, not a `.exe` —
no FPS tracking on Linux). You can also run either workflow
manually from the repo's **Actions** tab (Run workflow) — that
uploads the files as workflow artifacts without creating a release,
which is handy for testing the build.

## Troubleshooting

**`python` is not recognised** — reinstall Python from python.org and
tick *Add python.exe to PATH*, or use `py main.py` instead.

**GPU cards all show N/A** — check the vendor tool works in a
terminal: `nvidia-smi` for NVIDIA, `amd-smi metric` (or `rocm-smi`)
for AMD on Linux, `xpu-smi` for Intel. If the tool is missing,
install it with the driver / ROCm / Intel XPU Manager. On Windows,
AMD cards need LibreHardwareMonitor running (see "GPU support"
above); without a vendor tool or LibreHardwareMonitor, only the GPU
name and VRAM can be shown.

**FPS cards all show N/A** — FPS tracking needs Windows and
PresentMon. Check PresentMon is on PATH or in `tools/`, that you
ran Raven Monitor as administrator (or are in "Performance Log
Users"), and that the game process name is spelled correctly
(including `.exe`). Some games / anti-cheat systems block capture.
On Linux this does not apply: there are no FPS cards at all.

**CPU temperature shows N/A** — see "CPU temperature on Windows" above.
This is expected without LibreHardwareMonitor running.

**Charts are flat / empty** — wait a few seconds for history to build
up, and check the app is not paused. Missing sensors are left blank
rather than plotted as zero.

**My custom view reset itself** — your choices live in
`config.json` next to the app. If that file was deleted, moved
or edited into something invalid, the app falls back to showing
everything. Just open **Customise view** and set it up again.

**The overlay does not appear over my game** — the overlay is a
topmost window: it shows over borderless and windowed games, but
not over exclusive-fullscreen games. Switch the game to
borderless windowed mode (see "In-game overlay"). If the overlay
does not open at all, check Settings → Overlay is on.

**The overlay shortcut does nothing** — the shortcut is Windows
only; on Linux use the **Overlay** button. On Windows, check
Settings → Overlay: both the overlay and the shortcut need to be
on, and the status line says if your chosen key is already used
by another program — pick a different one from the list.

**GPU hotspot shows N/A** — `nvidia-smi` has no hotspot field,
so NVIDIA cards show **N/A** for the hotspot. AMD cards report
it from `amd-smi` / `rocm-smi` (Linux) or LibreHardwareMonitor
(Windows). See "How the sensors work".

**CPU core temp shows N/A** — per-core temperatures need Intel
`coretemp` on Linux or LibreHardwareMonitor on Windows. AMD on
Linux exposes only the package temperature, so per-core temps
show **N/A** there while the package temp still reads.

**`ModuleNotFoundError: psutil` / `matplotlib`** — make sure the virtual
environment is activated (`.venv\Scripts\activate`) before running
`pip install -r requirements.txt`.

## Changelog

### v2.2.0 — 2026-12-07

- **Benchmark mode:** one click in the sidebar (Tools →
  Benchmark) runs a ~60-second load — CPU single-core and
  all-cores, memory bandwidth, disk read/write — then scores
  this PC, with one overall score and a per-part breakdown.
  Temperatures, clocks and power are watched throughout, so
  throttling shows up in the result, and every run is saved
  for before-and-after comparisons (a CPU upgrade, a cooler
  change). The run happens in a background thread, so the
  window and the 1-second tick stay responsive, and Cancel
  stops it promptly. Scores only compare with other Raven
  Monitor runs on the same machine — not with other benchmark
  tools — and there is no 3D test: the GPU section reports
  temperature, clock and power instead.
- **Performance pass:** the tick is lighter — charts are only
  repainted while they are actually on screen (they sit below
  the fold at the default size, so most ticks skipped a ~9 ms
  repaint they could not show), and CPU temperatures are read
  in one sensor pass per tick instead of two. The fired-alert
  history is also pruned when a session ends, so it can no
  longer grow for the whole run. Same readings, same layout,
  just less work per second.
- **Lighter memory:** matplotlib is only loaded and the charts
  only built the first time you actually look at them — a run
  that stays on the Overview (or sits in the tray) now idles
  at ~49 MB instead of ~104 MB. The charts appear on first
  view exactly as before, with all the history collected since
  launch; that first look takes a moment longer while the
  charting library loads. Same readings, same layout, just
  less RAM while the charts are not on screen.

### v2.1.0 — 2026-12-07

- **Update checker:** when the app starts, it makes one
  anonymous request to GitHub to see if a newer version is
  out — if there is, a small note appears in the corner of
  the bottom bar ("v2.1.0 available"), and clicking it opens
  the releases page. It sends no data about you or your PC,
  never blocks startup (the check runs in a background
  thread), and stays silent when you are up to date or
  offline. Turn it off in Settings, or check on demand with
  the "Check for updates now" button there.

### v2.0.2 — 2026-12-07

- **Linux build runs on older systems again:** the Linux
  binary was built on the newest Ubuntu, so its bundled
  interface library needed glibc 2.42 and the app would not
  start on Ubuntu 24.04 or older — this affected v2.0.0 and
  v2.0.1 as well, not just one release. The Linux build is now
  made on Ubuntu 24.04, so it runs on systems with glibc 2.39
  or later (Ubuntu 24.04+, Fedora 40+, Debian 13+). The
  Windows build is unchanged.

### v2.0.1 — 2026-12-07

- **Settings dropdowns work again:** picking a theme (or a
  chart window, hotkey or Mini Mode corner) in Settings did
  nothing — every dropdown validated your pick against the
  wrong list, so it was silently rejected and the box snapped
  back to Graphite. The Mini Mode opacity box had the same
  fault. All of them now save and apply immediately; the
  theme repaints the whole window live, as it was meant to.
- **Six new themes:** Crimson (red), Rose (pink), Cyan,
  Lime, Magenta (pink-purple) and Nord (blue-grey with a
  frost-blue accent) join Graphite, Emerald, Sky, Violet and
  Amber — 11 in total, all in Settings under Colour theme.

### v2.0.0 — 2026-12-07

- **Graphite redesign:** a new default theme — black/grey
  gradient panels with a soft green accent — and a grouped
  layout replacing the old 15-card grid. CPU, GPU, Memory,
  System and FPS are now labelled groups with label-left /
  value-right rows and bars, and the charts are roomier. All
  the same readings, all the same controls; only the look
  changed. Emerald, Sky, Violet and Amber are still
  selectable in Settings, and work with the grouped layout.
- **Left navigation sidebar:** sections for Monitor
  (Overview, Charts, Top Processes), Tracking (Sessions, plus
  FPS Tracking and Steam Games on Windows only), Tools
  (Overlay, Mini Mode, Alerts, Customise view) and System
  (Settings, Collapse). Expanded at window widths of 1300 px
  and over, an icon rail at 1150–1299 px, hidden below
  1150 px. Collapse is session-only and is not saved.
- **Faster:** cold startup to a painted window is roughly a
  third quicker, and the 1-second tick is roughly a third
  cheaper. The chart code no longer rebuilds its gradient
  fills every tick (the same two fills are reused and only
  their vertices change — the picture is pixel-identical),
  the startup layout flurry no longer forces a full chart
  redraw per Configure event, and the app no longer imports
  pyplot or matplotlib's font manager at startup (the figure
  is built directly, and the Segoe UI check goes through
  tkinter's own font list). Same refresh rates, same
  readings, same features — nothing was removed to gain
  speed.
- **FPS tracking failures now say why (Bug A):** starting
  tracking used to stop instantly with a guessed "run as
  administrator", because PresentMon's real error (on
  stderr, which nobody read) was lost and the FPS cards hid
  the failure behind "Start FPS tracking". The app now
  drains PresentMon's stderr and quotes its actual first
  error line when tracking stops without a frame, checks
  before launching whether the process can use ETW at all
  (administrator, or a member of "Performance Log Users")
  and says plainly to run as administrator when it cannot,
  and shows the failure on the FPS cards themselves. The
  app still does not require administrator rights itself —
  that choice is left to the user.
- **CPU temperature failures now say why (Bug B):** the app
  used to say "Needs LibreHardwareMonitor running" for every
  failure, even when LibreHardwareMonitor WAS running. It
  now reports the stage it actually failed at — the `wmi`
  bridge missing, neither WMI namespace existing, a
  namespace with no sensors, or sensors with no CPU
  temperature — on the CPU temperature card and in the
  Sensor details window, which also shows the PowerShell
  check (`Get-CimInstance -Namespace
  root/LibreHardwareMonitor -ClassName Sensor`). The most
  common real cause is LibreHardwareMonitor running without
  elevation: its WMI provider then publishes no sensors, so
  it must be run as administrator and kept open (see below).
- **Mini Mode shortcut fixed:** the global Mini Mode hotkey
  (Ctrl+Alt+M by default) could never register on Windows —
  it was validated against the overlay's key list, which
  contains none of the Mini Mode keys. It is now validated
  against its own list.
- **Also fixed:** rebuilding the charts several times in a
  row could leave dead canvas widgets behind and crash on
  close ("can't delete Tcl command") — cancelling
  matplotlib's pending idle draw from the wrong widget
  deleted its callback command out from under it.

### v1.4.0 — 2026-12-06

- **Theme picker:** the emerald scheme is no longer the only
  look — Settings now has a "Colour theme" choice with four
  themes, and switching applies instantly everywhere (main
  window, overlay, Mini Mode, tray icon, share card, dialogs)
  with no restart, and is remembered. **Emerald** is the
  default green; **Sky** is the original sky-blue-on-slate
  scheme; **Violet** is purple on near-black; **Amber** is
  warm gold on charcoal. Every theme keeps readable contrast
  (checked by calculation and locked in by tests), and each
  one carries its own card group colours and chart colours.
  The Violet theme is the flat version of the purple mock-up
  shown earlier — tkinter frames cannot do a gradient
  background as a flat fill, so it ships as near-black
  instead of the black-to-grey gradient.
- **N/A explanations on cards:** when a card reads N/A it now
  says why, in small muted text under the value — for
  example CPU temp reads "Needs LibreHardwareMonitor
  running" on Windows (or "No CPU temperature sensor found"
  where there is no sensor at all), GPU hotspot reads "Not
  exposed by NVIDIA", FPS cards read "PresentMon not found",
  and per-core temps read "Not exposed on this setup" where
  the platform does not expose them. The reason is always the
  real one the app already knows — never guessed. Cards with
  a real value are unchanged, with no extra line at all, and
  a card with a note grows by exactly that one line so
  nothing is clipped at 1180x980, 1280x800 or 1024x768.
- **Auto-start on PC launch:** a new "Start Raven Monitor
  when my PC starts" checkbox in Settings. On Windows it
  adds an entry to your own startup list (HKCU Run key, no
  admin needed, pointing at the installed exe); on Linux it
  writes `~/.config/autostart/raven-monitor.desktop`.
  Unchecking removes it again, and toggling repeatedly never
  creates duplicates. The checkbox always shows the truth —
  if the entry was removed outside the app, it shows off.
  The Linux path is fully tested; the Windows registry path
  is implemented the standard way but has not been tested on
  a real Windows machine yet.
- **Mini Mode, improved:** the strip is now more like the
  Nvidia Overlay / Razer Cortex strip it was modelled on.
  FPS is the hero — first, wider and in a much larger font,
  with the other metrics smaller and dimmer beside it — the
  strip is shorter (48 px) with less padding and thin
  dividers between metrics. Settings now offers corner-snap
  presets (top-left, top-right, bottom-left, bottom-right)
  alongside free dragging — dragging the strip yourself
  switches it back to "Where I dragged it". There is also an
  optional click-through mode on Windows (the strip stops
  catching mouse clicks, so it never gets in the way of the
  game; off by default) and an option to show Mini Mode
  automatically when FPS tracking starts and hide it again
  when tracking stops (off by default). Everything Mini Mode
  already had is kept: metric picker, remembered position,
  opacity, hotkey, and independence from the full overlay.
- **Visual refresh — emerald colour scheme:** the whole app has
  had a polish pass, same layout, same controls, just a more
  modern look — and a new colour scheme. The palette is now
  three depths of dark green-tinted charcoal — background,
  panel, card — with an emerald accent, so the window reads
  with a clear hierarchy instead of one flat dark surface;
  borders are softer, the title is a touch larger, and every
  section is aligned to the same 16 px edge. Cards are evenly
  padded inside, and the charts are cleaner: softer
  gridlines, only the left and bottom frame lines, softer
  gradient fills, and chart text in Segoe UI where the font
  exists (Windows) so it matches the rest of the app. The
  chart colours were reworked to match: CPU in emerald, GPU in
  teal, FPS in bright green, temps in red / amber / orange, RAM
  in purple, frame time in fuchsia — every metric still clearly
  distinguishable. The cards are colour-coded by group too (see
  below). Primary
  buttons carry the emerald fill with dark text, which reads
  far better than white on emerald. The overlay boxes, Mini
  Mode strip, shareable session card and tray icon all use the
  same new colours, so everything matches. Rounded corners
  were tried and left out: tkinter frames are rectangles, and
  faking rounded cards would have made the hover effect and
  the card layout fragile for no real gain. A new test suite
  (tests/test_theme.py, 66 checks) locks the palette, fonts,
  contrast and chart styling in. The main README screenshot
  was retaken for this release in the new format.
- **Uniform card grid and colour-coding:** the stat cards were
  uneven — rows of 4, 4, 4 and 3, so Disk and Network were a
  third of the window wide, and the FPS row was five narrower
  cards — and their colour-coding was a small segment that was
  easy to miss. All 15 non-FPS cards now sit on one 4-column
  grid, so every box is the same size, and the five FPS cards
  sit in their own row below, the same height and a bit
  narrower. Each card's group is now obvious: a coloured strip
  down its left edge and its label tinted in the same colour —
  CPU cards emerald, GPU cards teal, system cards (RAM, disk,
  network) purple, FPS cards green — with temperatures keeping
  their red / amber / orange warning colours, so a hot sensor
  still looks hot. The overlay boxes and Mini Mode cells use
  the same colours, so a metric shows the same colour
  everywhere. Nothing was removed, hidden, reordered or
  renamed — same cards, same labels, same order — and the
  longest values still fit inside their cards at 1024x768. The
  cards keep the compact sizing from the earlier polish pass in
  this release (shorter cards, tighter padding, 14 pt values,
  8 px gaps). Two
  honest notes: 15 cards do not fill a 4x4 grid, so the last
  cell (bottom-right) stays empty; and a 5-column grid for all
  20 cards was ruled out first, because the longest values
  need ~223 px of card and a 5-column card at 1024x768 is only
  ~187 px wide — values would have had to shrink or lose half
  their meaning. A new test suite (tests/test_cards_layout.py,
  25 checks) locks the uniform grid and the colour-coding in,
  including a no-clipping check at 1180x980, 1280x800 and
  1024x768, and a regression check that the grid always sits
  above the charts.
- **Mini Mode:** a compact always-on-top strip in the style of
  the Nvidia Overlay or Razer Cortex strip — one row of live
  readings (FPS and frame time on Windows; GPU temp, CPU temp,
  GPU / CPU usage, RAM and GPU clock on both platforms) that
  sits in a corner of the screen while you play. It is
  deliberately simpler than the full overlay: no boxes to add
  or drag around inside a window, just the essentials at a
  glance. Open it with the new **Mini Mode** button in the
  tools bar or with the shortcut **Ctrl+Alt+M** by default
  (Windows only; change the key or turn the shortcut off in
  Settings → Mini Mode). Drag the strip anywhere and its
  position is saved; pick which metrics it shows from
  **Mini Mode metrics…** in Settings; set how see-through it
  is from 70% to 100% opacity. The overlay and Mini Mode are
  independent — either, both or neither can be open — and
  their shortcuts never interfere (separate keys, separate
  hotkeys). The same honest limitation as the overlay applies:
  the strip shows over borderless and windowed games but
  cannot draw over exclusive-fullscreen games, so switch the
  game to borderless windowed mode. A new test suite
  (tests/test_minimode.py, 93 checks) covers the strip's
  metrics, position, opacity, hotkeys and settings round-trip,
  including its window under Xvfb.

Also in this release — the button restyle built as v1.3.3,
never released separately:

- **Restyled the bottom control bars:** the buttons at the
  bottom of the window (Refresh / Pause / Clear history / Start
  session / Sessions / Settings, Overlay / Processes / Sensor
  details, and Detect / Browse... / Games / Start FPS tracking)
  used to be plain flat boxes in the platform default font,
  with three different paddings and uneven gaps between them,
  so they read as a row of mismatched text boxes. They are now
  one consistent set: the same font and padding on every button
  (so every button is the same height), a 1 px border, a hover
  state, and a clear hierarchy — Pause and Start FPS tracking
  carry the emerald accent, the rest stay neutral — with a
  hairline divider separating the bars from the charts above.
  The refresh interval is now a matching dropdown button, the
  game/process field has a bordered focus ring, and the LIVE
  status sits in a pill the same height as the buttons. Nothing
  moved, nothing was renamed, and every button does exactly
  what it did before. A new test suite (tests/test_controls.py,
  102 checks) covers the bars at 1180×980, 1280×800 and
  1024×768, including hover, disabled and clicked states.

### v1.3.2 — 2026-12-06

- **Fixed dialog windows cutting off their buttons:** Settings,
  the session summary, Compare sessions, Sensor details, Alert
  rules and the rule editor are all fixed-size windows, and when
  their content was taller than the window — Settings on its
  own, a session summary with three or more upgrade
  recommendations, Sensor details on a 16-core CPU, Alert rules
  with seven or more rules, the rule editor with four
  conditions — the buttons at the bottom were squeezed to
  nothing and the content below the fold could not be reached at
  all. The content now scrolls with a scrollbar and the mouse
  wheel, and the buttons stay pinned to the bottom of the
  window, so everything is reachable.
- **Fixed the 0.1% Low FPS card having no Customise toggle:**
  the card was built and shown on Windows but was missing from
  the list of toggleable cards, so it could never be hidden from
  Customise view. It now has a checkbox like every other card.
- **Fixed a corrupted sessions history crashing the app:**
  if `sessions.json` held values of the wrong type — a
  hand-edited file, or one half-written when the app was
  closed — opening Sessions, comparing two sessions, showing a
  summary or sharing it could crash. Wrong-typed values are now
  treated as missing, so the worst a bad file does is show an
  empty session.
- **Fixed a missing sensor reading stopping all updates:**
  if a CPU temperature sensor reported no reading, the whole
  update tick crashed and the app showed "Sensor error" and
  never updated again. A missing reading is now skipped and
  shown as N/A, like any other unreadable sensor.
- **Fixed the overlay failing to open with a bad saved
  position:** a hand-edited overlay geometry in `config.json`
  (anything that was not a size and position, or a size smaller
  than 200×120 or larger than 3840×2160) made the overlay
  window fail to open at all. Bad geometries now fall back to
  the default, and a valid size on a second monitor is kept.
- **Fixed changing the overlay shortcut failing:** changing
  the shortcut in Settings stopped the old hotkey and started
  the new one straight away, but the old one was still being
  unregistered in the background, so the new one could fail
  with "already used by another program". Stopping the hotkey
  now waits until it has fully unregistered before starting
  the new one.
- **Cleaned up:** removed six unused imports, and corrected a
  stale comment that still claimed Customise-view switches leak
  memory (that leak was fixed in v1.3.1).

### v1.3.1 — 2026-12-06

- **Fixed the chart-toggle memory leak:** showing or hiding a
  chart in Customise view used to leak about 13 MB per toggle,
  with no plateau — ten toggles more than doubled the app's
  memory (about 100 MB to about 230 MB). The chart area is
  rebuilt on every toggle, and destroying the old chart widget
  and closing its figure did not free everything the old chart
  held: matplotlib keeps each discarded chart canvas alive
  through a handler on the main window, and through it the
  chart's Tk picture, its figure and its drawing buffer were
  all kept forever. The rebuild now explicitly deletes the old
  chart's picture from Tk and drops the canvas's references to
  its figure and drawing buffer, so all of it is freed. Measured
  under Xvfb: memory now rises to about 116 MB over the first
  couple of toggles (one-off warm-up) and then stays flat —
  exactly the same after 20 toggles — and the Tk image count
  never grows. Normal use was never affected (the per-second
  tick only repaints the charts, it never rebuilds them), and
  restarting the app always cleared the leak; now there is
  nothing to clear. A regression test in `tests/test_charts.py`
  rebuilds the charts five times and checks no Tk image is
  added and the disposed canvas holds nothing.

### v1.3.0 — 2026-12-06

- **Frame-time depth:** a new **Frame time** chart next to the
  FPS chart plots each frame's time in ms, so stutters show up as
  spikes (Windows only — on Linux the chart does not appear at
  all, like the FPS chart). A new **0.1% Low FPS** card sits next
  to Average and 1% Low on the FPS row and in the session summary:
  the FPS during the worst 0.1% of frames, needing at least 1,000
  frames (0.1% of 1,000 is one frame — with fewer there is not
  even one frame in the tail to measure), otherwise **N/A**. The
  session summary also shows median, p95 and p99 frame time, and
  **stutter analysis**: a frame counts as a stutter when it takes
  more than twice the session median frame time (the CapFrameX-style
  rule), with the count and the share of frames that stuttered.
  The upgrade advisor flags a session when 5%+ of its frames
  stuttered; sessions recorded before stutter rates existed fall
  back to the old rule (1% Low under 60% of the average FPS).
  The frame store stays capped at 10,000 frames, exactly as
  before. Comparing two sessions now includes 0.1% Low, p99 frame
  time and stuttered frames, and the shareable session report
  includes them too.
- **Richer alerts — alert rules:** the old GPU / CPU temperature
  alerts are now rules you can build yourself. Each rule is a
  plain-English sentence of one or more conditions (a sensor,
  "above" or "below", and a threshold) joined by **all** or
  **any** — for example "Alert when GPU temp is above 80 °C and
  GPU usage is above 90%". Conditions can watch GPU / CPU / GPU
  hotspot temperatures, GPU / CPU / RAM usage, FPS and frame time
  (up to four per rule). Rules live in **Alert rules…** from
  Settings → Alerts, with add / edit / enable / disable / delete
  and a live plain-English preview, and are saved to
  `config.json`. The two built-in rules are the old alerts,
  unchanged (GPU too hot at 85 °C, CPU too hot at 90 °C), and an
  old config's alert temperatures are carried into them on
  upgrade. A rule's conditions still have to hold for 10 seconds
  before firing, and a missing (**N/A**) sensor can never alert.
- **Latching alerts:** a rule that fires now stays active — banner
  up, marked as waiting for you — until you press **Resume
  normal**. It does not clear itself the moment a temperature
  dips for a second, and dismissing the banner never clears a
  latched rule. After resuming, a rule whose readings are still
  past the line needs another full 10 seconds before it can fire
  again. A rule can be set to not latch instead, which keeps the
  old behaviour: it fires once, re-arms when its readings drop
  back, and its banner hides itself. The banner names the rule
  and the readings that tripped it, with each threshold beside
  its value ("GPU too hot — GPU temp is 87 °C (above 85 °C)").
  A rule can also show a tray notification when it fires (needs
  the tray icon running).
- **Chart time windows:** Settings → Chart time window offers
  the last minute (the default, unchanged), 5 minutes or
  30 minutes. Longer windows are downsampled for display (at
  most 300 points per line; the frame-time chart keeps each
  bucket's maximum so a stutter spike is never thinned away),
  and history is hard-bounded to the longest window — a full
  30-minute history costs about 0.1 MB, and drawing it a few MB
  while it is on screen. Switching windows no longer rebuilds
  the chart figure, so it costs almost nothing.
- **Chart grid fix:** with the FPS and frame-time charts, Windows
  now shows 8 charts in two rows of four. The grid previously
  topped out at six cells (two rows of three), which could
  silently drop the last charts when all of them were visible.

Also in this release:

- **In-game overlay:** a new **Overlay** button opens a small
  always-on-top window with draggable metric boxes (FPS, average
  FPS and frame time on Windows; GPU temp, CPU temp, GPU / CPU
  usage, RAM, GPU / CPU clock, GPU power and GPU fan on both
  platforms). Add boxes from the **+ Add** picker, drag any box
  by its title bar to anywhere in the window, drag the header
  to move the window, resize with the ◢ grip — and the layout
  (boxes, positions, window size and position) is saved to
  `config.json` and restored. A global shortcut,
  **Ctrl+Alt+O** by default, opens and closes the overlay at any
  time (Windows only, via Win32 `RegisterHotKey` — no new
  dependency; change the key or turn it off in Settings →
  Overlay). The shortcut never crashes the app if it cannot be
  registered — the reason goes in the status line and the button
  keeps working. On Linux there is no global shortcut, so the
  button is the way in, and the overlay shows hardware boxes
  only. Honest limitation, stated in the app and the README: the
  overlay is a topmost window, so it shows over borderless and
  windowed games but **cannot** draw over exclusive-fullscreen
  games (that needs a graphics-API hook, which also risks
  anti-cheat blocks) — switch the game to borderless windowed
  and it appears.
- **Top processes:** a new **Processes** button opens a Task
  Manager-style list of the hungriest processes by CPU or
  memory (click a column heading to sort), refreshing every 5
  seconds from a cached listing — enumerating processes every
  second would be far too expensive. The first pass may show
  0.0% CPU (the reading needs a previous check to measure
  against); the next refresh shows real numbers. `psutil` only,
  no new dependency.
- **Deeper sensors:** per-core CPU usage (average and busiest
  core on a new **CPU cores** card) and per-core temperatures
  (hottest core on a new **CPU core temp** card, every core in
  **Sensor details**) where the platform exposes them — Intel
  `coretemp` on Linux, LibreHardwareMonitor on Windows; AMD on
  Linux has no per-core temperature sensor, so it shows **N/A**
  there. GPU hotspot / junction temperature on a new
  **GPU hotspot** card and chart — from `amd-smi` / `rocm-smi`
  on Linux and LibreHardwareMonitor on Windows; `nvidia-smi`
  has no hotspot field, so NVIDIA shows **N/A** for it, and
  the README says why. **Sensor details** (new button) shows
  minimum / average / maximum per sensor since the app started
  (or since **Clear history**) plus every core's usage and
  temperature, live. Every new sensor follows the same **N/A**
  discipline as the rest of the app — no sensor, no number —
  and the new cards and chart respect the Customise view
  toggles. SSD health was investigated and deliberately left
  out (no dependency-free, safe cross-platform SMART read —
  `psutil` has none and `smartctl` is an optional external tool
  needing admin / root); the README explains why instead of
  faking a value.
- Steam library detection: a new **Games** button in the "Game /
  process" row lists the games Steam has installed on your PC,
  alphabetically with install sizes, and searchable. Choosing a
  game fills in the process to track — and if that game is
  running, the app offers to start tracking it right away. Games
  are found entirely on your own machine, with no network access
  and no Steam login: Steam's `libraryfolders.vdf` gives the
  library folders and each library's `appmanifest_<id>.acf`
  files give the game name, app ID and install folder (both
  parsed with a small VDF parser in the new
  `raven_monitor/steam.py`, no new dependencies). The exe to
  track is picked from the game's folder — name match wins,
  top-level beats nested, largest breaks ties — while
  uninstallers, setup tools, launchers, crash handlers and
  redistributables are skipped. If Steam is not installed, or
  no games are found, the picker says so plainly and Detect /
  Browse / typing a name keep working. The launch-time "Game
  detected?" prompt now shows a Steam game's proper name
  ("Elden Ring") instead of its exe name when the running game
  matches your library. The picker is Windows-only, like FPS
  tracking itself: on Linux there is no Games button, and a
  hand-started session is still just labelled by hand.

### v1.1.0 — 2026-12-06

- Performance / optimisation pass: no features changed, no defaults
  changed, no text changed — the app is just lighter and faster.
  Chart redraws now reuse the background and only repaint the lines
  and fills (blitting) instead of re-rendering every axis, grid
  line and tick label each second; a full redraw happens only when
  a chart is rebuilt, the window is resized, or an axis limit
  really moves. Card labels are only re-set when their text
  actually changes. The collector caches slow-changing values
  (e.g. boot time) instead of re-reading them every tick, and the
  session recorder stores its per-second values in compact C
  arrays instead of Python float objects. Measured on Linux under
  Xvfb (real app, 75 s): a whole tick averages ~22 ms (before, a
  tick did ~11 ms of work plus a ~160 ms full chart redraw each
  second), chart repaints average ~14–25 ms with only 5 full
  redraws in 75 s (all at startup), card updates average 0.27 ms
  (was 1.33 ms), and a 3-hour session's recorder storage is
  ~0.4 MB (was ~1.7 MB as plain lists). Memory settles at ~102 MB
  (was ~100 MB — the cached chart background costs ~2.6 MB) and
  stays flat (+0.1 MB over 65 s). Startup to first tick is ~0.7 s
  (was ~0.6 s, within run variance). Windows numbers will differ
  slightly (real GPU tools and PresentMon), but the same paths run
  there. Includes everything below, which was built for v1.0.3
  and is released here as v1.1.0 instead.
- Session summaries: when a tracked game ends (or you end a session
  by hand with the new **Start session** / **End session** button),
  a summary pops up with play time, average FPS, 1% Low FPS,
  average frame time, average and peak GPU / CPU temperatures,
  GPU / CPU usage and peak RAM usage. Finished sessions are saved
  to `sessions.json` (last 20) and can be revisited from the
  **Sessions** button. On Linux the summary works for hardware
  stats, with no FPS rows at all.
- Upgrade advisor: each finished session is checked for sustained
  problems — a GPU or CPU running hot, a CPU bottleneck, a maxed-out
  GPU, nearly-full RAM, stuttering or below-60 FPS — and each
  finding comes with a plain-English recommendation. Only
  conditions that hold for a meaningful share of the session flag
  anything, so one-off spikes are ignored, and a sensor reading
  N/A is never used to recommend anything. All thresholds are named
  constants at the top of `raven_monitor/advisor.py`.
- Game prompt: shortly after the app opens on Windows, if a game
  looks like it is already running (fullscreen foreground window,
  not a browser, launcher or chat app), Raven Monitor asks whether
  to track it — Yes starts tracking, No leaves you to type a name,
  use Detect or the new **Browse...** button to pick the game's
  exe. Only asked once per launch. Windowed games are never
  offered; use Detect or Browse for those.
- Temperature alerts: while you play, a red banner warns you when
  the GPU (default 85 °C) or CPU (default 90 °C) stays too hot for
  10 seconds — a one-second spike does nothing, and a sensor must
  drop back below its level before it can alert again, so there is
  no spam. Alerts fired during a session are counted in its
  summary. Thresholds and the on/off switch are in Settings.
- Minimise to tray: with the option on in Settings, closing the
  window hides Raven Monitor in the system tray (Show / Quit menu)
  instead of quitting, so monitoring continues while you play. It
  needs the optional `pystray` package; without it the option is
  greyed out, closing quits normally, and nothing breaks. If the
  tray icon cannot be created, the app minimises to the taskbar
  instead, and closing again quits for real.
- Shareable session reports: any session summary (or one selected
  session in **Sessions**) can be shared — a dark-themed PNG card
  saved wherever you choose, plus a plain-text version copied to
  the clipboard for Discord or chat.
- Compare sessions: in **Sessions**, select two sessions and click
  **Compare** to see them side by side with the differences
  highlighted (green is better for the newer session, red is
  worse). A metric missing from one session shows as "only in A" /
  "only in B", never as zero.
- Settings window: a **Settings** button in the controls bar opens
  one window to turn features on or off, each with a plain-English
  explanation of what it does. Settings live in `config.json`
  alongside the view choices; old config files without a settings
  section load fine, with every feature at its default. Defaults:
  alerts, game prompt, session recording, summaries and advisor
  on; minimise to tray off. The game prompt setting is Windows
  only and does not appear on Linux.

### v1.0.2 — 2026-12-06

- Layout fix (from v1.0.1, first released here): the main content
  now scrolls, the chart height is capped, and the Refresh / Pause /
  FPS tracking rows are pinned to the bottom, so nothing is clipped
  at the default 1180×980 window or in smaller windows. Long
  system-overview lines now wrap instead of running off the edge.
- Linux support: a separate Linux download
  (`RavenMonitor-v1.0.2-linux.tar.gz`, built by a new
  `build-linux.yml` workflow) containing a one-file Linux binary —
  not a `.exe`. Extract and run `./RavenMonitor`; no install, no
  Python, no PresentMon needed. FPS tracking is Windows-only, so
  the Linux build has no FPS cards, no FPS chart, no FPS tracking
  row and no FPS toggles, and its CSV logs have no FPS columns.
  Everything else works the same on Linux. Windows behaviour is
  unchanged.
- Download: the release now includes a zip
  (`RavenMonitor-v1.0.2-windows.zip`) with PresentMon 2.6.1 bundled
  in `tools/` next to `RavenMonitor.exe`, so FPS tracking works out
  of the box after extracting — no separate PresentMon download.
  The standalone `RavenMonitor.exe` is still attached to the
  release for anyone who already has PresentMon. Running Raven
  Monitor as administrator (or "Performance Log Users") is still
  required for FPS tracking. See
  [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt) for the
  PresentMon MIT licence.

### v1.0.1 — Fixed

- Layout: the main content now scrolls, the chart height is capped,
  and the Refresh / Pause / FPS tracking rows are pinned to the
  bottom, so nothing is clipped at the default 1180×980 window or
  in smaller windows. Long system-overview lines now wrap instead
  of running off the edge.

## Known limitations (v1)

- AMD on Windows has no `amd-smi` in the standard driver, so live
  AMD stats there come from LibreHardwareMonitor and are best-effort.
- Intel Arc utilisation, clock and fan can read **N/A** from
  `xpu-smi` on some drivers — a telemetry limit, not a bug.
- CPU temperature on Windows needs LibreHardwareMonitor running.
- FPS tracking is Windows-only and needs PresentMon — included in
  the zip download, or installed separately for the standalone exe;
  some games / anti-cheat systems block frame capture. The Linux
  build has no FPS features at all (no MangoHud replacement).
- No live alerts during a session beyond the temperature banner —
  the upgrade advisor in v1.1.0 gives recommendations after a
  session, rather than alerting live, and the temperature alerts
  warn about heat only, not about usage or FPS.
- Fan speed and power come from the vendor GPU tool (or
  LibreHardwareMonitor), so they are GPU-only.
  CPU fan speed is not reported in v1.
- The overlay is a topmost window, not a graphics-API hook: it
  shows over borderless / windowed games, not over
  exclusive-fullscreen games (see "In-game overlay").
- SSD health is not reported (see "How the sensors work" for why).

## Licence

MIT — see [LICENSE](LICENSE).
