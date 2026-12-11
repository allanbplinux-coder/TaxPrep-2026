"""Centralized multi-year IRS tax rules and table loader (data/rules_YYYY.json)."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from app.config import DATA_DIR


DEFAULT_TAX_YEAR = 2026


def get_supported_tax_years() -> list[int]:
    """Return sorted list of tax years with bundled rules_<year>.json files."""
    years: list[int] = []
    if DATA_DIR.exists():
        for p in DATA_DIR.glob("rules_*.json"):
            m = re.match(r"^rules_(\d{4})\.json$", p.name)
            if m:
                years.append(int(m.group(1)))
    if DEFAULT_TAX_YEAR not in years:
        years.append(DEFAULT_TAX_YEAR)
    return sorted(set(years))


@lru_cache(maxsize=16)
def get_tax_rules(tax_year: int = DEFAULT_TAX_YEAR) -> dict[str, Any]:
    """Load annual IRS rules dictionary for the given tax year (fallback to 2026)."""
    target = DATA_DIR / f"rules_{int(tax_year)}.json"
    if not target.exists():
        target = DATA_DIR / f"rules_{DEFAULT_TAX_YEAR}.json"
    return json.loads(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=16)
def get_tax_tables(tax_year: int = DEFAULT_TAX_YEAR) -> dict[str, Any]:
    """Load Tax Table and EIC Table JSON configured for the given tax year."""
    rules = get_tax_rules(tax_year)
    fname = rules.get("tax_tables_file") or f"tax_tables_{DEFAULT_TAX_YEAR}.json"
    target = DATA_DIR / fname
    if not target.exists():
        target = DATA_DIR / f"tax_tables_{DEFAULT_TAX_YEAR}.json"
    return json.loads(target.read_text(encoding="utf-8"))
