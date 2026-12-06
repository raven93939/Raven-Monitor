"""Raven Monitor — Steam library detection (Windows, FPS picker).

Finds the games a user already has installed through Steam, so
picking a game to track is choosing a name from a list instead of
typing an exe name. Everything here is local and read-only:

- No network access, no Steam login, no Steam API.
- Steam is located from its usual install folders (and, on
  Windows, the registry). Library folders come from Steam's own
  ``libraryfolders.vdf``; each installed game comes from its
  ``appmanifest_<id>.acf`` file in the library's ``steamapps``
  folder. Both files are Valve's VDF format, parsed here with a
  small tokenizer — no new dependencies.
- For each game, the exe to track is picked from the game's
  install folder with a documented heuristic (see
  ``pick_game_exe``). The pick is always shown to the user, who
  can change it with Detect / Browse / typing a name instead.

Rules:
- Never raise for a missing or malformed Steam install: every
  public function returns None / [] on any problem, and the UI
  says plainly that Steam was not found or no games were found.
- No game name is hardcoded anywhere. Games come from the user's
  own library files; the exe heuristic works from the game's
  folder and display name.
- FPS tracking is Windows-only, so the Steam picker lives in the
  Windows FPS row and is hidden entirely on Linux (the picker
  promises tracking, which Linux cannot do). The pure logic in
  this module still works on Linux — Steam installs live in
  ``~/.steam/steam`` and ``~/.local/share/Steam`` — which is how
  the tests exercise it on this Linux VM.
"""

from __future__ import annotations

import os
import platform
import re
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# VDF parsing — Valve's format for libraryfolders.vdf and appmanifests.
#
# A VDF file is a series of "key" "value" pairs and "key" { ... }
# blocks. Keys and values are double-quoted strings (with \" and \\
# escapes); bare tokens are tolerated for robustness. Duplicate
# keys keep the last value, matching how Steam reads them.
# ---------------------------------------------------------------------------


def _vdf_tokens(text: str) -> list[str]:
    """Split VDF text into tokens: quoted strings, braces, bare words."""
    tokens: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            # Quoted string, honouring \" and \\ escapes.
            i += 1
            buf: list[str] = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt in ('"', "\\"):
                        buf.append(nxt)
                        i += 2
                        continue
                buf.append(text[i])
                i += 1
            tokens.append("".join(buf))
            i += 1  # skip closing quote (or end of text)
            continue
        # Bare token: runs to whitespace or a brace.
        j = i
        while j < n and not text[j].isspace() and text[j] not in '{}"':
            j += 1
        tokens.append(text[i:j])
        i = j
    return tokens


def parse_vdf(text: str) -> dict:
    """Parse VDF text into nested dicts; {} for empty / bad input.

    A malformed file (e.g. an unbalanced brace) returns whatever
    parsed cleanly before the problem, never raises.
    """
    if not text or not text.strip():
        return {}
    try:
        tokens = _vdf_tokens(text)
    except Exception:
        return {}

    def parse_block(pos: int) -> tuple[dict, int]:
        result: dict = {}
        while pos < len(tokens):
            token = tokens[pos]
            if token == "}":
                return result, pos + 1
            if token == "{":
                # Stray opening brace with no key — skip its block.
                _, pos = parse_block(pos + 1)
                continue
            # token is a key; the next token is its value or a block.
            if pos + 1 >= len(tokens):
                break
            nxt = tokens[pos + 1]
            if nxt == "{":
                value, pos = parse_block(pos + 2)
                result[token] = value
            else:
                result[token] = nxt
                pos += 2
        return result, pos

    try:
        parsed, _ = parse_block(0)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _read_vdf_file(path: str) -> dict:
    """Parse a VDF file; {} when it is missing or unreadable."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return parse_vdf(fh.read())
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Steam location
# ---------------------------------------------------------------------------

# Usual Steam install folders, checked in order when the registry
# (Windows) has no answer. Linux paths are the native install and
# the Flatpak one.
_WINDOWS_STEAM_PATHS = (
    r"C:\Program Files (x86)\Steam",
    r"C:\Program Files\Steam",
)
_LINUX_STEAM_PATHS = (
    os.path.expanduser("~/.steam/steam"),
    os.path.expanduser("~/.local/share/Steam"),
    os.path.expanduser("~/.var/app/com.valvesoftware.Steam/.local/share/Steam"),
)


def _registry_steam_path() -> str | None:
    """Steam install path from the Windows registry, or None."""
    if platform.system() != "Windows":
        return None
    try:
        import winreg

        for root, subkey in (
            (winreg.HKEY_LOCAL_MACHINE,
             r"SOFTWARE\WOW6432Node\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(root, subkey) as key:
                    value, _kind = winreg.QueryValueEx(key, "InstallPath")
                if value and os.path.isdir(str(value)):
                    return str(value)
            except Exception:
                continue
    except Exception:
        pass
    return None


def find_steam_install(steam_path: str | None = None) -> str | None:
    """Steam's install folder, or None when Steam is not installed.

    ``steam_path`` is an explicit override (used by the tests to
    point at a fake install). Otherwise: registry first on
    Windows, then the usual install folders. A folder only counts
    when it exists and has a ``steamapps`` subfolder — that is
    what makes it a Steam install rather than an empty folder.
    """
    candidates: list[str] = []
    if steam_path:
        candidates.append(steam_path)
    if platform.system() == "Windows":
        reg = _registry_steam_path()
        if reg:
            candidates.append(reg)
        candidates.extend(_WINDOWS_STEAM_PATHS)
    else:
        candidates.extend(_LINUX_STEAM_PATHS)
    for candidate in candidates:
        try:
            if candidate and os.path.isdir(candidate) and os.path.isdir(
                os.path.join(candidate, "steamapps")
            ):
                return candidate
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
# Installed games
# ---------------------------------------------------------------------------


@dataclass
class SteamGame:
    """One installed Steam game (from its appmanifest file)."""

    appid: str
    name: str
    install_dir: str  # full path to the game's folder
    size_on_disk: int | None = None  # bytes, when the manifest has it

    @property
    def display_size(self) -> str | None:
        """Human size for the picker, e.g. "48.2 GB" / "812 MB"."""
        if self.size_on_disk is None:
            return None
        size = float(self.size_on_disk)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if size < 1024.0 or unit == "TB":
                if unit == "B":
                    return f"{size:.0f} B"
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return None


def _as_library_folder(path: str | None) -> str | None:
    """A libraryfolders entry as a folder holding manifests.

    An entry's "path" is the library root — the manifests live
    in its ``steamapps`` subfolder (entry "0" is the Steam
    install itself, so its library is ``<steam>/steamapps``).
    A path that already is a ``steamapps`` folder is accepted
    as-is. Returns None when the folder does not exist.
    """
    if not path:
        return None
    if os.path.basename(os.path.normpath(path)) == "steamapps":
        candidate = path
    else:
        candidate = os.path.join(path, "steamapps")
    try:
        return candidate if os.path.isdir(candidate) else None
    except Exception:
        return None


def find_library_folders(steam_path: str) -> list[str]:
    """All Steam library folders for an install (default one first).

    Reads ``steamapps/libraryfolders.vdf``. Current Steam writes
    entries as objects with a "path" value; older files wrote the
    path as a plain string under a numeric key — both are read.
    Each entry points at a library root, so its ``steamapps``
    subfolder is the folder returned. The install's own
    ``steamapps`` folder is always a library and comes first.
    Missing / malformed file -> just the default.
    """
    folders: list[str] = []
    try:
        default = os.path.join(steam_path, "steamapps")
        if os.path.isdir(default):
            folders.append(default)
        data = _read_vdf_file(os.path.join(default, "libraryfolders.vdf"))
        entries = data.get("LibraryFolders") or data.get(
            "libraryfolders") or {}
        if isinstance(entries, dict):
            for _key, value in entries.items():
                path: str | None = None
                if isinstance(value, dict):
                    path = value.get("path")
                elif isinstance(value, str):
                    path = value
                folder = _as_library_folder(path)
                if folder and folder not in folders:
                    folders.append(folder)
    except Exception:
        pass
    return folders


_MANIFEST_RE = re.compile(r"^appmanifest_(\d+)\.acf$", re.IGNORECASE)


def _parse_manifest(path: str) -> dict:
    """The "AppState" block of one appmanifest file, or {}."""
    data = _read_vdf_file(path)
    state = data.get("AppState") if isinstance(data, dict) else None
    return state if isinstance(state, dict) else {}


def find_installed_games(steam_path: str | None = None) -> list[SteamGame]:
    """Installed Steam games, alphabetically by name.

    ``steam_path`` overrides Steam's location (the tests point it
    at a fake install). Returns [] when Steam is not installed,
    when no library has any manifests, or on any read problem.
    A manifest is skipped when it has no name / install folder,
    or when its install folder does not exist on disk.
    """
    install = find_steam_install(steam_path)
    if not install:
        return []
    games: dict[str, SteamGame] = {}
    for apps_dir in find_library_folders(install):
        try:
            entries = os.listdir(apps_dir)
        except Exception:
            continue
        for entry in entries:
            match = _MANIFEST_RE.match(entry)
            if not match:
                continue
            state = _parse_manifest(os.path.join(apps_dir, entry))
            appid = str(state.get("appid") or match.group(1)).strip()
            name = str(state.get("name") or "").strip()
            installdir = str(state.get("installdir") or "").strip()
            if not appid or not name or not installdir:
                continue
            game_dir = os.path.join(apps_dir, "common", installdir)
            if not os.path.isdir(game_dir):
                continue
            size: int | None = None
            try:
                raw = state.get("SizeOnDisk")
                if raw is not None:
                    size = int(str(raw).strip())
            except Exception:
                size = None
            # One game per appid, even if two libraries somehow
            # list it (e.g. a half-moved install).
            games.setdefault(
                appid,
                SteamGame(appid=appid, name=name,
                          install_dir=game_dir, size_on_disk=size),
            )
    return sorted(games.values(), key=lambda game: game.name.lower())


# ---------------------------------------------------------------------------
# Picking the exe to track for a game
#
# Heuristic (documented so a wrong pick can be understood and
# corrected — the picker always shows the pick, and Detect /
# Browse / typing still work):
#   1. Scan the install folder for .exe files, skipping folders
#      that only hold redistributables.
#   2. Drop obvious non-game exes by name: uninstallers, setup /
#      installer tools, redistributables, crash handlers,
#      launchers, updaters, config tools, editors, benchmarks,
#      anti-cheat helpers and dedicated servers.
#   3. Score what is left: an exe whose name matches the game /
#      folder name wins; a top-level exe beats a nested one; the
#      largest file breaks ties (a game's main exe is usually the
#      biggest binary in its folder). Return the best exe's name
#      (PresentMon matches by process name), or None when nothing
#      plausible is there.
# ---------------------------------------------------------------------------

# Folders that only hold redistributables / support files — never
# searched for a game exe (matched case-insensitively).
_SKIP_DIRS = frozenset({
    "_commonredist", "redist", "__redist", "directx", "dotnet",
})

# Substrings (lower-case) that mark an exe as not the game itself.
_NON_GAME_EXE_PARTS = (
    "uninstall", "unins", "setup", "install", "redist", "vcredist",
    "dxsetup", "dotnet", "crash", "launcher", "updater", "update",
    "config", "editor", "benchmark", "easyanticheat", "battleye",
    "eac", "server",
)

# How many .exe candidates to collect at most: a game folder can
# hold hundreds of files, and the walk must stay quick.
_MAX_EXE_CANDIDATES = 200


def _norm_name(text: str) -> str:
    """Lower-case alphanumerics only, for name comparisons."""
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


def _name_score(exe_stem: str, game_name: str, folder_name: str) -> int:
    """How well an exe stem matches the game (3 = exact, 0 = none)."""
    stem = _norm_name(exe_stem)
    if not stem:
        return 0
    best = 0
    for other in (_norm_name(game_name), _norm_name(folder_name)):
        if not other:
            continue
        if stem == other:
            best = max(best, 3)
        elif len(stem) >= 4 and (stem in other or other in stem):
            best = max(best, 2)
        elif len(stem) >= 4 and stem[:4] == other[:4]:
            best = max(best, 1)
    return best


def _is_non_game_exe(filename: str) -> bool:
    """True when an exe name marks it as not the game itself."""
    lowered = filename.lower()
    return any(part in lowered for part in _NON_GAME_EXE_PARTS)


def pick_game_exe(game_dir: str, game_name: str | None = None) -> str | None:
    """Best exe file name to track for a game folder, or None.

    ``game_name`` is the Steam display name when known (it helps
    the name match); otherwise the folder name is used. Only the
    file's base name is returned — PresentMon matches by process
    name, so the folder does not matter.
    """
    if not game_dir or not os.path.isdir(game_dir):
        return None
    folder_name = os.path.basename(os.path.normpath(game_dir))
    display = game_name or folder_name
    candidates: list[tuple[int, int, int, str]] = []
    try:
        for dirpath, dirnames, filenames in os.walk(game_dir):
            # Never descend into redistributable folders.
            dirnames[:] = [d for d in dirnames
                           if d.lower() not in _SKIP_DIRS]
            depth = os.path.relpath(dirpath, game_dir)
            depth = 0 if depth == "." else depth.count(os.sep) + 1
            for filename in filenames:
                if not filename.lower().endswith(".exe"):
                    continue
                if _is_non_game_exe(filename):
                    continue
                stem = filename[:-4]
                score = _name_score(stem, display, folder_name)
                try:
                    size = os.path.getsize(
                        os.path.join(dirpath, filename))
                except Exception:
                    size = 0
                # Higher is better: name match, then shallow, then big.
                candidates.append((score, -depth, size, filename))
                if len(candidates) >= _MAX_EXE_CANDIDATES:
                    break
            if len(candidates) >= _MAX_EXE_CANDIDATES:
                break
    except Exception:
        return None
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][3]


def is_process_running(exe_name: str | None) -> bool:
    """True when a process with this exe name is running right now."""
    if not exe_name:
        return False
    wanted = exe_name.strip().lower()
    if not wanted:
        return False
    try:
        import psutil

        for proc in psutil.process_iter(["name"]):
            try:
                if (proc.info.get("name") or "").strip().lower() == wanted:
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def _names_resemble(first: str, second: str) -> bool:
    """True when two names look like the same game.

    Normalised names are equal, or one contains the other (with
    at least 4 characters, so a short word like "doom" does not
    match everything containing it by accident).
    """
    a, b = _norm_name(first), _norm_name(second)
    if len(a) < 4 or len(b) < 4:
        return a == b and bool(a)
    return a == b or a in b or b in a


def game_name_for_exe(exe_name: str | None,
                      steam_path: str | None = None) -> str | None:
    """Proper Steam game name for a running exe, or None.

    Used by the "Game detected?" prompt so it can say "Elden Ring
    is running" instead of showing a raw exe name. Only games
    whose name or install folder resembles the exe are checked,
    and only their folder is scanned — the prompt must stay fast,
    so a library with hundreds of games still costs one manifest
    read plus at most a couple of folder scans. Returns None when
    the exe is not a Steam game (or Steam is not installed).
    """
    if not exe_name:
        return None
    wanted = exe_name.strip().lower()
    if not wanted:
        return None
    try:
        games = find_installed_games(steam_path)
    except Exception:
        return None
    stem = _norm_name(os.path.splitext(wanted)[0])
    for game in games:
        folder = os.path.basename(os.path.normpath(game.install_dir))
        if not (_names_resemble(stem, game.name)
                or _names_resemble(stem, folder)):
            continue
        try:
            picked = pick_game_exe(game.install_dir, game.name)
        except Exception:
            picked = None
        if picked and picked.lower() == wanted:
            return game.name
    return None
