"""IRS Tax Calculation Engine (Multi-Year Offline Architecture)."""
from .form_1040 import calculate_return
from .form_4868_9465 import Form4868Result, Form9465Result, calculate_4868, calculate_9465
from .form_8962 import Form8962Result, compute_form_8962
from .form_w4 import calculate_w4
from .form_1040es import calculate_1040es
from .rules_loader import get_supported_tax_years, get_tax_rules
from .schedule_a import ScheduleAResult, compute_schedule_a
from .schedule_c_se_d import (
    ScheduleCResult,
    ScheduleDResult,
    ScheduleSEResult,
    compute_schedule_c,
    compute_schedule_d,
    compute_schedule_se,
)

__all__ = [
    "calculate_return",
    "calculate_4868",
    "calculate_9465",
    "Form4868Result",
    "Form9465Result",
    "calculate_w4",
    "calculate_1040es",
    "ScheduleAResult",
    "compute_schedule_a",
    "ScheduleCResult",
    "ScheduleSEResult",
    "ScheduleDResult",
    "compute_schedule_c",
    "compute_schedule_se",
    "compute_schedule_d",
    "Form8962Result",
    "compute_form_8962",
    "get_supported_tax_years",
    "get_tax_rules",
]
