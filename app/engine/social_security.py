"""2026 Social Security Benefits Worksheet (Form 1040 Instructions p. 35)."""
from __future__ import annotations

from .models import FilingStatus


def compute_taxable_social_security(
    ssa_box5_total: float,
    other_taxable_income_sum: float,  # Form 1040 lines 1z, 2b, 3b, 4b, 5b, 7a, 8
    tax_exempt_interest_2a: float,
    sch1_adjustments_sum: float,  # Schedule 1 lines 11-20, 23, and 25
    filing_status: FilingStatus,
    mfs_lived_apart_all_year: bool = False,
) -> float:
    """Calculate Form 1040 line 6b taxable social security benefits using the 2026 worksheet."""
    line1 = max(0.0, ssa_box5_total)
    if line1 == 0.0:
        return 0.0

    line2 = 0.50 * line1
    line5 = line2 + other_taxable_income_sum + tax_exempt_interest_2a
    line6 = max(0.0, sch1_adjustments_sum)

    if line6 >= line5:
        return 0.0
    line7 = line5 - line6

    if filing_status == FilingStatus.MFS and not mfs_lived_apart_all_year:
        line16 = 0.85 * line7
    else:
        line8 = 32_000.0 if filing_status == FilingStatus.MFJ else 25_000.0
        if line8 >= line7:
            return 0.0
        line9 = line7 - line8
        line10 = 12_000.0 if filing_status == FilingStatus.MFJ else 9_000.0
        line11 = max(0.0, line9 - line10)
        line12 = min(line9, line10)
        line13 = 0.5 * line12
        line14 = min(line2, line13)
        line15 = 0.85 * line11
        line16 = line14 + line15

    line17 = 0.85 * line1
    return round(min(line16, line17), 2)
