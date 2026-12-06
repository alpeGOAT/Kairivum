"""Resource path resolution for development and PyInstaller bundles.

Missing optional design assets (logo, icons, font, sound) are tolerated and
reported as ``None`` so the application can run with neutral placeholders.
"""

from __future__ import annotations

import sys
from pathlib import Path


def package_root() -> Path:
    """Return the ``kairivum`` package directory in dev or frozen builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "kairivum"
        if bundled.exists():
            return bundled
    return Path(__file__).resolve().parent.parent


def assets_root() -> Path:
    """Return the local assets root directory (may not exist before assets are supplied)."""
    return package_root() / "assets"


def find_optional_asset(category: str, filename: str) -> Path | None:
    """Return the path to an optional asset if it exists, otherwise ``None``."""
    candidate = assets_root() / category / filename
    return candidate if candidate.is_file() else None


def stylesheet_path() -> Path:
    """Return the path to the shared QSS stylesheet."""
    return package_root() / "ui" / "styles.qss"


def load_stylesheet() -> str:
    """Load the shared QSS stylesheet, returning an empty string if unavailable."""
    path = stylesheet_path()
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")
