"""Headless tests for Raven Monitor game detection (fps.py).

Covers the "Game detected?" prompt heuristic: the non-game
exclusion list, the fullscreen geometry, detect_running_game()
with injected foreground info (the real Win32 lookup cannot run
on this Linux VM), and the Browse button's filename extraction.
No tkinter, no sensors — run with:

    python3 tests/test_game_detect.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.fps import (
    detect_running_game,
    exe_name_from_path,
    is_excluded_process,
    is_fullscreen_rect,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


# A 1920x1080 monitor; a fullscreen game window covers it exactly.
MONITOR = (0, 0, 1920, 1080)
FULLSCREEN = (0, 0, 1920, 1080)
# Borderless with a taskbar showing: still ~97% of the height.
BORDERLESS = (0, 0, 1920, 1040)
# A normal windowed game: half the screen.
WINDOWED = (100, 100, 1060, 640)


def info(name, rect=FULLSCREEN, monitor=MONITOR):
    """Fake foreground-window info as _foreground_window_info returns."""
    return (name, rect, monitor)


def main():
    # -- exclusion list --------------------------------------------------
    for name in (
        # System / shell
        "explorer.exe", "dwm.exe", "taskmgr.exe",
        # Raven Monitor itself, and the interpreter (run from source)
        "RavenMonitor.exe", "python.exe", "pythonw.exe",
        # Browsers
        "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe",
        # Launchers / stores — the launcher is not the game
        "steam.exe", "EpicGamesLauncher.exe", "battle.net.exe",
        "UbisoftConnect.exe", "GOGGalaxy.exe",
        # Chat / media
        "Discord.exe", "spotify.exe", "obs64.exe",
        # Editors / office
        "Code.exe", "notepad.exe", "powerpnt.exe",
    ):
        check(f"excluded: {name}", is_excluded_process(name))
    # Case-insensitive, and surrounding whitespace is ignored.
    check("excluded: CHROME.EXE (upper case)",
         is_excluded_process("CHROME.EXE"))
    check("excluded: ' steam.exe ' (whitespace)",
         is_excluded_process("  steam.exe  "))
    check("excluded: empty name", is_excluded_process(""))
    check("excluded: None name", is_excluded_process(None))
    # Anything else is not excluded — no game name is hardcoded.
    for name in ("adventure.exe", "mygame.exe", "GameClient.exe",
                 "racing-sim.exe"):
        check(f"not excluded: {name}", not is_excluded_process(name))

    # -- fullscreen geometry ---------------------------------------------
    check("fullscreen: exact cover", is_fullscreen_rect(FULLSCREEN, MONITOR))
    check("fullscreen: borderless (taskbar showing)",
         is_fullscreen_rect(BORDERLESS, MONITOR))
    check("fullscreen: 96% of width/height",
         is_fullscreen_rect((0, 0, 1843, 1037), MONITOR))
    check("not fullscreen: windowed game",
         not is_fullscreen_rect(WINDOWED, MONITOR))
    check("not fullscreen: half-width window",
         not is_fullscreen_rect((0, 0, 960, 1080), MONITOR))
    check("not fullscreen: 90% coverage is below the 95% line",
         not is_fullscreen_rect((0, 0, 1728, 972), MONITOR))
    check("not fullscreen: zero-size rect",
         not is_fullscreen_rect((0, 0, 0, 0), MONITOR))
    check("not fullscreen: bad input",
         not is_fullscreen_rect(None, MONITOR))

    # -- detect_running_game (injected foreground info) ------------------
    check("detects fullscreen unknown process",
         detect_running_game(info("adventure.exe")) == "adventure.exe")
    check("detects borderless unknown process",
         detect_running_game(info("mygame.exe", BORDERLESS))
         == "mygame.exe")
    check("no prompt: fullscreen browser",
         detect_running_game(info("chrome.exe")) is None)
    check("no prompt: fullscreen launcher",
         detect_running_game(info("steam.exe")) is None)
    check("no prompt: fullscreen Raven Monitor itself",
         detect_running_game(info("RavenMonitor.exe")) is None)
    check("no prompt: windowed game",
         detect_running_game(info("adventure.exe", WINDOWED)) is None)
    check("no prompt: empty process name",
         detect_running_game(info("")) is None)
    check("no prompt: empty foreground info",
         detect_running_game(()) is None)
    # On this Linux VM the real lookup must return None (Windows-only).
    check("no prompt: real lookup on Linux",
         detect_running_game() is None)

    # -- Browse button: filename extraction ------------------------------
    check("basename: forward-slash path",
         exe_name_from_path("/home/user/Games/Foo/bar.exe") == "bar.exe")
    check("basename: plain name unchanged",
         exe_name_from_path("game.exe") == "game.exe")
    check("basename: empty path -> None",
         exe_name_from_path("") is None)
    check("basename: None path -> None",
         exe_name_from_path(None) is None)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
