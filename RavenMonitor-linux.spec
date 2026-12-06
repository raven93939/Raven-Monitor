# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Raven Monitor — one-file Linux binary.

Build on Linux with:

    pyinstaller RavenMonitor-linux.spec --noconfirm

or on GitHub Actions (see .github/workflows/build-linux.yml).
Output: ``dist/RavenMonitor`` (no .exe extension — this is a
Linux binary, not a Windows exe).

This is the Linux twin of RavenMonitor.spec. The differences are
deliberate:

- No Windows-only hidden imports (``wmi``, ``win32com``,
  ``pythoncom``, ``pywintypes``): those packages do not exist on
  Linux and would break the build. CPU temperature on Linux comes
  from psutil, and GPU stats from the vendor CLIs, so nothing in
  the app needs them here.
- No ``win_*`` EXE options (Windows-only).
- The app code itself is shared: on Linux, FPS tracking is
  removed entirely (PresentMon is Windows-only — see
  ``raven_monitor/fps.py`` ``FPS_SUPPORTED``), so the Linux
  binary has no FPS cards, FPS chart or FPS tracking row.
"""

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=collect_data_files("matplotlib"),
    hiddenimports=[
        # matplotlib TkAgg backend used by raven_monitor/app.py.
        "matplotlib.backends.backend_tkagg",
        # Pillow's ImageTk (used by matplotlib's TkAgg backend) imports
        # these at runtime; PyInstaller's Pillow hook does not collect
        # them, so without these the frozen app crashes on startup
        # with "No module named 'PIL._tkinter_finder'".
        "PIL._tkinter_finder",
        "PIL._imagingtk",
        # pystray loads its platform backend dynamically, so PyInstaller
        # cannot see it — without this the tray is silently unavailable
        # in the frozen binary even though pystray is installed.
        "pystray",
        "pystray._xorg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="RavenMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,  # skipped automatically if UPX is not installed
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # windowed app — no console window behind it
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
