"""Exact PDF coordinate specifications for all 2026 IRS PDF templates."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


Align = Literal["left", "right", "center"]


@dataclass(frozen=True)
class FieldSpec:
    page: int
    x0: float
    y_top: float
    x1: float
    height: float = 11.5
    align: Align = "left"
    font_size: float = 9.0


@dataclass(frozen=True)
class CheckSpec:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float


def format_ssn(ssn: str) -> str:
    digits = "".join(ch for ch in (ssn or "") if ch.isdigit())
    if len(digits) == 9:
        return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"
    return (ssn or "").strip()


def format_amount(value: float, whole_dollars: bool = True, show_zero: bool = False) -> str:
    if abs(value) < 0.005:
        return "0" if show_zero else ""
    neg = value < 0
    mag = abs(value)
    if whole_dollars:
        txt = f"{int(round(mag)):,}"
    else:
        txt = f"{mag:,.2f}"
    return f"({txt})" if neg else txt


# ==============================================================================
# FORM 1040 (2026) - Page 0 & Page 1
# ==============================================================================
F1040_TEXT: dict[str, FieldSpec] = {
    # Header Name & Address (Page 0)
    "tp_first_mi": FieldSpec(0, 37, 94.0, 250, 14, "left", 9.0),
    "tp_last": FieldSpec(0, 257, 94.0, 466, 14, "left", 9.0),
    "tp_ssn": FieldSpec(0, 474, 94.0, 574, 14, "center", 9.5),
    "sp_first_mi": FieldSpec(0, 37, 118.0, 250, 14, "left", 9.0),
    "sp_last": FieldSpec(0, 257, 118.0, 466, 14, "left", 9.0),
    "sp_ssn": FieldSpec(0, 474, 118.0, 574, 14, "center", 9.5),
    "street": FieldSpec(0, 37, 142.0, 415, 14, "left", 9.0),
    "apt": FieldSpec(0, 422, 142.0, 465, 14, "left", 9.0),
    "city": FieldSpec(0, 37, 166.0, 330, 14, "left", 9.0),
    "state": FieldSpec(0, 336, 166.0, 394, 14, "center", 9.0),
    "zip": FieldSpec(0, 401, 166.0, 465, 14, "left", 9.0),
    "foreign_country": FieldSpec(0, 37, 190.0, 222, 14, "left", 8.5),
    "foreign_province": FieldSpec(0, 228, 190.0, 394, 14, "left", 8.5),
    "foreign_postal": FieldSpec(0, 400, 190.0, 465, 14, "left", 8.5),
    "mfs_spouse_name": FieldSpec(0, 444, 212.5, 574, 10, "left", 8.0),
    "hoh_child_name": FieldSpec(0, 392, 231.0, 574, 10, "left", 8.0),
    "nra_spouse_name": FieldSpec(0, 354, 252.0, 574, 10, "left", 8.0),

    # Page 0 Income Lines
    "1a": FieldSpec(0, 506, 451.0, 573, 11.5, "right", 9.0),
    "1b": FieldSpec(0, 506, 463.0, 573, 11.5, "right", 9.0),
    "1c": FieldSpec(0, 506, 475.0, 573, 11.5, "right", 9.0),
    "1d": FieldSpec(0, 506, 487.0, 573, 11.5, "right", 9.0),
    "1e": FieldSpec(0, 506, 499.0, 573, 11.5, "right", 9.0),
    "1f": FieldSpec(0, 506, 511.0, 573, 11.5, "right", 9.0),
    "1g": FieldSpec(0, 506, 523.0, 573, 11.5, "right", 9.0),
    "1h": FieldSpec(0, 506, 535.0, 573, 11.5, "right", 9.0),
    "1i": FieldSpec(0, 412, 547.0, 480, 11.5, "right", 9.0),
    "1z": FieldSpec(0, 506, 559.0, 573, 11.5, "right", 9.0),
    "2a": FieldSpec(0, 253, 571.0, 322, 11.5, "right", 9.0),
    "2b": FieldSpec(0, 506, 571.0, 573, 11.5, "right", 9.0),
    "3a": FieldSpec(0, 253, 583.0, 322, 11.5, "right", 9.0),
    "3b": FieldSpec(0, 506, 583.0, 573, 11.5, "right", 9.0),
    "4a": FieldSpec(0, 253, 607.0, 322, 11.5, "right", 9.0),
    "4b": FieldSpec(0, 506, 607.0, 573, 11.5, "right", 9.0),
    "5a": FieldSpec(0, 253, 631.0, 322, 11.5, "right", 9.0),
    "5b": FieldSpec(0, 506, 631.0, 573, 11.5, "right", 9.0),
    "6a": FieldSpec(0, 253, 655.0, 322, 11.5, "right", 9.0),
    "6b": FieldSpec(0, 506, 655.0, 573, 11.5, "right", 9.0),
    "7a": FieldSpec(0, 506, 691.0, 573, 11.5, "right", 9.0),
    "8": FieldSpec(0, 506, 715.0, 573, 11.5, "right", 9.0),
    "9": FieldSpec(0, 506, 727.0, 573, 11.5, "right", 9.0),
    "10": FieldSpec(0, 506, 739.0, 573, 11.5, "right", 9.0),
    "11a": FieldSpec(0, 506, 751.0, 573, 11.5, "right", 9.0),

    # Page 1 Tax, Credits, Payments, Refund/Owe
    "11b": FieldSpec(1, 506, 37.0, 573, 11.5, "right", 9.0),
    "12e": FieldSpec(1, 506, 97.0, 573, 11.5, "right", 9.0),
    "12f": FieldSpec(1, 506, 109.0, 573, 11.5, "right", 9.0),
    "13a": FieldSpec(1, 506, 121.0, 573, 11.5, "right", 9.0),
    "13b": FieldSpec(1, 506, 133.0, 573, 11.5, "right", 9.0),
    "14": FieldSpec(1, 506, 145.0, 573, 11.5, "right", 9.0),
    "15": FieldSpec(1, 506, 157.0, 573, 11.5, "right", 9.0),
    "16": FieldSpec(1, 506, 169.0, 573, 11.5, "right", 9.0),
    "17": FieldSpec(1, 506, 181.0, 573, 11.5, "right", 9.0),
    "18": FieldSpec(1, 506, 193.0, 573, 11.5, "right", 9.0),
    "19": FieldSpec(1, 506, 205.0, 573, 11.5, "right", 9.0),
    "20": FieldSpec(1, 506, 217.0, 573, 11.5, "right", 9.0),
    "21": FieldSpec(1, 506, 229.0, 573, 11.5, "right", 9.0),
    "22": FieldSpec(1, 506, 241.0, 573, 11.5, "right", 9.0),
    "23": FieldSpec(1, 506, 253.0, 573, 11.5, "right", 9.0),
    "24a": FieldSpec(1, 506, 265.0, 573, 11.5, "right", 9.0),
    "24b": FieldSpec(1, 506, 277.0, 573, 11.5, "right", 9.0),
    "24c": FieldSpec(1, 506, 289.0, 573, 11.5, "right", 9.0),
    "25a": FieldSpec(1, 412, 313.0, 480, 11.5, "right", 9.0),
    "25b": FieldSpec(1, 412, 325.0, 480, 11.5, "right", 9.0),
    "25c": FieldSpec(1, 412, 337.0, 480, 11.5, "right", 9.0),
    "25d": FieldSpec(1, 506, 349.0, 573, 11.5, "right", 9.0),
    "26": FieldSpec(1, 506, 361.0, 573, 11.5, "right", 9.0),
    "27a": FieldSpec(1, 412, 391.0, 480, 11.5, "right", 9.0),
    "28": FieldSpec(1, 412, 427.0, 480, 11.5, "right", 9.0),
    "29": FieldSpec(1, 412, 439.0, 480, 11.5, "right", 9.0),
    "30": FieldSpec(1, 412, 451.0, 480, 11.5, "right", 9.0),
    "31": FieldSpec(1, 412, 463.0, 480, 11.5, "right", 9.0),
    "32a": FieldSpec(1, 412, 475.0, 480, 11.5, "right", 9.0),
    "32b": FieldSpec(1, 412, 487.0, 480, 11.5, "right", 9.0),
    "32c": FieldSpec(1, 506, 499.0, 573, 11.5, "right", 9.0),
    "33": FieldSpec(1, 506, 511.0, 573, 11.5, "right", 9.0),
    "34": FieldSpec(1, 506, 523.0, 573, 11.5, "right", 9.0),
    "35a": FieldSpec(1, 506, 535.0, 573, 11.5, "right", 9.0),
    "35b_routing": FieldSpec(1, 184, 547.0, 316, 11.5, "left", 9.0),
    "35d_account": FieldSpec(1, 184, 559.0, 475, 11.5, "left", 9.0),
    "36": FieldSpec(1, 412, 571.0, 480, 11.5, "right", 9.0),
    "37": FieldSpec(1, 506, 583.0, 573, 11.5, "right", 9.0),
    "38": FieldSpec(1, 412, 595.0, 480, 11.5, "right", 9.0),
    # Designee & Sign Here
    "designee_name": FieldSpec(1, 134, 623.0, 295, 11.0, "left", 8.5),
    "designee_phone": FieldSpec(1, 326, 623.0, 424, 11.0, "left", 8.5),
    "designee_pin": FieldSpec(1, 506, 623.0, 574, 11.0, "center", 8.5),
    "tp_occupation": FieldSpec(1, 314, 663.0, 414, 11.0, "left", 8.5),
    "tp_sign_date": FieldSpec(1, 260, 663.5, 309, 11.5, "center", 8.5),
    "tp_ip_pin": FieldSpec(1, 496, 665.0, 573, 10.5, "center", 8.5),
    "sp_occupation": FieldSpec(1, 314, 687.0, 414, 11.0, "left", 8.5),
    "sp_sign_date": FieldSpec(1, 260, 687.5, 309, 11.5, "center", 8.5),
    "sp_ip_pin": FieldSpec(1, 506, 689.0, 573, 10.5, "center", 8.5),
    "phone": FieldSpec(1, 130, 703.5, 255, 10.5, "left", 8.5),
    "email": FieldSpec(1, 310, 703.5, 573, 10.5, "left", 8.5),
}

F1040_CHECKS: dict[str, CheckSpec] = {
    "main_home_us": CheckSpec(0, 568.0, 146.7, 576.0, 154.7),
    "pres_tp": CheckSpec(0, 482.4, 194.5, 490.4, 202.5),
    "pres_sp": CheckSpec(0, 525.6, 194.5, 533.6, 202.5),
    "fs_single": CheckSpec(0, 95.6, 206.0, 103.6, 214.0),
    "fs_mfj": CheckSpec(0, 138.8, 206.0, 146.8, 214.0),
    "fs_mfs": CheckSpec(0, 311.6, 206.0, 319.6, 214.0),
    "fs_hoh": CheckSpec(0, 95.6, 219.5, 103.6, 227.5),
    "fs_qss": CheckSpec(0, 95.6, 232.0, 103.6, 240.0),
    "elect_nra": CheckSpec(0, 187.2, 253.5, 195.2, 261.5),
    "digital_yes": CheckSpec(0, 518.4, 272.0, 526.4, 280.0),
    "digital_no": CheckSpec(0, 554.4, 272.0, 562.4, 280.0),
    "auth_tp_yes": CheckSpec(0, 165.6, 295.5, 173.6, 303.5),
    "auth_tp_no": CheckSpec(0, 198.0, 295.5, 206.0, 303.5),
    "auth_sp_yes": CheckSpec(0, 273.6, 295.5, 281.6, 303.5),
    "auth_sp_no": CheckSpec(0, 306.0, 295.5, 314.0, 303.5),
    "deps_over_4": CheckSpec(0, 79.7, 377.5, 87.7, 385.5),
    "sep_spouses_eic": CheckSpec(0, 95.6, 433.5, 103.6, 441.5),
    "4c_rollover": CheckSpec(0, 298.2, 620.5, 306.2, 628.5),
    "4c_qcd": CheckSpec(0, 363.0, 620.5, 371.0, 628.5),
    "4c_hfd": CheckSpec(0, 413.4, 620.5, 421.4, 628.5),
    "5c_rollover": CheckSpec(0, 298.2, 644.5, 306.2, 652.5),
    "5c_pso": CheckSpec(0, 363.0, 644.5, 371.0, 652.5),
    "6c_lump_sum": CheckSpec(0, 467.2, 668.0, 475.2, 676.0),
    "6d_mfs_apart": CheckSpec(0, 467.2, 680.0, 475.2, 688.0),
    "7b_no_sch_d": CheckSpec(0, 153.2, 704.5, 161.2, 712.5),
    # Page 1
    "12a_tp_dep": CheckSpec(1, 203.6, 50.0, 211.6, 58.0),
    "12a_sp_dep": CheckSpec(1, 304.4, 50.0, 312.4, 58.0),
    "12b_sp_item": CheckSpec(1, 115.2, 62.0, 123.2, 70.0),
    "12c_dual": CheckSpec(1, 318.8, 62.0, 326.8, 70.0),
    "12d_tp_65": CheckSpec(1, 153.2, 74.0, 161.2, 82.0),
    "12d_tp_blind": CheckSpec(1, 304.4, 74.0, 312.4, 82.0),
    "12d_sp_65": CheckSpec(1, 153.2, 86.0, 161.2, 94.0),
    "12d_sp_blind": CheckSpec(1, 304.4, 86.0, 312.4, 94.0),
    "27c_no_eic": CheckSpec(1, 373.6, 416.0, 381.6, 424.0),
    "35c_checking": CheckSpec(1, 377.4, 548.0, 385.4, 556.0),
    "35c_savings": CheckSpec(1, 435.0, 548.0, 443.0, 556.0),
    "designee_yes": CheckSpec(1, 432.0, 607.7, 440.0, 615.7),
    "designee_no": CheckSpec(1, 540.0, 607.7, 548.0, 615.7),
}

# Dependent table columns on Form 1040 p0 (up to 4 columns)
F1040_DEP_COLS_X0 = [145.5, 253.5, 361.5, 469.5]  # 106pt col width
F1040_DEP_ROWS_Y = {
    "first_name": 318.5,
    "last_name": 330.5,
    "ssn": 342.5,
    "relationship": 354.5,
}
F1040_DEP_CHECKS: list[dict[str, CheckSpec]] = [
    {
        "lived_yes": CheckSpec(0, 169.6, 368.0, 177.6, 376.0),
        "in_us": CheckSpec(0, 169.6, 380.0, 177.6, 388.0),
        "student": CheckSpec(0, 148.0, 392.0, 156.0, 400.0),
        "disabled": CheckSpec(0, 198.4, 392.0, 206.4, 400.0),
        "ctc": CheckSpec(0, 148.0, 413.0, 156.0, 421.0),
        "odc": CheckSpec(0, 198.4, 413.0, 206.4, 421.0),
    },
    {
        "lived_yes": CheckSpec(0, 277.6, 368.0, 285.6, 376.0),
        "in_us": CheckSpec(0, 277.6, 380.0, 285.6, 388.0),
        "student": CheckSpec(0, 256.0, 392.0, 264.0, 400.0),
        "disabled": CheckSpec(0, 306.4, 392.0, 314.4, 400.0),
        "ctc": CheckSpec(0, 256.0, 413.0, 264.0, 421.0),
        "odc": CheckSpec(0, 306.4, 413.0, 314.4, 421.0),
    },
    {
        "lived_yes": CheckSpec(0, 385.6, 368.0, 393.6, 376.0),
        "in_us": CheckSpec(0, 385.6, 380.0, 393.6, 388.0),
        "student": CheckSpec(0, 364.0, 392.0, 372.0, 400.0),
        "disabled": CheckSpec(0, 414.4, 392.0, 422.4, 400.0),
        "ctc": CheckSpec(0, 364.0, 413.0, 372.0, 421.0),
        "odc": CheckSpec(0, 414.4, 413.0, 422.4, 421.0),
    },
    {
        "lived_yes": CheckSpec(0, 493.6, 368.0, 501.6, 376.0),
        "in_us": CheckSpec(0, 493.6, 380.0, 501.6, 388.0),
        "student": CheckSpec(0, 472.0, 392.0, 480.0, 400.0),
        "disabled": CheckSpec(0, 522.4, 392.0, 530.4, 400.0),
        "ctc": CheckSpec(0, 472.0, 413.0, 480.0, 421.0),
        "odc": CheckSpec(0, 522.4, 413.0, 530.4, 421.0),
    },
]

# ==============================================================================
# SCHEDULE 1 (2026) - Page 0 & Page 1
# ==============================================================================
SCH1_TEXT: dict[str, FieldSpec] = {
    "header_name": FieldSpec(0, 37, 94.0, 444, 13, "left", 9.0),
    "header_ssn": FieldSpec(0, 452, 94.0, 574, 13, "center", 9.0),
    "top_1099k": FieldSpec(0, 466, 120.5, 572, 11.5, "right", 9.0),
    "1": FieldSpec(0, 506, 174.0, 573, 11.5, "right", 9.0),
    "2a": FieldSpec(0, 506, 186.0, 573, 11.5, "right", 9.0),
    "2b_date": FieldSpec(0, 336, 198.0, 476, 11.5, "left", 8.5),
    "3": FieldSpec(0, 506, 210.0, 573, 11.5, "right", 9.0),
    "4": FieldSpec(0, 506, 222.0, 573, 11.5, "right", 9.0),
    "5": FieldSpec(0, 506, 234.0, 573, 11.5, "right", 9.0),
    "6": FieldSpec(0, 506, 246.0, 573, 11.5, "right", 9.0),
    "7_repaid": FieldSpec(0, 235, 270.0, 340, 11.5, "right", 8.5),
    "7": FieldSpec(0, 506, 270.0, 573, 11.5, "right", 9.0),
    "8a": FieldSpec(0, 412, 294.0, 480, 11.5, "right", 9.0),
    "8b": FieldSpec(0, 412, 306.0, 480, 11.5, "right", 9.0),
    "8c": FieldSpec(0, 412, 318.0, 480, 11.5, "right", 9.0),
    "8d": FieldSpec(0, 412, 330.0, 480, 11.5, "right", 9.0),
    "8e": FieldSpec(0, 412, 342.0, 480, 11.5, "right", 9.0),
    "8f": FieldSpec(0, 412, 354.0, 480, 11.5, "right", 9.0),
    "8g": FieldSpec(0, 412, 366.0, 480, 11.5, "right", 9.0),
    "8h": FieldSpec(0, 412, 378.0, 480, 11.5, "right", 9.0),
    "8i": FieldSpec(0, 412, 390.0, 480, 11.5, "right", 9.0),
    "8j": FieldSpec(0, 412, 402.0, 480, 11.5, "right", 9.0),
    "8k": FieldSpec(0, 412, 414.0, 480, 11.5, "right", 9.0),
    "8l": FieldSpec(0, 412, 438.0, 480, 11.5, "right", 9.0),
    "8m": FieldSpec(0, 412, 450.0, 480, 11.5, "right", 9.0),
    "8r": FieldSpec(0, 412, 510.0, 480, 11.5, "right", 9.0),
    "8s": FieldSpec(0, 412, 534.0, 480, 11.5, "right", 9.0),
    "8t": FieldSpec(0, 412, 558.0, 480, 11.5, "right", 9.0),
    "8v": FieldSpec(0, 412, 594.0, 480, 11.5, "right", 9.0),
    "8z_desc": FieldSpec(0, 66, 618.0, 384, 11.5, "left", 8.0),
    "8z": FieldSpec(0, 412, 630.0, 480, 11.5, "right", 9.0),
    "9": FieldSpec(0, 506, 642.0, 573, 11.5, "right", 9.0),
    "10": FieldSpec(0, 506, 666.0, 573, 11.5, "right", 9.0),
    # Page 1 Part II
    "11": FieldSpec(1, 506, 60.0, 573, 11.5, "right", 9.0),
    "12": FieldSpec(1, 506, 84.0, 573, 11.5, "right", 9.0),
    "13": FieldSpec(1, 506, 96.0, 573, 11.5, "right", 9.0),
    "14": FieldSpec(1, 506, 120.0, 573, 11.5, "right", 9.0),
    "15": FieldSpec(1, 506, 132.0, 573, 11.5, "right", 9.0),
    "16": FieldSpec(1, 506, 144.0, 573, 11.5, "right", 9.0),
    "17": FieldSpec(1, 506, 156.0, 573, 11.5, "right", 9.0),
    "18": FieldSpec(1, 506, 168.0, 573, 11.5, "right", 9.0),
    "19a": FieldSpec(1, 506, 180.0, 573, 11.5, "right", 9.0),
    "19b_ssn": FieldSpec(1, 210, 192.0, 476, 11.5, "left", 8.5),
    "19c_date": FieldSpec(1, 336, 204.0, 476, 11.5, "left", 8.5),
    "20": FieldSpec(1, 506, 228.0, 573, 11.5, "right", 9.0),
    "21": FieldSpec(1, 506, 240.0, 573, 11.5, "right", 9.0),
    "23": FieldSpec(1, 506, 264.0, 573, 11.5, "right", 9.0),
    "24a": FieldSpec(1, 412, 288.0, 480, 11.5, "right", 9.0),
    "24b": FieldSpec(1, 412, 312.0, 480, 11.5, "right", 9.0),
    "24z_desc": FieldSpec(1, 66, 492.0, 384, 11.5, "left", 8.0),
    "24z": FieldSpec(1, 412, 504.0, 480, 11.5, "right", 9.0),
    "25": FieldSpec(1, 506, 516.0, 573, 11.5, "right", 9.0),
    "26": FieldSpec(1, 506, 540.0, 573, 11.5, "right", 9.0),
}

SCH1_CHECKS: dict[str, CheckSpec] = {
    "20_mfs_apart": CheckSpec(1, 185.8, 230.0, 193.8, 238.0),
}

# ==============================================================================
# SCHEDULE 1-A (2026) - Pages 0, 1, 2
# ==============================================================================
SCH1A_TEXT: dict[str, FieldSpec] = {
    "header_name": FieldSpec(0, 37, 94.0, 444, 13, "left", 9.0),
    "header_ssn": FieldSpec(0, 452, 94.0, 574, 13, "center", 9.0),
    # Part I
    "1": FieldSpec(0, 506, 120.0, 573, 11.5, "right", 9.0),
    "2a": FieldSpec(0, 412, 132.0, 480, 11.5, "right", 9.0),
    "2b": FieldSpec(0, 412, 144.0, 480, 11.5, "right", 9.0),
    "2c": FieldSpec(0, 412, 156.0, 480, 11.5, "right", 9.0),
    "2d": FieldSpec(0, 412, 168.0, 480, 11.5, "right", 9.0),
    "2e": FieldSpec(0, 506, 180.0, 573, 11.5, "right", 9.0),
    "3": FieldSpec(0, 506, 192.0, 573, 11.5, "right", 9.0),
    # Part II Tips totals
    "5": FieldSpec(0, 506, 372.0, 573, 11.5, "right", 9.0),
    "7": FieldSpec(0, 506, 630.0, 573, 11.5, "right", 9.0),
    "8": FieldSpec(0, 506, 642.0, 573, 11.5, "right", 9.0),
    "9": FieldSpec(0, 506, 654.0, 573, 11.5, "right", 9.0),
    "10": FieldSpec(0, 506, 666.0, 573, 11.5, "right", 9.0),
    "11": FieldSpec(0, 506, 678.0, 573, 11.5, "right", 9.0),
    "12": FieldSpec(0, 506, 690.0, 573, 11.5, "right", 9.0),
    "13": FieldSpec(0, 506, 714.0, 573, 11.5, "right", 9.0),
    "14": FieldSpec(0, 506, 726.0, 573, 11.5, "right", 9.0),
    "15": FieldSpec(0, 506, 738.0, 573, 11.5, "right", 9.0),
    # Part III Overtime (Page 1)
    "17": FieldSpec(1, 506, 210.0, 573, 11.5, "right", 9.0),
    "19": FieldSpec(1, 506, 348.0, 573, 11.5, "right", 9.0),
    "20": FieldSpec(1, 506, 360.0, 573, 11.5, "right", 9.0),
    "21": FieldSpec(1, 506, 372.0, 573, 11.5, "right", 9.0),
    "22": FieldSpec(1, 506, 384.0, 573, 11.5, "right", 9.0),
    "23": FieldSpec(1, 506, 396.0, 573, 11.5, "right", 9.0),
    "24": FieldSpec(1, 506, 408.0, 573, 11.5, "right", 9.0),
    "25": FieldSpec(1, 506, 432.0, 573, 11.5, "right", 9.0),
    "26": FieldSpec(1, 506, 444.0, 573, 11.5, "right", 9.0),
    "27": FieldSpec(1, 506, 456.0, 573, 11.5, "right", 9.0),
    # Part IV Car Loan Interest & Part V Seniors & Part VI Total (Page 2)
    "28a_vin": FieldSpec(2, 66, 155.0, 428, 11.5, "left", 8.5),
    "28a_ded": FieldSpec(2, 434, 155.0, 500, 11.5, "right", 8.5),
    "28a_int": FieldSpec(2, 506, 155.0, 573, 11.5, "right", 8.5),
    "28b_vin": FieldSpec(2, 66, 239.0, 428, 11.5, "left", 8.5),
    "28b_ded": FieldSpec(2, 434, 239.0, 500, 11.5, "right", 8.5),
    "28b_int": FieldSpec(2, 506, 239.0, 573, 11.5, "right", 8.5),
    "29": FieldSpec(2, 506, 318.0, 573, 11.5, "right", 9.0),
    "30": FieldSpec(2, 506, 330.0, 573, 11.5, "right", 9.0),
    "31": FieldSpec(2, 506, 342.0, 573, 11.5, "right", 9.0),
    "32": FieldSpec(2, 506, 354.0, 573, 11.5, "right", 9.0),
    "33": FieldSpec(2, 506, 366.0, 573, 11.5, "right", 9.0),
    "34": FieldSpec(2, 506, 390.0, 573, 11.5, "right", 9.0),
    "35": FieldSpec(2, 506, 402.0, 573, 11.5, "right", 9.0),
    "36": FieldSpec(2, 506, 426.0, 573, 11.5, "right", 9.0),
    "37": FieldSpec(2, 506, 474.0, 573, 11.5, "right", 9.0),
    "38": FieldSpec(2, 506, 486.0, 573, 11.5, "right", 9.0),
    "39": FieldSpec(2, 506, 498.0, 573, 11.5, "right", 9.0),
    "40": FieldSpec(2, 506, 510.0, 573, 11.5, "right", 9.0),
    "41": FieldSpec(2, 506, 522.0, 573, 11.5, "right", 9.0),
    "42a": FieldSpec(2, 506, 546.0, 573, 11.5, "right", 9.0),
    "42b": FieldSpec(2, 506, 570.0, 573, 11.5, "right", 9.0),
    "43": FieldSpec(2, 506, 582.0, 573, 11.5, "right", 9.0),
    "44": FieldSpec(2, 506, 606.0, 573, 11.5, "right", 9.0),
}

SCH1A_CHECKS: dict[str, CheckSpec] = {
    "28a_orig_yes": CheckSpec(2, 511.2, 188.0, 519.2, 196.0),
    "28a_orig_no": CheckSpec(2, 547.2, 188.0, 555.2, 196.0),
    "28a_us_yes": CheckSpec(2, 511.2, 218.0, 519.2, 226.0),
    "28a_us_no": CheckSpec(2, 547.2, 218.0, 555.2, 226.0),
    "28b_orig_yes": CheckSpec(2, 511.2, 272.0, 519.2, 280.0),
    "28b_orig_no": CheckSpec(2, 547.2, 272.0, 555.2, 280.0),
    "28b_us_yes": CheckSpec(2, 511.2, 302.0, 519.2, 310.0),
    "28b_us_no": CheckSpec(2, 547.2, 302.0, 555.2, 310.0),
}

# ==============================================================================
# SCHEDULE 2 (2026) - Pages 0 & 1
# ==============================================================================
SCH2_TEXT: dict[str, FieldSpec] = {
    "header_name": FieldSpec(0, 37, 94.0, 444, 13, "left", 9.0),
    "header_ssn": FieldSpec(0, 452, 94.0, 574, 13, "center", 9.0),
    "1a": FieldSpec(0, 412, 132.0, 480, 11.5, "right", 9.0),
    "1z": FieldSpec(0, 506, 324.0, 573, 11.5, "right", 9.0),
    "2": FieldSpec(0, 506, 336.0, 573, 11.5, "right", 9.0),
    "3": FieldSpec(0, 506, 348.0, 573, 11.5, "right", 9.0),
    "4": FieldSpec(0, 506, 396.0, 573, 11.5, "right", 9.0),
    "5": FieldSpec(0, 506, 420.0, 573, 11.5, "right", 9.0),
    "6": FieldSpec(0, 506, 432.0, 573, 11.5, "right", 9.0),
    "11": FieldSpec(0, 506, 492.0, 573, 11.5, "right", 9.0),
    # Page 1
    "13z": FieldSpec(1, 412, 144.0, 480, 11.5, "right", 9.0),
    "14": FieldSpec(1, 506, 156.0, 573, 11.5, "right", 9.0),
    "15": FieldSpec(1, 506, 168.0, 573, 11.5, "right", 9.0),
    "16a": FieldSpec(1, 412, 204.0, 480, 11.5, "right", 9.0),
    "16c": FieldSpec(1, 506, 228.0, 573, 11.5, "right", 9.0),
    "17a": FieldSpec(1, 412, 252.0, 480, 11.5, "right", 9.0),
    "17b": FieldSpec(1, 412, 276.0, 480, 11.5, "right", 9.0),
    "17d": FieldSpec(1, 506, 312.0, 573, 11.5, "right", 9.0),
    "20": FieldSpec(1, 506, 396.0, 573, 11.5, "right", 9.0),
    "21": FieldSpec(1, 506, 432.0, 573, 11.5, "right", 9.0),
}

# ==============================================================================
# SCHEDULE 3 (2026) - Page 0
# ==============================================================================
SCH3_TEXT: dict[str, FieldSpec] = {
    "header_name": FieldSpec(0, 37, 94.0, 444, 13, "left", 9.0),
    "header_ssn": FieldSpec(0, 452, 94.0, 574, 13, "center", 9.0),
    "1": FieldSpec(0, 506, 120.0, 573, 11.5, "right", 9.0),
    "2": FieldSpec(0, 506, 132.0, 573, 11.5, "right", 9.0),
    "3": FieldSpec(0, 506, 144.0, 573, 11.5, "right", 9.0),
    "4": FieldSpec(0, 506, 156.0, 573, 11.5, "right", 9.0),
    "6z": FieldSpec(0, 412, 384.0, 480, 11.5, "right", 9.0),
    "7": FieldSpec(0, 506, 396.0, 573, 11.5, "right", 9.0),
    "8": FieldSpec(0, 506, 408.0, 573, 11.5, "right", 9.0),
    "9": FieldSpec(0, 506, 432.0, 573, 11.5, "right", 9.0),
    "10": FieldSpec(0, 506, 444.0, 573, 11.5, "right", 9.0),
    "11": FieldSpec(0, 506, 456.0, 573, 11.5, "right", 9.0),
    "12": FieldSpec(0, 506, 468.0, 573, 11.5, "right", 9.0),
    "13z": FieldSpec(0, 412, 600.0, 480, 11.5, "right", 9.0),
    "14": FieldSpec(0, 506, 612.0, 573, 11.5, "right", 9.0),
    "15": FieldSpec(0, 506, 624.0, 573, 11.5, "right", 9.0),
}

# ==============================================================================
# SCHEDULE A (Form 1040, 2026) - Pages 0 & 1
# ==============================================================================
SCHA_TEXT: dict[str, FieldSpec] = {
    "header_name": FieldSpec(0, 36.0, 94.0, 445.4, 13.5, "left", 9.0),
    "header_ssn": FieldSpec(0, 447.4, 94.0, 576.0, 13.5, "center", 9.0),
    "1": FieldSpec(0, 411.4, 132.0, 481.4, 11.5, "right", 9.0),
    "2": FieldSpec(0, 317.8, 162.0, 387.8, 11.5, "right", 9.0),
    "3": FieldSpec(0, 411.4, 180.0, 481.4, 11.5, "right", 9.0),
    "4": FieldSpec(0, 505.0, 198.0, 576.0, 11.5, "right", 9.0),
    "5a": FieldSpec(0, 411.4, 264.0, 481.4, 11.5, "right", 9.0),
    "5b": FieldSpec(0, 411.4, 282.0, 481.4, 11.5, "right", 9.0),
    "5c": FieldSpec(0, 411.4, 300.0, 481.4, 11.5, "right", 9.0),
    "5d": FieldSpec(0, 411.4, 318.0, 481.4, 11.5, "right", 9.0),
    "5e": FieldSpec(0, 411.4, 378.0, 481.4, 11.5, "right", 9.0),
    "6_desc": FieldSpec(0, 122.4, 408.0, 381.6, 23.5, "left", 8.0),
    "6": FieldSpec(0, 411.4, 420.0, 481.4, 11.5, "right", 9.0),
    "7": FieldSpec(0, 505.0, 438.0, 576.0, 11.5, "right", 9.0),
    "8a": FieldSpec(0, 411.4, 504.0, 481.4, 11.5, "right", 9.0),
    "8b": FieldSpec(0, 411.4, 552.0, 481.4, 11.5, "right", 9.0),
    "8b_desc": FieldSpec(0, 122.4, 564.0, 381.6, 35.5, "left", 8.0),
    "8c": FieldSpec(0, 411.4, 618.0, 481.4, 11.5, "right", 9.0),
    "8d": FieldSpec(0, 411.4, 636.0, 481.4, 11.5, "right", 9.0),
    "8e": FieldSpec(0, 411.4, 654.0, 481.4, 11.5, "right", 9.0),
    "9": FieldSpec(0, 411.4, 672.0, 481.4, 11.5, "right", 9.0),
    "10": FieldSpec(0, 505.0, 690.0, 576.0, 11.5, "right", 9.0),
    # Page 1
    "11": FieldSpec(1, 411.4, 66.0, 481.4, 11.5, "right", 9.0),
    "12": FieldSpec(1, 411.4, 96.0, 481.4, 11.5, "right", 9.0),
    "13": FieldSpec(1, 411.4, 126.0, 481.4, 11.5, "right", 9.0),
    "14": FieldSpec(1, 411.4, 144.0, 481.4, 11.5, "right", 9.0),
    "15": FieldSpec(1, 505.0, 162.0, 576.0, 11.5, "right", 9.0),
    "16": FieldSpec(1, 505.0, 204.0, 576.0, 11.5, "right", 9.0),
    "17b": FieldSpec(1, 411.4, 282.0, 481.4, 11.5, "right", 9.0),
    "17d": FieldSpec(1, 411.4, 318.0, 481.4, 11.5, "right", 9.0),
    "17z": FieldSpec(1, 505.0, 498.0, 576.0, 11.5, "right", 9.0),
    "18": FieldSpec(1, 505.0, 576.0, 576.0, 11.5, "right", 9.0),
}

SCHA_CHECKS: dict[str, CheckSpec] = {
    "5a_sales_tax": CheckSpec(0, 373.6, 265.5, 381.6, 273.5),
    "8_not_all_home": CheckSpec(0, 373.6, 481.0, 381.6, 489.0),
    "18_no": CheckSpec(1, 122.8, 542.0, 130.8, 550.0),
    "18_yes": CheckSpec(1, 122.8, 566.0, 130.8, 574.0),
    "19_elect": CheckSpec(1, 467.2, 607.7, 475.2, 615.7),
}

# ==============================================================================
# FORM 8962 (2026) - Page 0
# ==============================================================================
F8962_TEXT: dict[str, FieldSpec] = {
    "header_name": FieldSpec(0, 36.0, 94.0, 380.6, 13.5, "left", 9.0),
    "header_ssn": FieldSpec(0, 382.6, 94.0, 576.0, 13.5, "center", 9.0),
    "1": FieldSpec(0, 505.0, 132.5, 576.0, 11.0, "right", 9.0),
    "2a": FieldSpec(0, 411.4, 144.0, 481.4, 11.5, "right", 9.0),
    "2b": FieldSpec(0, 411.4, 156.5, 481.4, 11.0, "right", 9.0),
    "3": FieldSpec(0, 505.0, 168.5, 576.0, 11.0, "right", 9.0),
    "4": FieldSpec(0, 505.0, 192.0, 576.0, 11.5, "right", 9.0),
    "5": FieldSpec(0, 505.0, 204.5, 561.6, 11.0, "right", 9.0),
    "7": FieldSpec(0, 504.0, 264.0, 576.0, 12.0, "right", 9.0),
    "8a": FieldSpec(0, 231.4, 288.0, 301.4, 11.5, "right", 9.0),
    "8b": FieldSpec(0, 505.0, 288.0, 576.0, 11.5, "right", 9.0),
    "24": FieldSpec(0, 505.0, 624.5, 576.0, 11.0, "right", 9.0),
    "25": FieldSpec(0, 505.0, 648.0, 576.0, 11.5, "right", 9.0),
    "26": FieldSpec(0, 505.0, 684.0, 576.0, 11.5, "right", 9.0),
    "27": FieldSpec(0, 505.0, 720.0, 576.0, 11.5, "right", 9.0),
}

F8962_TABLE_COLS_X: tuple[tuple[float, float], ...] = (
    (109.0, 179.0),
    (181.0, 258.2),
    (260.2, 337.4),
    (339.4, 416.6),
    (418.6, 495.8),
    (497.8, 576.0),
)

F8962_CHECKS: dict[str, CheckSpec] = {
    "A_mfs": CheckSpec(0, 565.6, 110.2, 573.1, 117.7),
    "4a_ak": CheckSpec(0, 262.2, 194.0, 270.2, 202.0),
    "4b_hi": CheckSpec(0, 319.8, 194.0, 327.8, 202.0),
    "4c_48": CheckSpec(0, 377.4, 194.0, 385.4, 202.0),
    "6_no": CheckSpec(0, 64.8, 230.0, 72.8, 238.0),
    "6_yes": CheckSpec(0, 64.8, 242.0, 72.8, 250.0),
    "9_yes": CheckSpec(0, 64.8, 326.0, 72.8, 334.0),
    "9_no": CheckSpec(0, 64.8, 338.0, 72.8, 346.0),
    "10_yes": CheckSpec(0, 64.8, 362.0, 72.8, 370.0),
    "10_no": CheckSpec(0, 64.8, 374.0, 72.8, 382.0),
}

# ==============================================================================
# FORM W-4 (2026) - Page 0
# ==============================================================================
FW4_TEXT: dict[str, FieldSpec] = {
    "first_mi": FieldSpec(0, 98, 93.0, 271, 13.5, "left", 9.0),
    "last": FieldSpec(0, 279, 93.0, 466, 13.5, "left", 9.0),
    "ssn": FieldSpec(0, 479, 93.0, 574, 13.5, "center", 9.0),
    "address": FieldSpec(0, 98, 117.0, 466, 13.5, "left", 9.0),
    "city_state_zip": FieldSpec(0, 98, 141.0, 466, 13.5, "left", 9.0),
    "3a": FieldSpec(0, 418, 480.0, 480, 11.5, "right", 9.0),
    "3b": FieldSpec(0, 418, 492.0, 480, 11.5, "right", 9.0),
    "3_total": FieldSpec(0, 512, 516.0, 574, 11.5, "right", 9.0),
    "4a": FieldSpec(0, 512, 552.0, 574, 11.5, "right", 9.0),
    "4b": FieldSpec(0, 512, 588.0, 574, 11.5, "right", 9.0),
    "4c": FieldSpec(0, 512, 606.0, 574, 11.5, "right", 9.0),
    "nra_note": FieldSpec(0, 505, 622.0, 574, 11.5, "center", 9.0),
    "emp_sign_date": FieldSpec(0, 463, 688.0, 573, 12.0, "center", 9.0),
}

FW4_CHECKS: dict[str, CheckSpec] = {
    "single_mfs": CheckSpec(0, 115.2, 158.0, 123.2, 166.0),
    "mfj_qss": CheckSpec(0, 115.2, 170.0, 123.2, 178.0),
    "hoh": CheckSpec(0, 115.2, 181.7, 123.2, 189.7),
    "step2c": CheckSpec(0, 564.0, 404.0, 572.0, 412.0),
    "exempt": CheckSpec(0, 564.0, 654.5, 572.0, 662.5),
}

# ==============================================================================
# FORM 1040-ES (2026) - Page 11 (Worksheet) & Pages 13-14 (Vouchers 4, 3, 2, 1)
# ==============================================================================
F1040ES_WS_TEXT: dict[str, FieldSpec] = {
    "1": FieldSpec(11, 506, 60.0, 573, 11.5, "right", 9.0),
    "2a": FieldSpec(11, 506, 72.0, 573, 11.5, "right", 9.0),
    "2b": FieldSpec(11, 506, 120.0, 573, 11.5, "right", 9.0),
    "2c": FieldSpec(11, 506, 144.0, 573, 11.5, "right", 9.0),
    "2d": FieldSpec(11, 506, 156.0, 573, 11.5, "right", 9.0),
    "3": FieldSpec(11, 506, 168.0, 573, 11.5, "right", 9.0),
    "4": FieldSpec(11, 506, 204.0, 573, 11.5, "right", 9.0),
    "5": FieldSpec(11, 506, 216.0, 573, 11.5, "right", 9.0),
    "6": FieldSpec(11, 506, 240.0, 573, 11.5, "right", 9.0),
    "7": FieldSpec(11, 506, 252.0, 573, 11.5, "right", 9.0),
    "8": FieldSpec(11, 506, 264.0, 573, 11.5, "right", 9.0),
    "9": FieldSpec(11, 506, 276.0, 573, 11.5, "right", 9.0),
    "10": FieldSpec(11, 506, 288.0, 573, 11.5, "right", 9.0),
    "11a": FieldSpec(11, 506, 300.0, 573, 11.5, "right", 9.0),
    "11b": FieldSpec(11, 506, 324.0, 573, 11.5, "right", 9.0),
    "11c": FieldSpec(11, 506, 336.0, 573, 11.5, "right", 9.0),
    "12a": FieldSpec(11, 412, 360.0, 480, 11.5, "right", 9.0),
    "12b": FieldSpec(11, 412, 372.0, 480, 11.5, "right", 9.0),
    "12c": FieldSpec(11, 506, 384.0, 573, 11.5, "right", 9.0),
    "13": FieldSpec(11, 506, 468.0, 573, 11.5, "right", 9.0),
    "14a": FieldSpec(11, 412, 492.0, 480, 11.5, "right", 9.0),
    "14b": FieldSpec(11, 412, 540.0, 480, 11.5, "right", 9.0),
    "15": FieldSpec(11, 506, 612.0, 573, 11.5, "right", 9.0),
}


def get_1040es_voucher_specs(voucher_number: int) -> tuple[int, float]:
    """Return (page_index, base_offset_y) for Form 1040-ES Voucher 1..4."""
    # Page 14 holds Voucher 3 (top), Voucher 2 (mid), Voucher 1 (bottom).
    # Page 13 holds Voucher 4 at the exact same y positions as Voucher 1!
    if voucher_number == 4:
        return 13, 504.0
    if voucher_number == 3:
        return 14, 0.0
    if voucher_number == 2:
        return 14, 252.0
    return 14, 504.0


# ==============================================================================
# FORM 4868 (Extension of Time to File) - Page 0 Lower Voucher
# ==============================================================================
F4868_TEXT: dict[str, FieldSpec] = {
    "1_names": FieldSpec(0, 36.0, 658.0, 301.6, 13.5, "left", 8.5),
    "address": FieldSpec(0, 36.0, 682.0, 301.6, 13.5, "left", 8.5),
    "address_line2": FieldSpec(0, 36.0, 695.0, 301.6, 12.5, "left", 8.0),
    "city": FieldSpec(0, 36.0, 718.0, 200.9, 13.5, "left", 8.5),
    "state": FieldSpec(0, 202.4, 718.0, 236.9, 13.5, "center", 8.5),
    "zip": FieldSpec(0, 237.6, 718.0, 302.4, 13.5, "left", 8.5),
    "2_ssn": FieldSpec(0, 36.0, 742.0, 165.6, 13.5, "center", 8.5),
    "3_spouse_ssn": FieldSpec(0, 165.6, 742.0, 302.4, 13.5, "center", 8.5),
    "4_total_tax": FieldSpec(0, 496.8, 648.0, 576.0, 12.0, "right", 9.0),
    "5_payments": FieldSpec(0, 496.8, 661.0, 576.0, 11.0, "right", 9.0),
    "6_balance_due": FieldSpec(0, 496.8, 684.0, 576.0, 12.0, "right", 9.0),
    "7_amount_paying": FieldSpec(0, 496.8, 697.0, 576.0, 11.0, "right", 9.0),
}

F4868_CHECKS: dict[str, CheckSpec] = {
    "8_out_of_country": CheckSpec(0, 565.0, 720.0, 573.0, 728.0),
    "9_1040nr": CheckSpec(0, 565.0, 744.0, 573.0, 752.0),
}


# ==============================================================================
# FORM 9465 (Rev. 12-2026 Installment Agreement Request) - Page 0
# ==============================================================================
F9465_TEXT: dict[str, FieldSpec] = {
    "forms_for": FieldSpec(0, 302.4, 168.5, 576.0, 11.0, "left", 8.5),
    "tax_years": FieldSpec(0, 259.2, 192.0, 576.0, 11.5, "left", 8.5),
    "1a_tp_first": FieldSpec(0, 64.8, 222.0, 265.4, 11.5, "left", 8.5),
    "1a_tp_last": FieldSpec(0, 267.4, 222.0, 438.2, 11.5, "left", 8.5),
    "1a_tp_ssn": FieldSpec(0, 440.2, 222.0, 576.0, 11.5, "center", 8.5),
    "1a_sp_first": FieldSpec(0, 64.8, 246.0, 265.4, 11.5, "left", 8.5),
    "1a_sp_last": FieldSpec(0, 267.4, 246.0, 438.2, 11.5, "left", 8.5),
    "1a_sp_ssn": FieldSpec(0, 440.2, 246.0, 576.0, 11.5, "center", 8.5),
    "1a_street": FieldSpec(0, 64.8, 270.0, 503.0, 11.5, "left", 8.5),
    "1a_apt": FieldSpec(0, 505.0, 270.0, 576.0, 11.5, "left", 8.5),
    "1a_csz": FieldSpec(0, 64.8, 294.0, 576.0, 11.5, "left", 8.5),
    "1a_foreign_country": FieldSpec(0, 64.8, 318.0, 265.4, 11.5, "left", 8.5),
    "1a_foreign_prov": FieldSpec(0, 267.4, 318.0, 438.2, 11.5, "left", 8.5),
    "1a_foreign_zip": FieldSpec(0, 440.2, 318.0, 576.0, 11.5, "left", 8.5),
    "2_biz_name": FieldSpec(0, 64.8, 354.0, 438.2, 11.5, "left", 8.5),
    "2_biz_ein": FieldSpec(0, 440.2, 354.0, 576.0, 11.5, "center", 8.5),
    "3_home_phone": FieldSpec(0, 64.8, 366.5, 180.0, 11.0, "left", 8.5),
    "3_best_time": FieldSpec(0, 187.2, 366.5, 280.8, 11.0, "left", 8.5),
    "4_work_phone": FieldSpec(0, 316.8, 366.5, 432.0, 11.0, "left", 8.5),
    "4_work_ext": FieldSpec(0, 439.2, 366.5, 475.2, 11.0, "left", 8.0),
    "4_best_time": FieldSpec(0, 482.4, 366.5, 576.0, 11.0, "left", 8.5),
    "5_amount_owed": FieldSpec(0, 497.8, 390.5, 576.0, 11.0, "right", 9.0),
    "6_addl_bal": FieldSpec(0, 497.8, 414.0, 576.0, 11.5, "right", 9.0),
    "7_total_bal": FieldSpec(0, 497.8, 426.5, 576.0, 11.0, "right", 9.0),
    "8_payment": FieldSpec(0, 497.8, 438.5, 576.0, 11.0, "right", 9.0),
    "9_net_owed": FieldSpec(0, 497.8, 450.5, 576.0, 11.0, "right", 9.0),
    "10_monthly": FieldSpec(0, 504.0, 510.0, 576.0, 11.5, "right", 9.0),
    "11_day": FieldSpec(0, 497.8, 522.5, 576.0, 11.0, "center", 9.0),
    "tp_sig_date": FieldSpec(0, 240.0, 718.0, 302.0, 14.0, "center", 8.5),
    "sp_sig_date": FieldSpec(0, 514.0, 718.0, 575.0, 14.0, "center", 8.5),
}

F9465_CHECKS: dict[str, CheckSpec] = {
    "1b_new_addr": CheckSpec(0, 564.8, 331.8, 572.8, 339.8),
    "12c_low_income": CheckSpec(0, 566.0, 655.0, 574.0, 663.0),
}


# ==============================================================================
# SCHEDULE C (2026 Profit or Loss From Business)
# ==============================================================================
SCHC_TEXT: dict[str, FieldSpec] = {
    "name": FieldSpec(0, 36.0, 94.0, 445.4, 13.5, "left", 9.0),
    "ssn": FieldSpec(0, 447.4, 94.0, 576.0, 13.5, "center", 9.0),
    "profession": FieldSpec(0, 36.0, 118.0, 445.4, 13.5, "left", 8.5),
    "biz_name": FieldSpec(0, 36.0, 142.0, 445.4, 13.5, "left", 8.5),
    "ein": FieldSpec(0, 447.4, 142.0, 576.0, 13.5, "center", 8.5),
    "addr": FieldSpec(0, 36.0, 166.0, 488.6, 13.5, "left", 8.5),
    "apt": FieldSpec(0, 490.6, 166.0, 576.0, 13.5, "left", 8.5),
    "city": FieldSpec(0, 36.0, 190.0, 294.2, 13.5, "left", 8.5),
    "state": FieldSpec(0, 296.2, 190.0, 445.4, 13.5, "left", 8.5),
    "zip": FieldSpec(0, 447.4, 190.0, 576.0, 13.5, "left", 8.5),
    "1": FieldSpec(0, 490.6, 288.0, 576.0, 11.5, "right", 9.0),
    "3": FieldSpec(0, 490.6, 312.5, 576.0, 11.0, "right", 9.0),
    "5": FieldSpec(0, 490.6, 336.5, 576.0, 11.0, "right", 9.0),
    "7": FieldSpec(0, 490.6, 360.5, 576.0, 11.0, "right", 9.0),
    "8": FieldSpec(0, 217.0, 384.5, 301.4, 11.0, "right", 8.5),
    "9": FieldSpec(0, 217.0, 408.0, 301.4, 11.5, "right", 8.5),
    "11": FieldSpec(0, 217.0, 432.5, 301.4, 11.0, "right", 8.5),
    "15": FieldSpec(0, 217.0, 510.5, 301.4, 11.0, "right", 8.5),
    "17": FieldSpec(0, 217.0, 570.5, 301.4, 11.0, "right", 8.5),
    "18": FieldSpec(0, 490.6, 384.5, 576.0, 11.0, "right", 8.5),
    "22": FieldSpec(0, 490.6, 456.5, 576.0, 11.0, "right", 8.5),
    "24a": FieldSpec(0, 490.6, 492.0, 576.0, 11.5, "right", 8.5),
    "24b": FieldSpec(0, 490.6, 504.5, 576.0, 11.0, "right", 8.5),
    "25": FieldSpec(0, 490.6, 516.5, 576.0, 11.0, "right", 8.5),
    "27b": FieldSpec(0, 490.6, 570.5, 576.0, 11.0, "right", 8.5),
    "28": FieldSpec(0, 490.6, 582.5, 576.0, 11.0, "right", 9.0),
    "29": FieldSpec(0, 490.6, 594.5, 576.0, 11.0, "right", 9.0),
    "30": FieldSpec(0, 490.6, 648.0, 576.0, 11.5, "right", 9.0),
    "31": FieldSpec(0, 490.6, 696.0, 576.0, 11.5, "right", 9.0),
}

SCHC_CHECKS: dict[str, CheckSpec] = {
    "cash": CheckSpec(0, 161.4, 206.5, 169.4, 214.5),
    "mat_yes": CheckSpec(0, 514.4, 218.0, 522.4, 226.0),
    "at_risk_32a": CheckSpec(0, 493.6, 717.0, 501.6, 725.0),
}


# ==============================================================================
# SCHEDULE SE (Self-Employment Tax)
# ==============================================================================
SCHSE_TEXT: dict[str, FieldSpec] = {
    "name": FieldSpec(0, 36.0, 94.0, 359.0, 13.5, "left", 9.0),
    "ssn": FieldSpec(0, 489.6, 94.0, 576.0, 13.5, "center", 9.0),
    "2": FieldSpec(0, 505.0, 252.0, 576.0, 11.5, "right", 9.0),
    "3": FieldSpec(0, 505.0, 264.5, 576.0, 11.0, "right", 9.0),
    "4a": FieldSpec(0, 505.0, 276.5, 576.0, 11.0, "right", 9.0),
    "4c": FieldSpec(0, 505.0, 324.0, 576.0, 11.5, "right", 9.0),
    "6": FieldSpec(0, 505.0, 372.5, 576.0, 11.0, "right", 9.0),
    "8a": FieldSpec(0, 411.4, 432.0, 481.4, 11.5, "right", 8.5),
    "8d": FieldSpec(0, 505.0, 468.0, 576.0, 11.5, "right", 9.0),
    "9": FieldSpec(0, 505.0, 480.5, 576.0, 11.0, "right", 9.0),
    "10": FieldSpec(0, 505.0, 492.5, 576.0, 11.0, "right", 9.0),
    "11": FieldSpec(0, 505.0, 504.5, 576.0, 11.0, "right", 9.0),
    "12": FieldSpec(0, 505.0, 528.0, 576.0, 11.5, "right", 9.0),
    "13": FieldSpec(0, 411.4, 564.0, 481.4, 11.5, "right", 9.0),
}


# ==============================================================================
# SCHEDULE D (Capital Gains and Losses)
# ==============================================================================
SCHD_TEXT: dict[str, FieldSpec] = {
    "name": FieldSpec(0, 36.0, 106.0, 452.9, 14.0, "left", 9.0),
    "ssn": FieldSpec(0, 453.6, 106.0, 576.0, 14.0, "center", 9.0),
    "1b_d": FieldSpec(0, 288.0, 300.0, 359.2, 12.0, "right", 8.0),
    "1b_e": FieldSpec(0, 360.0, 300.0, 431.2, 12.0, "right", 8.0),
    "1b_g": FieldSpec(0, 432.0, 300.0, 503.2, 12.0, "right", 8.0),
    "1b_h": FieldSpec(0, 504.0, 300.0, 576.0, 12.0, "right", 8.0),
    "2_d": FieldSpec(0, 288.0, 324.0, 359.2, 12.0, "right", 8.0),
    "2_e": FieldSpec(0, 360.0, 324.0, 431.2, 12.0, "right", 8.0),
    "2_g": FieldSpec(0, 432.0, 324.0, 503.2, 12.0, "right", 8.0),
    "2_h": FieldSpec(0, 504.0, 324.0, 576.0, 12.0, "right", 8.0),
    "6": FieldSpec(0, 507.0, 396.0, 573.0, 12.0, "right", 8.5),
    "7": FieldSpec(0, 504.0, 420.0, 576.0, 12.0, "right", 9.0),
    "8b_d": FieldSpec(0, 288.0, 588.0, 359.2, 12.0, "right", 8.0),
    "8b_e": FieldSpec(0, 360.0, 588.0, 431.2, 12.0, "right", 8.0),
    "8b_g": FieldSpec(0, 432.0, 588.0, 503.2, 12.0, "right", 8.0),
    "8b_h": FieldSpec(0, 504.0, 588.0, 576.0, 12.0, "right", 8.0),
    "9_d": FieldSpec(0, 288.0, 612.0, 359.2, 12.0, "right", 8.0),
    "9_e": FieldSpec(0, 360.0, 612.0, 431.2, 12.0, "right", 8.0),
    "9_g": FieldSpec(0, 432.0, 612.0, 503.2, 12.0, "right", 8.0),
    "9_h": FieldSpec(0, 504.0, 612.0, 576.0, 12.0, "right", 8.0),
    "13": FieldSpec(0, 504.0, 684.0, 576.0, 12.0, "right", 8.5),
    "14": FieldSpec(0, 507.0, 708.0, 573.0, 12.0, "right", 8.5),
    "15": FieldSpec(0, 504.0, 732.0, 576.0, 12.0, "right", 9.0),
    "16": FieldSpec(1, 489.6, 84.0, 576.0, 12.0, "right", 9.0),
    "21": FieldSpec(1, 492.6, 420.0, 573.0, 12.0, "right", 9.0),
}

SCHD_CHECKS: dict[str, CheckSpec] = {
    "qof_no": CheckSpec(0, 540.0, 122.0, 548.0, 130.0),
    "17_yes": CheckSpec(1, 66.8, 206.0, 74.8, 214.0),
    "17_no": CheckSpec(1, 66.8, 218.0, 74.8, 226.0),
}


# ==============================================================================
# SCHEDULE 8812 (Credits for Qualifying Children and Other Dependents - 2026)
# ==============================================================================
SCH8812_TEXT: dict[str, FieldSpec] = {
    "name": FieldSpec(0, 36.0, 106.0, 460.0, 13.5, "left", 9.0),
    "ssn": FieldSpec(0, 461.5, 106.0, 576.0, 13.5, "center", 9.0),
    "1": FieldSpec(0, 504.8, 132.0, 576.0, 12.0, "right", 9.0),
    "2a": FieldSpec(0, 411.1, 144.0, 481.6, 12.0, "right", 8.5),
    "2b": FieldSpec(0, 411.1, 156.0, 481.6, 12.0, "right", 8.5),
    "2c": FieldSpec(0, 411.1, 168.0, 481.6, 12.0, "right", 8.5),
    "2d": FieldSpec(0, 504.8, 180.0, 576.0, 12.0, "right", 9.0),
    "3": FieldSpec(0, 504.8, 192.0, 576.0, 12.0, "right", 9.0),
    "4": FieldSpec(0, 411.1, 204.0, 481.6, 12.0, "right", 9.0),
    "5": FieldSpec(0, 504.8, 216.0, 576.0, 12.0, "right", 9.0),
    "6": FieldSpec(0, 411.1, 240.0, 481.6, 12.0, "right", 9.0),
    "7": FieldSpec(0, 504.8, 276.0, 576.0, 12.0, "right", 9.0),
    "8": FieldSpec(0, 504.8, 288.0, 576.0, 12.0, "right", 9.0),
    "9": FieldSpec(0, 504.8, 324.0, 576.0, 12.0, "right", 9.0),
    "10": FieldSpec(0, 504.8, 372.0, 576.0, 12.0, "right", 9.0),
    "11": FieldSpec(0, 504.8, 384.0, 576.0, 12.0, "right", 9.0),
    "12": FieldSpec(0, 504.8, 396.0, 576.0, 12.0, "right", 9.0),
    "13": FieldSpec(0, 504.8, 432.0, 576.0, 12.0, "right", 9.0),
    "14": FieldSpec(0, 504.8, 444.0, 576.0, 12.0, "right", 9.0),
    "16a": FieldSpec(1, 504.8, 84.0, 576.0, 12.0, "right", 9.0),
    "16b_count": FieldSpec(1, 381.6, 96.0, 439.2, 12.0, "center", 9.0),
    "16b": FieldSpec(1, 504.8, 108.0, 576.0, 12.0, "right", 9.0),
    "17": FieldSpec(1, 504.8, 132.0, 576.0, 12.0, "right", 9.0),
    "18a": FieldSpec(1, 411.1, 144.0, 481.6, 12.0, "right", 8.5),
    "18b": FieldSpec(1, 317.5, 156.0, 388.0, 12.0, "right", 8.5),
    "19": FieldSpec(1, 411.1, 192.0, 481.6, 12.0, "right", 8.5),
    "20": FieldSpec(1, 504.8, 204.0, 576.0, 12.0, "right", 9.0),
    "21": FieldSpec(1, 411.1, 324.0, 481.6, 12.0, "right", 8.5),
    "22": FieldSpec(1, 411.1, 348.0, 481.6, 12.0, "right", 8.5),
    "23": FieldSpec(1, 411.1, 360.0, 481.6, 12.0, "right", 8.5),
    "24": FieldSpec(1, 411.1, 408.0, 481.6, 12.0, "right", 8.5),
    "25": FieldSpec(1, 504.8, 420.0, 576.0, 12.0, "right", 9.0),
    "26": FieldSpec(1, 504.8, 432.0, 576.0, 12.0, "right", 9.0),
    "27": FieldSpec(1, 504.8, 468.0, 576.0, 12.0, "right", 9.0),
}

SCH8812_CHECKS: dict[str, CheckSpec] = {
    "12_no": CheckSpec(0, 65.2, 410.0, 73.2, 418.0),
    "12_yes": CheckSpec(0, 65.2, 422.0, 73.2, 430.0),
    "19_no": CheckSpec(1, 66.8, 182.0, 74.8, 190.0),
    "19_yes": CheckSpec(1, 66.8, 194.0, 74.8, 202.0),
    "next_no": CheckSpec(1, 66.8, 230.0, 74.8, 238.0),
    "next_yes": CheckSpec(1, 66.8, 254.0, 74.8, 262.0),
}


# ==============================================================================
# SCHEDULE B (Interest and Ordinary Dividends - 2026)
# ==============================================================================
SCHB_TEXT: dict[str, FieldSpec] = {
    "name": FieldSpec(0, 36.0, 94.0, 467.2, 14.0, "left", 9.0),
    "ssn": FieldSpec(0, 468.0, 94.0, 576.0, 14.0, "center", 9.0),
    "2": FieldSpec(0, 489.6, 312.0, 576.0, 12.0, "right", 9.0),
    "3": FieldSpec(0, 489.6, 336.0, 576.0, 12.0, "right", 9.0),
    "4": FieldSpec(0, 489.6, 348.0, 576.0, 12.0, "right", 9.0),
    "6": FieldSpec(0, 489.6, 552.0, 576.0, 12.0, "right", 9.0),
    "7b": FieldSpec(0, 273.6, 708.0, 525.6, 12.0, "left", 8.5),
}

SCHB_PART1_ROWS: list[tuple[FieldSpec, FieldSpec]] = [
    (
        FieldSpec(0, 129.6, 144.0 + i * 12.0, 460.8, 12.0, "left", 8.0),
        FieldSpec(0, 489.6, 144.0 + i * 12.0, 576.0, 12.0, "right", 8.5),
    )
    for i in range(14)
]

SCHB_PART2_ROWS: list[tuple[FieldSpec, FieldSpec]] = [
    (
        FieldSpec(0, 201.6 if i == 0 else 129.6, 372.0 + i * 12.0, 460.8, 12.0, "left", 8.0),
        FieldSpec(0, 489.6, 372.0 + i * 12.0, 576.0, 12.0, "right", 8.5),
    )
    for i in range(15)
]

SCHB_CHECKS: dict[str, CheckSpec] = {
    "7a_1_yes": CheckSpec(0, 539.4, 649.0, 549.4, 659.0),
    "7a_1_no": CheckSpec(0, 561.0, 649.0, 571.0, 659.0),
    "7a_2_yes": CheckSpec(0, 539.4, 685.0, 549.4, 695.0),
    "7a_2_no": CheckSpec(0, 561.0, 685.0, 571.0, 695.0),
    "8_yes": CheckSpec(0, 539.4, 745.0, 549.4, 755.0),
    "8_no": CheckSpec(0, 561.0, 745.0, 571.0, 755.0),
}


# ==============================================================================
# SCHEDULE EIC (Earned Income Credit Qualifying Child Information - 2026)
# ==============================================================================
SCHEIC_TEXT: dict[str, FieldSpec] = {
    "name": FieldSpec(0, 36.0, 94.0, 467.2, 14.0, "left", 9.0),
    "ssn": FieldSpec(0, 469.0, 94.0, 576.0, 14.0, "center", 9.0),
}

SCHEIC_CHILD_COLS = [
    {
        "name": FieldSpec(0, 209.8, 312.0, 330.5, 12.0, "left", 8.0),
        "ssn": FieldSpec(0, 209.8, 432.0, 330.5, 12.0, "center", 8.5),
        "year_digits": [
            FieldSpec(0, 244.8, 450.0, 259.2, 12.0, "center", 9.0),
            FieldSpec(0, 266.4, 450.0, 280.8, 12.0, "center", 9.0),
            FieldSpec(0, 288.0, 450.0, 302.4, 12.0, "center", 9.0),
            FieldSpec(0, 309.6, 450.0, 324.0, 12.0, "center", 9.0),
        ],
        "4a_yes": CheckSpec(0, 216.0, 510.5, 231.0, 525.5),
        "4a_no": CheckSpec(0, 277.2, 510.5, 292.2, 525.5),
        "4b_yes": CheckSpec(0, 216.0, 552.5, 231.0, 567.5),
        "4b_no": CheckSpec(0, 277.2, 552.5, 292.2, 567.5),
        "rel": FieldSpec(0, 209.8, 630.0, 330.5, 12.0, "left", 8.5),
        "months": FieldSpec(0, 230.4, 714.0, 266.4, 12.0, "center", 9.0),
    },
    {
        "name": FieldSpec(0, 332.2, 312.0, 452.9, 12.0, "left", 8.0),
        "ssn": FieldSpec(0, 332.2, 432.0, 452.9, 12.0, "center", 8.5),
        "year_digits": [
            FieldSpec(0, 367.2, 450.0, 381.6, 12.0, "center", 9.0),
            FieldSpec(0, 388.8, 450.0, 403.2, 12.0, "center", 9.0),
            FieldSpec(0, 410.4, 450.0, 424.8, 12.0, "center", 9.0),
            FieldSpec(0, 432.0, 450.0, 446.4, 12.0, "center", 9.0),
        ],
        "4a_yes": CheckSpec(0, 338.4, 510.5, 353.4, 525.5),
        "4a_no": CheckSpec(0, 399.6, 510.5, 414.6, 525.5),
        "4b_yes": CheckSpec(0, 338.4, 552.5, 353.4, 567.5),
        "4b_no": CheckSpec(0, 399.6, 552.5, 414.6, 567.5),
        "rel": FieldSpec(0, 332.2, 630.0, 452.9, 12.0, "left", 8.5),
        "months": FieldSpec(0, 352.8, 714.0, 388.8, 12.0, "center", 9.0),
    },
    {
        "name": FieldSpec(0, 454.6, 312.0, 576.0, 12.0, "left", 8.0),
        "ssn": FieldSpec(0, 454.6, 432.0, 576.0, 12.0, "center", 8.5),
        "year_digits": [
            FieldSpec(0, 489.6, 450.0, 504.0, 12.0, "center", 9.0),
            FieldSpec(0, 511.2, 450.0, 525.6, 12.0, "center", 9.0),
            FieldSpec(0, 532.8, 450.0, 547.2, 12.0, "center", 9.0),
            FieldSpec(0, 554.4, 450.0, 568.8, 12.0, "center", 9.0),
        ],
        "4a_yes": CheckSpec(0, 460.8, 510.5, 475.8, 525.5),
        "4a_no": CheckSpec(0, 522.0, 510.5, 537.0, 525.5),
        "4b_yes": CheckSpec(0, 460.8, 552.5, 475.8, 567.5),
        "4b_no": CheckSpec(0, 522.0, 552.5, 537.0, 567.5),
        "rel": FieldSpec(0, 454.6, 630.0, 576.0, 12.0, "left", 8.5),
        "months": FieldSpec(0, 475.2, 714.0, 511.2, 12.0, "center", 9.0),
    },
]


# ==============================================================================
# SCHEDULE 3-A (Federal Public Benefit - 2026 Draft)
# ==============================================================================
SCH3A_TEXT: dict[str, FieldSpec] = {
    "name": FieldSpec(0, 36.0, 94.0, 445.4, 13.5, "left", 9.0),
    "ssn": FieldSpec(0, 447.4, 94.0, 576.0, 13.5, "center", 9.0),
    "1a": FieldSpec(0, 411.4, 174.0, 481.4, 11.5, "right", 8.5),
    "1b": FieldSpec(0, 411.4, 204.0, 481.4, 11.5, "right", 8.5),
    "2": FieldSpec(0, 505.0, 234.0, 576.0, 11.5, "right", 9.0),
    "3": FieldSpec(0, 411.4, 264.0, 481.4, 11.5, "right", 8.5),
    "4": FieldSpec(0, 411.4, 294.0, 481.4, 11.5, "right", 8.5),
    "5": FieldSpec(0, 505.0, 312.0, 576.0, 11.5, "right", 9.0),
    "6": FieldSpec(0, 505.0, 378.0, 576.0, 11.5, "right", 9.0),
    "8": FieldSpec(0, 505.0, 510.0, 576.0, 11.5, "right", 9.0),
}

SCH3A_CHECKS: dict[str, CheckSpec] = {
    "6_yes": CheckSpec(0, 66.2, 344.0, 74.2, 352.0),
    "6_no": CheckSpec(0, 66.2, 368.0, 74.2, 376.0),
    "7_yes": CheckSpec(0, 66.2, 410.0, 74.2, 418.0),
    "7_no": CheckSpec(0, 66.2, 422.0, 74.2, 430.0),
    "8_yes": CheckSpec(0, 66.2, 476.0, 74.2, 484.0),
    "8_no": CheckSpec(0, 66.2, 500.0, 74.2, 508.0),
}


# ==============================================================================
# FORM 8949 (Sales and Other Dispositions of Capital Assets - 2026 Draft)
# ==============================================================================
def get_f8949_specs(part: int) -> tuple[dict[str, FieldSpec], dict[str, CheckSpec], list[dict[str, FieldSpec]], dict[str, FieldSpec]]:
    """Return (header, boxes, rows[11], totals) specs mapped to page 0 after extracting page `part` (0 or 1)."""
    if part == 0:
        header = {
            "name": FieldSpec(0, 36.0, 94.0, 366.5, 14.0, "left", 9.0),
            "ssn": FieldSpec(0, 368.2, 94.0, 576.0, 14.0, "center", 9.0),
        }
        boxes = {
            "A": CheckSpec(0, 50.4, 253.7, 58.4, 261.7),
            "B": CheckSpec(0, 50.4, 265.7, 58.4, 273.7),
        }
        y_base = 408.0
        y_tot = 708.0
    else:
        header = {
            "name": FieldSpec(0, 36.0, 58.0, 366.5, 14.0, "left", 9.0),
            "ssn": FieldSpec(0, 368.2, 58.0, 576.0, 14.0, "center", 9.0),
        }
        boxes = {
            "D": CheckSpec(0, 50.4, 217.7, 58.4, 225.7),
            "E": CheckSpec(0, 50.4, 229.7, 58.4, 237.7),
        }
        y_base = 372.0
        y_tot = 672.0

    rows = [
        {
            "a": FieldSpec(0, 36.0, (y_base - 12.0) + i * 24.0, 172.1, 24.0, "left", 7.5),
            "b": FieldSpec(0, 172.8, y_base + i * 24.0, 223.2, 12.0, "center", 7.5),
            "c": FieldSpec(0, 223.2, y_base + i * 24.0, 273.6, 12.0, "center", 7.5),
            "d": FieldSpec(0, 273.6, y_base + i * 24.0, 337.6, 12.0, "right", 7.5),
            "e": FieldSpec(0, 338.4, y_base + i * 24.0, 402.5, 12.0, "right", 7.5),
            "f": FieldSpec(0, 403.2, y_base + i * 24.0, 446.4, 12.0, "center", 7.5),
            "g": FieldSpec(0, 446.4, y_base + i * 24.0, 510.5, 12.0, "right", 7.5),
            "h": FieldSpec(0, 511.2, y_base + i * 24.0, 576.0, 12.0, "right", 7.5),
        }
        for i in range(11)
    ]
    totals = {
        "d": FieldSpec(0, 273.6, y_tot, 337.6, 12.0, "right", 7.5),
        "e": FieldSpec(0, 338.4, y_tot, 402.5, 12.0, "right", 7.5),
        "g": FieldSpec(0, 446.4, y_tot, 510.5, 12.0, "right", 7.5),
        "h": FieldSpec(0, 511.2, y_tot, 576.0, 12.0, "right", 7.5),
    }
    return header, boxes, rows, totals
