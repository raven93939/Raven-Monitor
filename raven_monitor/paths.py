"""Raven Monitor — project-root resolution, frozen-aware.

When run from source, the project root is the folder containing
``main.py`` (the parent of this package). When frozen with
PyInstaller ``--onefile``, ``__file__`` points inside PyInstaller's
temporary extraction folder, which is deleted when the app exits —
so anything that must persist (``config.json``, CSV logs) or sit
next to the exe (``tools/PresentMon.exe``) must instead resolve
against the folder containing the frozen executable
(``sys.executable``). This module is the one place that knows that;
everything else calls :func:`project_root`.
"""

from __future__ import annotations

import os
import sys


def project_root() -> str:
    """Folder the app lives in: the exe's folder when frozen, else the source root."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(here)
