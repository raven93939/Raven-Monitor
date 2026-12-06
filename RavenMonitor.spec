# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Raven Monitor — one-file, windowed Windows exe.

Build on Windows with:

    pyinstaller RavenMonitor.spec --noconfirm

or just run ``build.bat``. Output: ``dist/RavenMonitor.exe``.

Notes:
- ``console=False`` makes it windowed (no black console window
  behind the app). The app is pure tkinter, so it never needs one.
- ``matplotlib.use("TkAgg")`` is set in ``raven_monitor/app.py``
  before pyplot is imported; PyInstaller's matplotlib hook
  collects the mpl-data files, and ``collect_data_files`` below
  is a belt-and-braces copy of the same data.
- ``wmi`` (and its pywin32 parts) is imported lazily inside
  ``collector.py`` for CPU temperature / motherboard / GPU name
  on Windows, so it must be listed as a hidden import and
  installed in the build environment (see build.bat and the
  GitHub Actions workflow). Without it the exe still runs, but
  CPU temperature and the WMI fallbacks show N/A.
- No icon is bundled yet — add an ``assets/raven.ico`` file and
  set ``icon='assets/raven.ico'`` here to give the exe an icon.
"""

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=collect_data_files("matplotlib"),
    hiddenimports=[
        # Lazily imported by raven_monitor/collector.py (WMI, Windows).
        "wmi",
        "win32com",
        "win32com.client",
        "pythoncom",
        "pywintypes",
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
        # in the frozen exe even though pystray is installed.
        "pystray",
        "pystray._win32",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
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
    console=False,  # windowed app — no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
