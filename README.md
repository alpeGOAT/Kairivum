<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/branding/kairivum-logo-white.svg">
    <img src="docs/branding/kairivum-logo-black.svg" alt="Kairivum" width="360">
  </picture>
</h1>

A minimalist countdown timer for Windows. Black and white, offline, and quiet: set a duration, name the task if you like, and let it run, in the main window or in a small always-on-top pill.

<p align="center">
  <img src="docs/screenshots/main-window.png" alt="Kairivum main window with a running 25-minute countdown" width="480">
</p>
<p align="center">
  <img src="docs/screenshots/floating-widget.png" alt="Kairivum floating widget showing the countdown, task name and pause button" width="360">
</p>

## Features

- **Countdown timer.** Enter `25:00`, `1:30:00` or just `25` (minutes), up to `99:59:59`. One Start/Stop button: Stop pauses without resetting, Start resumes. Click the logo to reset.
- **Floating widget.** A compact always-on-top pill you can drag anywhere. It snaps to screen edges, remembers its position, and can start, pause or resume the timer.
- **History and statistics.** Completed sessions are saved locally, with daily, weekly and monthly totals.
- **System tray.** Closing the window keeps the timer running in the tray. Quit from the tray menu or the power icon in the header.
- **Gentle feedback.** A soft tick on start and stop, a single chime on completion, and a Windows notification.
- **Sleep-aware.** An active countdown pauses automatically when Windows sleeps, so suspended time is never counted.
- **Private by design.** No account, no network access, no telemetry.

## Download

Get `Kairivum-<version>-windows-x64.zip` from the [latest release](https://github.com/alpeGOAT/Kairivum/releases/latest), unzip it anywhere, and run `Kairivum.exe`. Keep the `_internal` folder next to it. No installation or Python is needed.

The executable is not code-signed, so Windows SmartScreen may warn on first launch. Choose **More info → Run anyway**.

## Requirements

- Windows 10 or 11 (tested on Windows 11)
- To run from source: Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/)

## Run from source

```powershell
git clone https://github.com/alpeGOAT/Kairivum.git
cd Kairivum
uv sync
uv run kairivum
```

## Build a standalone executable

```powershell
uv run pyinstaller --noconfirm packaging/kairivum.spec
```

The app is built into `dist/Kairivum/`. Keep `Kairivum.exe` together with its `_internal/` folder. It runs without Python or an internet connection.

## Tests

```powershell
uv run pytest
```

## Your data

Everything stays on your computer:

- Session history (SQLite): `%LOCALAPPDATA%\Kairivum\kairivum.db`
- Widget position and preferences: `%APPDATA%\Kairivum\Kairivum.ini`

To remove it, use **Clear All History** in the History tab, or delete both folders after quitting. See [docs/release.md](docs/release.md) for details and known limitations.

## Credits

The logo, icons and sounds were made for this project and are covered by the MIT license. The wordmark is outlined from the [Cinzel](https://fonts.google.com/specimen/Cinzel) typeface (SIL Open Font License). The app uses the fonts that come with Windows and does not bundle any fonts.

## License

[MIT](LICENSE)
