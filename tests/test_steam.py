"""Headless tests for Raven Monitor Steam library detection (steam.py).

Covers the VDF parser, libraryfolders / appmanifest reading from
fake Steam installs built in tmp dirs, the game-exe picking
heuristic, the running-process check and the exe -> display-name
lookup. No tkinter, no real Steam, no network — run with:

    python3 tests/test_steam.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psutil  # noqa: E402

from raven_monitor.steam import (  # noqa: E402
    SteamGame,
    find_installed_games,
    find_library_folders,
    find_steam_install,
    game_name_for_exe,
    is_process_running,
    parse_vdf,
    pick_game_exe,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _touch(path, size=1024):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"\0" * size)


def _fake_steam(root, libraries=True):
    """A fake Steam install: default library + one extra library.

    Default library: "Elden Ring" (exe in bin/x64, plus junk exes)
    and "Stardew Valley" (top-level exe). Extra library: "Hades II".
    Returns the Steam install path.
    """
    steam = os.path.join(root, "Steam")
    # Default library: <steam>/steamapps
    _write(os.path.join(
        steam, "steamapps", "appmanifest_1245620.acf"),
        '"AppState"\n{\n'
        '\t"appid"\t\t"1245620"\n'
        '\t"name"\t\t"Elden Ring"\n'
        '\t"installdir"\t\t"Elden Ring"\n'
        '\t"SizeOnDisk"\t\t"48234567890"\n'
        '}\n')
    _write(os.path.join(
        steam, "steamapps", "appmanifest_413150.acf"),
        '"AppState"\n{\n'
        '\t"appid"\t\t"413150"\n'
        '\t"name"\t\t"Stardew Valley"\n'
        '\t"installdir"\t\t"Stardew Valley"\n'
        '}\n')
    elden = os.path.join(
        steam, "steamapps", "common", "Elden Ring")
    _touch(os.path.join(elden, "Game", "eldenring.exe"), 50_000)
    _touch(os.path.join(elden, "Game", "eldenring_dx12.exe"), 1_000)
    _touch(os.path.join(elden, "Game", "uninstall.exe"), 60_000)
    _touch(os.path.join(elden, "Game", "Launcher.exe"), 55_000)
    _touch(os.path.join(elden, "Game", "crash_handler.exe"), 2_000)
    _touch(os.path.join(elden, "Game", "start_protected_game.exe"),
           3_000)
    _touch(os.path.join(elden, "Game", "_CommonRedist", "vcredist.exe"),
           90_000)
    stardew = os.path.join(
        steam, "steamapps", "common", "Stardew Valley")
    _touch(os.path.join(stardew, "Stardew Valley.exe"), 8_000)
    _touch(os.path.join(stardew, "StardewModdingAPI.exe"), 9_000)
    if libraries:
        extra = os.path.join(root, "GamesLibrary")
        _write(os.path.join(
            steam, "steamapps", "libraryfolders.vdf"),
            '"LibraryFolders"\n{\n'
            '\t"contentstatsid"\t\t"-123456789"\n'
            '\t"0"\n\t{\n'
            f'\t\t"path"\t\t"{steam}"\n'
            '\t\t"label"\t\t""\n'
            '\t}\n'
            '\t"1"\n\t{\n'
            f'\t\t"path"\t\t"{extra}"\n'
            '\t\t"label"\t\t"Games"\n'
            '\t}\n'
            '}\n')
        _write(os.path.join(
            extra, "steamapps", "appmanifest_1145350.acf"),
            '"AppState"\n{\n'
            '\t"appid"\t\t"1145350"\n'
            '\t"name"\t\t"Hades II"\n'
            '\t"installdir"\t\t"Hades II"\n'
            '\t"SizeOnDisk"\t\t"8123456789"\n'
            '}\n')
        _touch(os.path.join(
            extra, "steamapps", "common", "Hades II", "Hades II.exe"),
            20_000)
        # A manifest whose folder does not exist: skipped.
        _write(os.path.join(
            extra, "steamapps", "appmanifest_999999.acf"),
            '"AppState"\n{\n'
            '\t"appid"\t\t"999999"\n'
            '\t"name"\t\t"Ghost Game"\n'
            '\t"installdir"\t\t"Ghost Game"\n'
            '}\n')
    return steam


def main():
    # -- VDF parsing -----------------------------------------------------
    check("vdf: nested block",
         parse_vdf('"AppState"\n{\n\t"appid"\t\t"123"\n\t"name"\t\t"Foo"\n}\n')
         == {"AppState": {"appid": "123", "name": "Foo"}})
    check("vdf: escaped quotes",
         parse_vdf(r'"k" "a\"b"') == {"k": 'a"b'})
    check("vdf: empty text", parse_vdf("") == {})
    check("vdf: whitespace only", parse_vdf("   \n\t") == {})
    check("vdf: unbalanced brace still parses what it can",
         parse_vdf('"a"\n{\n\t"b"\t\t"1"\n') == {"a": {"b": "1"}})
    check("vdf: bare tokens tolerated",
         parse_vdf("AppState\n{\nappid 42\n}\n")
         == {"AppState": {"appid": "42"}})

    with tempfile.TemporaryDirectory() as tmp:
        # -- Steam location ------------------------------------------------
        check("no steam: bad explicit path -> None",
             find_steam_install(os.path.join(tmp, "nope")) is None)
        check("no steam: no games from a bad path",
             find_installed_games(os.path.join(tmp, "nope")) == [])

        steam = _fake_steam(tmp)
        check("finds fake Steam via explicit path",
             find_steam_install(steam) == steam)

        # -- library folders ------------------------------------------------
        folders = find_library_folders(steam)
        check("default library is first",
             folders[0] == os.path.join(steam, "steamapps"))
        check("extra library found (its steamapps folder)",
             os.path.join(tmp, "GamesLibrary", "steamapps") in folders)
        check("two libraries total", len(folders) == 2)

        # Old v1 format: path as a plain string under a numeric key.
        v1_root = os.path.join(tmp, "SteamV1")
        os.makedirs(os.path.join(v1_root, "steamapps"), exist_ok=True)
        _write(os.path.join(v1_root, "steamapps", "libraryfolders.vdf"),
               '"LibraryFolders"\n{\n\t"1"\t\t'
               f'"{os.path.join(tmp, "GamesLibrary")}"\n}}\n')
        check("v1 libraryfolders: plain-string path read",
             os.path.join(tmp, "GamesLibrary", "steamapps")
             in find_library_folders(v1_root))
        # Missing libraryfolders.vdf -> just the default library.
        v2_root = os.path.join(tmp, "SteamV2")
        os.makedirs(os.path.join(v2_root, "steamapps"), exist_ok=True)
        check("missing libraryfolders.vdf -> default only",
             find_library_folders(v2_root)
             == [os.path.join(v2_root, "steamapps")])

        # -- installed games -------------------------------------------------
        games = find_installed_games(steam)
        check("three games found", len(games) == 3)
        check("alphabetical by name",
             [g.name for g in games]
             == ["Elden Ring", "Hades II", "Stardew Valley"])
        elden = games[0]
        check("elden ring appid", elden.appid == "1245620")
        check("elden ring size kept",
             elden.size_on_disk == 48234567890)
        check("elden ring size display", elden.display_size == "44.9 GB")
        hades = games[1]
        check("hades size display", hades.display_size == "7.6 GB")
        stardew = games[2]
        check("missing SizeOnDisk -> None",
             stardew.size_on_disk is None
             and stardew.display_size is None)
        check("ghost game (no folder) skipped",
             all(g.name != "Ghost Game" for g in games))
        check("size display: bytes", SteamGame(
            "1", "X", "/tmp", 512).display_size == "512 B")
        check("size display: KB", SteamGame(
            "1", "X", "/tmp", 2048).display_size == "2.0 KB")
        check("size display: MB", SteamGame(
            "1", "X", "/tmp", 3_145_728).display_size == "3.0 MB")

        # -- exe picking ------------------------------------------------------
        check("elden ring: nested matching exe wins over bigger junk",
             pick_game_exe(elden.install_dir, elden.name)
             == "eldenring.exe")
        check("elden ring: folder name alone is enough",
             pick_game_exe(elden.install_dir) == "eldenring.exe")
        check("stardew: exact-name exe picked",
             pick_game_exe(stardew.install_dir, stardew.name)
             == "Stardew Valley.exe")
        check("hades: top-level exact exe picked",
             pick_game_exe(hades.install_dir, hades.name)
             == "Hades II.exe")
        # Junk-only folder -> None.
        junk = os.path.join(tmp, "junk")
        _touch(os.path.join(junk, "uninstall.exe"))
        _touch(os.path.join(junk, "setup.exe"))
        _touch(os.path.join(junk, "crashpad_handler.exe"))
        check("junk-only folder -> None", pick_game_exe(junk) is None)
        check("empty folder -> None",
             pick_game_exe(os.path.join(tmp, "empty-dir")) is None)
        check("missing folder -> None",
             pick_game_exe(os.path.join(tmp, "does-not-exist")) is None)
        # Size breaks ties between two neutral exes.
        tie = os.path.join(tmp, "tie")
        _touch(os.path.join(tie, "alpha.exe"), 1_000)
        _touch(os.path.join(tie, "beta.exe"), 9_000)
        check("size tiebreak: bigger neutral exe wins",
             pick_game_exe(tie, "Unrelated Game") == "beta.exe")
        # Same name score: top-level beats nested.
        depth = os.path.join(tmp, "depth")
        _touch(os.path.join(depth, "game.exe"), 1_000)
        _touch(os.path.join(depth, "sub", "game.exe"), 9_000)
        check("depth: top-level exe beats bigger nested one",
             pick_game_exe(depth, "Game") == "game.exe")

        # -- exe -> display name ----------------------------------------------
        check("exe -> Elden Ring",
             game_name_for_exe("eldenring.exe", steam) == "Elden Ring")
        check("exe -> Stardew Valley (case-insensitive)",
             game_name_for_exe("STARDEW VALLEY.EXE", steam)
             == "Stardew Valley")
        check("exe -> Hades II",
             game_name_for_exe("Hades II.exe", steam) == "Hades II")
        check("unknown exe -> None",
             game_name_for_exe("notagame.exe", steam) is None)
        check("empty exe -> None",
             game_name_for_exe("", steam) is None)
        check("no steam -> None",
             game_name_for_exe("eldenring.exe",
                               os.path.join(tmp, "nope")) is None)

    # -- running-process check --------------------------------------------------
    check("not running: made-up exe",
         not is_process_running("definitely-not-a-real-process-xyz.exe"))
    check("not running: empty", not is_process_running(""))
    check("not running: None", not is_process_running(None))
    own_name = psutil.Process().name()
    check(f"running: this test process ({own_name})",
         is_process_running(own_name))

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
