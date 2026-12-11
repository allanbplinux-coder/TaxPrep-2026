"""Entry point launcher for the 2026 Local IRS Tax Prep Windows 11 Desktop App."""
from __future__ import annotations

import sys

from app.main import launch_desktop_app

if __name__ == "__main__":
    raise SystemExit(launch_desktop_app(headless_check=("--headless-check" in sys.argv)))
