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
from .schedules_extra import (
    Form8949Page,
    Form8949Row,
    Schedule3AResult,
    Schedule8812Result,
    ScheduleBResult,
    build_form_8949_pages,
    compute_schedule_3a,
    compute_schedule_b,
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
    "Schedule8812Result",
    "ScheduleBResult",
    "Schedule3AResult",
    "Form8949Row",
    "Form8949Page",
    "compute_schedule_b",
    "compute_schedule_3a",
    "build_form_8949_pages",
    "Form8962Result",
    "compute_form_8962",
    "get_supported_tax_years",
    "get_tax_rules",
]
