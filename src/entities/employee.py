"""Employee domain entity with encapsulation and validation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from src.utils.validators import (
    VALID_STATUSES,
    validate_date_range,
    validate_email,
    validate_employee_id,
    validate_salary,
)


@dataclass
class Employee:
    """Represents an operational Employee entity."""

    first_name: str
    last_name: str
    email: str
    gender: str
    age: int
    department: str
    job_role: str
    job_level: int
    salary: float
    hire_date: date
    employee_id: Optional[str] = None
    status: str = "Active"
    attrition: str = "No"
    termination_date: Optional[date] = None
    education_level: int = 3
    education_field: str = "Other"
    over_time: str = "No"

    def __post_init__(self) -> None:
        if self.employee_id is not None:
            self.employee_id = validate_employee_id(self.employee_id)
        self.first_name = self.first_name.strip()
        self.last_name = self.last_name.strip()
        if not self.first_name or not self.last_name:
            raise ValueError("first_name and last_name must be non-empty.")
        self.email = validate_email(self.email)
        self.salary = validate_salary(self.salary)
        if not (18 <= int(self.age) <= 100):
            raise ValueError(f"age must be between 18 and 100, got {self.age}.")
        if not (1 <= int(self.job_level) <= 10):
            raise ValueError(f"job_level must be between 1 and 10, got {self.job_level}.")
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Invalid status '{self.status}'. Must be one of {sorted(VALID_STATUSES)}.")
        validate_date_range(self.hire_date, self.termination_date)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def is_active(self) -> bool:
        return self.status in {"Active", "On Leave"}

    def give_raise(self, pct_increase: float) -> float:
        """Apply a percentage salary increase and return the new salary."""
        if pct_increase <= 0 or pct_increase > 100:
            raise ValueError("Raise percentage must be in (0, 100].")
        self.salary = round(self.salary * (1.0 + pct_increase / 100.0), 2)
        return self.salary

    def transfer_department(self, new_department: str, new_role: str, new_level: Optional[int] = None) -> None:
        """Update department, job role, and optionally job level."""
        if not new_department.strip() or not new_role.strip():
            raise ValueError("new_department and new_role must be non-empty.")
        self.department = new_department.strip()
        self.job_role = new_role.strip()
        if new_level is not None:
            if not (1 <= int(new_level) <= 10):
                raise ValueError("job_level must be between 1 and 10.")
            self.job_level = int(new_level)

    def __str__(self) -> str:
        emp_id_display = self.employee_id or "PENDING"
        return (
            f"Employee({emp_id_display} | {self.full_name} | {self.department} | "
            f"{self.job_role} L{self.job_level} | ${self.salary:,.2f} | {self.status})"
        )