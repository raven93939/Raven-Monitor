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
modern look: softer layered panels, a blue-to-sky gradient accent,
and gradient-style fills under the charts.

## Download (Windows)

**No Python needed — just download and double-click:**

1. Go to the [Releases page](https://github.com/raven93939/Raven-Monitor/releases)
   and download `RavenMonitor-v1.0.2-windows.zip` (or the latest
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
   and download `RavenMonitor-v1.0.2-linux.tar.gz` (or the latest
   `RavenMonitor-v*-linux.tar.gz`) from the latest release.
2. Extract it anywhere, then run `./RavenMonitor` from a terminal
   (or double-click it in your file manager, if your desktop
   supports that). No install, no Python, no PresentMon needed.

```bash
tar -xzf RavenMonitor-v1.0.2-linux.tar.gz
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
- **Live cards** — CPU usage, CPU temperature, CPU clock, RAM used,
  GPU usage, GPU temperature, GPU VRAM, GPU clock, GPU power, GPU fan
  speed, disk read / write and network down / up.
- **Live graphs** — scrolling 60-second line charts for CPU usage,
  CPU temperature, GPU usage, GPU temperature and RAM usage (plus
  FPS on Windows), updating every second.
- **FPS tracking (Windows only)** — Current, Average and 1% Low FPS plus frame time
  for any game, captured with PresentMon on Windows (see
  "FPS tracking" below). Shows **N/A** when PresentMon is not
  installed or no game is being tracked. The Linux build has no
  FPS features at all — see "Download (Linux)".
- **Customise what you see** — show or hide any card, chart or the
  system overview, so the window only shows what you care about
  (see "Customise what you see" below).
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
   live card (CPU usage, CPU temp, CPU clock, RAM, GPU usage,
   GPU temp, GPU VRAM, GPU clock, GPU power, GPU fan, disk,
   network — plus FPS now, Average FPS, 1% Low FPS and Frame time
   on Windows only) and for every chart (CPU usage, CPU temperature,
   GPU usage, GPU temperature, RAM usage — plus FPS on Windows only).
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

## How the sensors work

| Sensor | How it is read |
|---|---|
| CPU usage, clock, RAM, disk, network, uptime | `psutil` |
| GPU stats (NVIDIA) | `nvidia-smi`, which ships with the NVIDIA driver. No extra software or login needed. |
| GPU stats (AMD) | `amd-smi` (newer AMD GPUs / ROCm 7+), or the older `rocm-smi` on Linux. LibreHardwareMonitor over WMI on Windows is a fallback. |
| GPU stats (Intel Arc / Data Center) | `xpu-smi` (Intel XPU Manager). LibreHardwareMonitor over WMI on Windows is a fallback. |
| GPU name / VRAM only (any vendor, no tool) | `Win32_VideoController` on Windows — name and VRAM only; live stats show **N/A**. |
| CPU temperature (Windows) | LibreHardwareMonitor (or OpenHardwareMonitor) running, read over WMI. See below. |
| CPU temperature (Linux) | `psutil.sensors_temperatures()` where the kernel exposes it. |

### GPU support

Raven Monitor tries the vendor tools in order — NVIDIA, then AMD,
then Intel — and fills in any gaps from LibreHardwareMonitor on
Windows. A field the available tools cannot provide stays **N/A**
rather than being guessed.

| GPU | Tool | Temp | Load | VRAM | Clock | Power | Fan |
|---|---|---|---|---|---|---|---|
| NVIDIA | `nvidia-smi` | Yes | Yes | Yes | Yes | Yes | Yes |
| AMD | `amd-smi` (Linux / ROCm 7+) | Yes | Yes | Yes | Yes | Yes | Yes |
| AMD | `rocm-smi` (Linux, older) | Yes | Yes | Yes | Yes | Yes | Yes |
| AMD | LibreHardwareMonitor (Windows) | Yes | Yes | Best effort | Yes | Yes | Best effort |
| Intel Arc / Data Center | `xpu-smi` | Yes | Sometimes* | Yes | Sometimes* | Yes | Often N/A |
| Intel Arc | LibreHardwareMonitor (Windows) | Yes | Yes | Best effort | Yes | Yes | Best effort |
| Any, no tool installed | `Win32_VideoController` (Windows) | N/A | N/A | Name + VRAM only | N/A | N/A | N/A |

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

1. Download LibreHardwareMonitor (free, open source) and run it.
   It must be running while Raven Monitor is open.
2. Install the optional WMI package:
   ```powershell
   pip install wmi
   ```
   (It is commented out in `requirements.txt` — it is Windows-only.)
3. Restart Raven Monitor. CPU temperature should now appear.

If LibreHardwareMonitor is not running, everything else still works —
only CPU temperature shows **N/A**.

## FPS tracking

Raven Monitor can track real frame rates for any game, on any PC —
nothing here is tied to a particular game, GPU, resolution or
target frame rate. All numbers come from live frame-presentation
events on your own machine.

### What it measures

| Card | Meaning |
|---|---|
| FPS now | Frames presented in the last 1 second. |
| Average FPS | 1000 divided by the mean frame time over the session — the standard PresentMon way of computing mean FPS. |
| 1% Low FPS | The FPS during the worst 1% of frames. Each frame contributes its own FPS (1000 / its frame time); the 1st percentile of those per-frame FPS values is the 1% Low. Computed over the current session (up to the most recent 10,000 frames). Needs at least 100 frames, otherwise it shows **N/A**. |
| Frame time | The most recent frame's time in ms (16.7 ms ≈ 60 FPS, 8.3 ms ≈ 120 FPS). |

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
   foreground window's process, then click **Start FPS tracking**.
   Click **Stop FPS tracking** (or close the game) to stop.

FPS tracking is Windows-only. On other systems, or without
PresentMon installed, all FPS cards show **N/A** and the rest of
the app works normally. On Linux the FPS cards, chart and tracking
row are removed from the app entirely (see "Download (Linux)") —
there is nothing to show N/A, and no FPS columns in the CSV log.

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

## What works where

| Feature | Windows | Linux |
|---|---:|---:|
| CPU / RAM / disk / network / uptime | Yes | Yes |
| GPU (NVIDIA, via `nvidia-smi`) | Yes | Yes, if `nvidia-smi` is installed |
| GPU (AMD, via `amd-smi` / `rocm-smi`) | Via LibreHardwareMonitor (see above) | Yes, if `amd-smi` / `rocm-smi` is installed |
| GPU (Intel Arc, via `xpu-smi`) | Yes, if `xpu-smi` is installed, else LibreHardwareMonitor | Yes, if `xpu-smi` is installed |
| GPU name / VRAM only (no tool) | Yes (`Win32_VideoController`) | No — needs a vendor tool |
| CPU temperature | With LibreHardwareMonitor (see above) | Where the kernel exposes a sensor |
| FPS tracking | Yes, with PresentMon (see above) | No — not included in the Linux build; no FPS cards, chart or tracking row |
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
├── raven_monitor/
│   ├── __init__.py
│   ├── collector.py           # All sensor reading (psutil, vendor GPU tools, WMI)
│   ├── fps.py                 # FPS tracking via PresentMon (Windows)
│   ├── paths.py               # Project-root resolution (exe folder when frozen)
│   ├── settings.py            # Visibility toggles: defaults, load/save config.json
│   └── app.py                 # tkinter + matplotlib UI, charts, controls, Customise view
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
git tag v1.0.2
git push origin v1.0.2
```

Pushing a tag matching `v*.*.*` triggers both the Windows build
and the Linux build; a few minutes later a release called `v1.0.2`
appears on the
[Releases page](https://github.com/raven93939/Raven-Monitor/releases)
with `RavenMonitor.exe` and the `RavenMonitor-v1.0.2-windows.zip`
(bundled PresentMon) attached, plus the separate Linux download
`RavenMonitor-v1.0.2-linux.tar.gz` (a Linux binary, not a `.exe` —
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

**`ModuleNotFoundError: psutil` / `matplotlib`** — make sure the virtual
environment is activated (`.venv\Scripts\activate`) before running
`pip install -r requirements.txt`.

## Changelog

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
- No per-core temperatures, no per-process list, no alerts or tray icon
  yet — those are planned for a later version.
- Fan speed and power come from the vendor GPU tool (or
  LibreHardwareMonitor), so they are GPU-only.
  CPU fan speed is not reported in v1.
- The app is a desktop window, not a game overlay.

## Licence

MIT — see [LICENSE](LICENSE).
