"""2026 Qualified Dividends and Capital Gain Tax Worksheet (2026 Draft Instructions p. 41)."""
from __future__ import annotations

from .models import FilingStatus
from .rules_loader import get_tax_rules
from .tables_2026 import lookup_tax_table_or_worksheet


ZERO_PCT_THRESHOLD_2026: dict[FilingStatus, float] = {
    FilingStatus.SINGLE: 49_450.0,
    FilingStatus.MFS: 49_450.0,
    FilingStatus.MFJ: 98_900.0,
    FilingStatus.QSS: 98_900.0,
    FilingStatus.HOH: 66_200.0,
}

FIFTEEN_PCT_THRESHOLD_2026: dict[FilingStatus, float] = {
    FilingStatus.SINGLE: 545_500.0,
    FilingStatus.MFS: 306_850.0,
    FilingStatus.MFJ: 613_700.0,
    FilingStatus.QSS: 613_700.0,
    FilingStatus.HOH: 579_600.0,
}


def compute_qualified_dividends_and_cap_gain_tax(
    taxable_income_15: float,
    qualified_dividends_3a: float,
    line_7a_cap_gain_or_loss: float,
    filing_status: FilingStatus,
    filing_schedule_d: bool = False,
    sch_d_line15: float = 0.0,
    sch_d_line16: float = 0.0,
    tax_year: int = 2026,
) -> float:
    """Compute tax on line 16 using the Qualified Dividends and Capital Gain Tax Worksheet."""
    line1 = max(0.0, taxable_income_15)
    if line1 == 0.0:
        return 0.0

    cg_rules = get_tax_rules(tax_year).get("capital_gains", {})
    zero_thresh = cg_rules.get("zero_pct_threshold", {})
    fifteen_thresh = cg_rules.get("fifteen_pct_threshold", {})

    line2 = max(0.0, qualified_dividends_3a)
    if filing_schedule_d:
        line3 = min(sch_d_line15, sch_d_line16) if (sch_d_line15 > 0 and sch_d_line16 > 0) else 0.0
    else:
        line3 = max(0.0, line_7a_cap_gain_or_loss)

    line4 = line2 + line3
    line5 = max(0.0, line1 - line4)

    line6 = float(zero_thresh.get(filing_status.value, ZERO_PCT_THRESHOLD_2026[filing_status]))
    line7 = min(line1, line6)
    line8 = min(line5, line7)
    line9 = line7 - line8  # taxed at 0%

    line10 = min(line1, line4)
    line11 = line9
    line12 = max(0.0, line10 - line11)

    line13 = float(fifteen_thresh.get(filing_status.value, FIFTEEN_PCT_THRESHOLD_2026[filing_status]))
    line14 = min(line1, line13)
    line15 = line5 + line9
    line16 = max(0.0, line14 - line15)
    line17 = min(line12, line16)
    line18 = line17 * 0.15

    line19 = line9 + line17
    line20 = max(0.0, line10 - line19)
    line21 = line20 * 0.20

    line22 = lookup_tax_table_or_worksheet(line5, filing_status, tax_year=tax_year)
    line23 = line18 + line21 + line22
    line24 = lookup_tax_table_or_worksheet(line1, filing_status, tax_year=tax_year)

    return round(min(line23, line24), 2)
