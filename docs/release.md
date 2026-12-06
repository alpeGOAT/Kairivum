# Windows Installation, Running, and Local Data Guide

[Documentation index](../README.md)

## Running the packaged Windows application

Kairivum is packaged as a standalone Windows directory bundle (`dist/Kairivum/`) using PyInstaller (`onedir`). It runs completely offline and does not require a local Python installation or internet connection.

1. Keep the `Kairivum.exe` executable together with its `_internal/` folder (and `LICENSE`) inside the `Kairivum/` directory.
2. Double-click `Kairivum.exe` (or run `.\dist\Kairivum\Kairivum.exe` from PowerShell) to launch the application.
3. Close (`X`) hides the main window to the Windows system tray while keeping any active countdown running; use **Quit** (from the tray menu or main window) to exit completely.

## Running from source (development)

```powershell
uv sync
uv run python -m kairivum
uv run pytest
uv run pyinstaller --noconfirm packaging/kairivum.spec
```

## Local data locations

Kairivum stores all user data locally per Windows user account (never inside the executable or source folder, and never transmitted over the network):

- **Work history (SQLite)**: `%LOCALAPPDATA%\Kairivum\kairivum.db`
- **Floating widget position & preferences (QSettings INI)**: `%APPDATA%\Kairivum\Kairivum.ini`

## Removing local data

- To delete individual entries or clear all work history inside the app, open the **History** tab and use **Delete Selected** or **Clear All History**.
- To remove all local application data manually after quitting Kairivum:
  1. Delete `%LOCALAPPDATA%\Kairivum\` (removes the SQLite database and any WAL/SHM files).
  2. Delete `%APPDATA%\Kairivum\` (removes saved widget geometry/preferences).
- Note: standard file/row deletion removes data from Kairivum and the filesystem; it does not perform forensic secure erasure of disk blocks or Windows shadow copies/backups.

## Tested environment

- **OS**: Windows 11 (x86_64)
- **Python**: CPython 3.12.13
- **Runtime libraries**: PySide6 6.12.1 (Qt Widgets, Qt SVG, Qt Multimedia), Python standard-library `sqlite3`
- **Packaging**: PyInstaller 6.22.3 (`packaging/kairivum.spec`, `onedir`)
- **License**: MIT (`LICENSE`)

## Known limitations

- **Always-on-top floating widget**: stays above ordinary desktop windows, not over secure Windows desktops (UAC/lock screen) or exclusive full-screen surfaces.
- **Windows notifications**: toast visibility depends on Windows Focus Assist / Do Not Disturb settings; the in-app completed state remains visible even when OS notifications are suppressed.
- **Sleep/hibernate**: active timers auto-pause on Windows `PBT_APMSUSPEND`; real hardware sleep/wake timing should be checked on the target machine if relying on hibernate.
- **No breaks, Pomodoro cycles, cloud sync, or auto-updater**: intentionally out of scope.
