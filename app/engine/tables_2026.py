"""Official 2026 IRS Tax Tables, Tax Computation Worksheet, Rate Schedules, and EIC Table."""
from __future__ import annotations

from typing import Literal

from .models import FilingStatus
from .rules_loader import get_tax_rules, get_tax_tables


# 2026 Tax Computation Worksheet (Publication 1040 / Draft 2026 Instructions p. 84)
# For taxable income >= $100,000: (threshold_max_exclusive_or_inclusive, rate, subtraction_amount)
# Note: Tax Computation Worksheet uses "At least $100,000 but not over X", then "Over X but not over Y"
TAX_COMPUTATION_WORKSHEET_2026: dict[FilingStatus, list[tuple[float, float, float]]] = {
    FilingStatus.SINGLE: [
        (105_700.0, 0.22, 5_288.00),
        (201_775.0, 0.24, 7_402.00),
        (256_225.0, 0.32, 23_544.00),
        (640_600.0, 0.35, 31_230.75),
        (float("inf"), 0.37, 44_042.75),
    ],
    FilingStatus.MFJ: [
        (100_800.0, 0.12, 496.00),
        (211_400.0, 0.22, 10_576.00),
        (403_550.0, 0.24, 14_804.00),
        (512_450.0, 0.32, 47_088.00),
        (768_700.0, 0.35, 62_461.50),
        (float("inf"), 0.37, 77_835.50),
    ],
    FilingStatus.QSS: [
        (100_800.0, 0.12, 496.00),
        (211_400.0, 0.22, 10_576.00),
        (403_550.0, 0.24, 14_804.00),
        (512_450.0, 0.32, 47_088.00),
        (768_700.0, 0.35, 62_461.50),
        (float("inf"), 0.37, 77_835.50),
    ],
    FilingStatus.MFS: [
        (105_700.0, 0.22, 5_288.00),
        (201_775.0, 0.24, 7_402.00),
        (256_225.0, 0.32, 23_544.00),
        (384_350.0, 0.35, 31_230.75),
        (float("inf"), 0.37, 38_917.75),
    ],
    FilingStatus.HOH: [
        (105_700.0, 0.22, 7_099.00),
        (201_750.0, 0.24, 9_213.00),
        (256_200.0, 0.32, 25_353.00),
        (640_600.0, 0.35, 33_039.00),
        (float("inf"), 0.37, 45_851.00),
    ],
}

# 2026 Tax Rate Schedules (Form 1040-ES p. 10) for full progressive rate formula
TAX_RATE_SCHEDULES_2026: dict[FilingStatus, list[tuple[float, float, float, float]]] = {
    # (over, not_over, base_tax, rate)
    FilingStatus.SINGLE: [
        (0.0, 12_400.0, 0.0, 0.10),
        (12_400.0, 50_400.0, 1_240.00, 0.12),
        (50_400.0, 105_700.0, 5_800.00, 0.22),
        (105_700.0, 201_775.0, 17_966.00, 0.24),
        (201_775.0, 256_225.0, 41_024.00, 0.32),
        (256_225.0, 640_600.0, 58_448.00, 0.35),
        (640_600.0, float("inf"), 192_979.25, 0.37),
    ],
    FilingStatus.MFJ: [
        (0.0, 24_800.0, 0.0, 0.10),
        (24_800.0, 100_800.0, 2_480.00, 0.12),
        (100_800.0, 211_400.0, 11_600.00, 0.22),
        (211_400.0, 403_550.0, 35_932.00, 0.24),
        (403_550.0, 512_450.0, 82_048.00, 0.32),
        (512_450.0, 768_700.0, 116_896.00, 0.35),
        (768_700.0, float("inf"), 206_583.50, 0.37),
    ],
    FilingStatus.QSS: [
        (0.0, 24_800.0, 0.0, 0.10),
        (24_800.0, 100_800.0, 2_480.00, 0.12),
        (100_800.0, 211_400.0, 11_600.00, 0.22),
        (211_400.0, 403_550.0, 35_932.00, 0.24),
        (403_550.0, 512_450.0, 82_048.00, 0.32),
        (512_450.0, 768_700.0, 116_896.00, 0.35),
        (768_700.0, float("inf"), 206_583.50, 0.37),
    ],
    FilingStatus.MFS: [
        (0.0, 12_400.0, 0.0, 0.10),
        (12_400.0, 50_400.0, 1_240.00, 0.12),
        (50_400.0, 105_700.0, 5_800.00, 0.22),
        (105_700.0, 201_775.0, 17_966.00, 0.24),
        (201_775.0, 256_225.0, 41_024.00, 0.32),
        (256_225.0, 384_350.0, 58_448.00, 0.35),
        (384_350.0, float("inf"), 103_291.75, 0.37),
    ],
    FilingStatus.HOH: [
        (0.0, 17_700.0, 0.0, 0.10),
        (17_700.0, 67_450.0, 1_770.00, 0.12),
        (67_450.0, 105_700.0, 7_740.00, 0.22),
        (105_700.0, 201_750.0, 16_155.00, 0.24),
        (201_750.0, 256_200.0, 39_207.00, 0.32),
        (256_200.0, 640_600.0, 56_631.00, 0.35),
        (640_600.0, float("inf"), 191_171.00, 0.37),
    ],
}


def _get_worksheet_rows(filing_status: FilingStatus, tax_year: int = 2026) -> list[tuple[float, float, float]]:
    ws = get_tax_rules(tax_year).get("tax_computation_worksheet", {})
    rows = ws.get(filing_status.value)
    if rows:
        return [(float("inf") if u is None else float(u), float(r), float(s)) for u, r, s in rows]
    return TAX_COMPUTATION_WORKSHEET_2026[filing_status]


def _get_rate_schedule_rows(filing_status: FilingStatus, tax_year: int = 2026) -> list[tuple[float, float, float, float]]:
    rs = get_tax_rules(tax_year).get("tax_rate_schedules", {})
    rows = rs.get(filing_status.value)
    if rows:
        return [(float(o), float("inf") if no is None else float(no), float(b), float(r)) for o, no, b, r in rows]
    return TAX_RATE_SCHEDULES_2026[filing_status]


def lookup_tax_table_or_worksheet(
    taxable_income: float,
    filing_status: FilingStatus,
    tax_year: int = 2026,
) -> float:
    """Compute regular tax using Tax Table (<$100,000) or Tax Computation Worksheet (>=$100,000)."""
    if taxable_income <= 0:
        return 0.0

    if taxable_income < 100_000.0:
        rows = get_tax_tables(tax_year)["tax_table"]
        # Binary search for row where lo <= taxable_income < hi
        lo_idx, hi_idx = 0, len(rows) - 1
        col_key: Literal["single", "mfj", "mfs", "hoh"] = (
            "mfj" if filing_status in (FilingStatus.MFJ, FilingStatus.QSS)
            else "mfs" if filing_status == FilingStatus.MFS
            else "hoh" if filing_status == FilingStatus.HOH
            else "single"
        )
        while lo_idx <= hi_idx:
            mid = (lo_idx + hi_idx) // 2
            row = rows[mid]
            if row["lo"] <= taxable_income < row["hi"]:
                return float(row[col_key])
            elif taxable_income < row["lo"]:
                hi_idx = mid - 1
            else:
                lo_idx = mid + 1

    for upper, rate, subtract in _get_worksheet_rows(filing_status, tax_year):
        if taxable_income <= upper:
            return round(taxable_income * rate - subtract, 2)
    return 0.0


def compute_tax_from_rate_schedule(
    taxable_income: float,
    filing_status: FilingStatus,
    tax_year: int = 2026,
) -> float:
    """Compute tax from Form 1040-ES Tax Rate Schedules (used for estimated tax)."""
    if taxable_income <= 0:
        return 0.0
    for over, not_over, base_tax, rate in _get_rate_schedule_rows(filing_status, tax_year):
        if taxable_income <= not_over:
            return round(base_tax + (taxable_income - over) * rate, 2)
    return 0.0


def lookup_eic_table(
    amount: float,
    is_mfj: bool,
    num_children: int,
    tax_year: int = 2026,
) -> float:
    """Look up Earned Income Credit from the EIC Table for tax_year."""
    if amount < 1.0:
        return 0.0
    children_idx = min(max(int(num_children), 0), 3)
    rules = get_tax_rules(tax_year)
    cutoff = float(rules.get("eic", {}).get("table_max_cutoff", 70_250.0))
    if amount >= cutoff:
        return 0.0

    rows = get_tax_tables(tax_year)["eic_table"]
    group_key = "mfj" if is_mfj else "s"

    # Binary search on lo <= amount < hi
    lo_idx, hi_idx = 0, len(rows) - 1
    while lo_idx <= hi_idx:
        mid = (lo_idx + hi_idx) // 2
        row = rows[mid]
        if row["lo"] <= amount < row["hi"]:
            val = row[group_key][children_idx]
            if isinstance(val, int):
                return float(val)
            # Handle exact IRS footnote phaseout endpoints (* and **)
            lo_val = row["lo"]
            if not is_mfj:
                if children_idx == 0 and lo_val == 19500:
                    return 2.0 if amount < 19540 else 0.0
                if children_idx == 1 and lo_val == 51550:
                    return 3.0 if amount < 51593 else 0.0
                if children_idx == 2 and lo_val == 58600:
                    return 3.0 if amount < 58629 else 0.0
                if children_idx == 3 and lo_val == 62950:
                    return 2.0 if amount < 62974 else 0.0
            else:
                if children_idx == 0 and lo_val == 26800:
                    return 1.0 if amount < 26820 else 0.0
                if children_idx == 1 and lo_val == 58850:
                    return 1.0 if amount < 58863 else 0.0
                if children_idx == 2 and lo_val == 65850:
                    return 5.0 if amount < 65899 else 0.0
                if children_idx == 3 and lo_val == 70200:
                    return 5.0 if amount < 70244 else 0.0
            return 0.0
        elif amount < row["lo"]:
            hi_idx = mid - 1
        else:
            lo_idx = mid + 1
    return 0.0
