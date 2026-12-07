"""Windows DWM dark/black native title-bar helper."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QWidget

DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1 = 19
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

# Windows COLORREF format: 0x00BBGGRR
CAPTION_COLOR_BLACK = 0x00000000
BORDER_COLOR_DARK = 0x00222222
TEXT_COLOR_MUTED = 0x00888888


def apply_dark_title_bar(widget: QWidget) -> bool:
    """Apply a pure-black Windows 10/11 native title bar to a top-level widget.

    Returns True when the Windows DWM dark-mode attribute succeeded, False
    otherwise (e.g. non-Windows platforms or headless test runs).
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        hwnd = int(widget.winId())
        if not hwnd:
            return False

        dwmapi = ctypes.windll.dwmapi
        set_attr = dwmapi.DwmSetWindowAttribute

        dark = ctypes.c_int(1)
        hr = set_attr(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(DWMWA_USE_IMMERSIVE_DARK_MODE),
            ctypes.byref(dark),
            ctypes.sizeof(dark),
        )
        if hr != 0:
            hr = set_attr(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(DWMWA_USE_IMMERSIVE_DARK_MODE_BEFORE_20H1),
                ctypes.byref(dark),
                ctypes.sizeof(dark),
            )

        # Windows 11 22000+ attributes (silently ignored on Windows 10)
        for attr, value in (
            (DWMWA_CAPTION_COLOR, CAPTION_COLOR_BLACK),
            (DWMWA_TEXT_COLOR, TEXT_COLOR_MUTED),
            (DWMWA_BORDER_COLOR, BORDER_COLOR_DARK),
        ):
            color = ctypes.c_uint32(value)
            set_attr(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(attr),
                ctypes.byref(color),
                ctypes.sizeof(color),
            )

        return hr == 0
    except Exception:
        return False
