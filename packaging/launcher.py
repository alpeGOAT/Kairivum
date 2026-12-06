"""Frozen-bundle entry point for PyInstaller."""

from __future__ import annotations

import sys

from kairivum.app import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
