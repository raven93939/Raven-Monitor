"""Raven Monitor — update checker.

Asks GitHub for the latest Raven Monitor release and says whether
a newer version than the running one exists. Standard library
only (urllib), one anonymous request, no data sent — the GitHub
releases API only needs the repository name. The check runs in
a background thread (see app.py), so a slow or missing network
can never block startup or the 1-second tick.

Nothing in this module ever raises to its caller: offline, a
timeout, a bad response or a malformed tag all just mean "no
update found" (None), and the app carries on exactly as before.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

LATEST_RELEASE_URL = (
    "https://api.github.com/repos/raven93939/Raven-Monitor"
    "/releases/latest"
)
RELEASES_PAGE_URL = (
    "https://github.com/raven93939/Raven-Monitor/releases"
)

# Short, so a stalled network never holds the background thread
# (or the user, on a manual check) for long.
REQUEST_TIMEOUT_SECONDS = 5


def parse_version(text: object) -> tuple[int, ...] | None:
    """A version string ("v2.1.0", "2.0.2") as a tuple of ints.

    The leading "v" is optional and surrounding space is ignored.
    Anything malformed — empty, a non-numeric part, a missing
    part ("2.1."), a suffix ("2.1.0-beta") — returns None, so a
    strange tag from the API can never be treated as an update.
    """
    if not isinstance(text, str):
        return None
    text = text.strip()
    if text.startswith(("v", "V")):
        text = text[1:]
    if not text:
        return None
    parts = text.split(".")
    numbers: list[int] = []
    for part in parts:
        if not part or not part.isdigit():
            return None
        numbers.append(int(part))
    return tuple(numbers)


def is_newer(latest: object, current: object) -> bool:
    """True when the ``latest`` version is newer than ``current``.

    Both are version strings; either one malformed means "not
    newer" — a bad tag is never an update. Shorter versions are
    padded with zeros, so "2.1" and "2.1.0" count as the same.
    """
    latest_parsed = parse_version(latest)
    current_parsed = parse_version(current)
    if latest_parsed is None or current_parsed is None:
        return False
    width = max(len(latest_parsed), len(current_parsed))
    latest_padded = latest_parsed + (0,) * (width - len(latest_parsed))
    current_padded = current_parsed + (0,) * (width - len(current_parsed))
    return latest_padded > current_padded


def fetch_latest_version(
    url: str = LATEST_RELEASE_URL,
    urlopen: object = None,
) -> str | None:
    """The latest release's version string ("2.1.0"), or None.

    ``urlopen`` is urllib.request.urlopen unless a test passes a
    fake in. The tag's leading "v" is stripped; a response
    without a usable tag is None. Any failure — no network,
    timeout, HTTP error, bad JSON — returns None, never raises.
    """
    opener = urlopen if urlopen is not None else urllib.request.urlopen
    try:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "RavenMonitor"},
        )
        with opener(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        parsed = parse_version(payload.get("tag_name"))
        if parsed is None:
            return None
        return ".".join(str(number) for number in parsed)
    except Exception:
        return None


def check_for_update(
    current_version: str,
    url: str = LATEST_RELEASE_URL,
    urlopen: object = None,
) -> str | None:
    """The newer version string, if a newer release exists.

    Returns None when the app is up to date and when the check
    could not be completed for any reason (offline, timeout,
    bad response) — the caller cannot tell the two apart, and
    does not need to: in both cases nothing is shown.
    """
    latest = fetch_latest_version(url, urlopen)
    if latest is None:
        return None
    return latest if is_newer(latest, current_version) else None
