"""Domain validation functions for employees, projects, allocations, and reviews."""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
EMP_ID_REGEX = re.compile(r"^EMP-\d{4,10}$")

VALID_STATUSES = {"Active", "Resigned", "Terminated"}
VALID_PROJECT_STATUSES = {"Planned", "Active", "On Hold", "Completed", "Cancelled"}
VALID_DEPARTMENTS = {
    "Research & Development",
    "Sales",
    "Human Resources",
    "Engineering",
    "Finance",
    "Marketing",
    "Operations",
}


def validate_employee_id(employee_id: str) -> str:
    if not employee_id or not isinstance(employee_id, str):
        raise ValueError("employee_id must be a non-empty string.")
    cleaned = employee_id.strip().upper()
    if not EMP_ID_REGEX.match(cleaned):
        raise ValueError(f"Invalid employee_id '{employee_id}'. Expected format like 'EMP-000001'.")
    return cleaned


def validate_email(email: str) -> str:
    if not email or not isinstance(email, str):
        raise ValueError("email must be a non-empty string.")
    cleaned = email.strip().lower()
    if not EMAIL_REGEX.match(cleaned):
        raise ValueError(f"Invalid email address: '{email}'.")
    return cleaned


def validate_salary(salary: float) -> float:
    if salary is None or float(salary) <= 0:
        raise ValueError(f"Salary must be positive, got {salary}.")
    return round(float(salary), 2)


def validate_allocation_pct(allocation_pct: float) -> float:
    val = float(allocation_pct)
    if val <= 0 or val > 100:
        raise ValueError(f"Allocation percentage must be in (0, 100], got {allocation_pct}.")
    return round(val, 2)


def validate_performance_score(score: float) -> float:
    val = float(score)
    if val < 1.0 or val > 5.0:
        raise ValueError(f"Performance score must be between 1.0 and 5.0, got {score}.")
    return round(val, 2)


def validate_rating(rating: int) -> int:
    val = int(rating)
    if val < 1 or val > 5:
        raise ValueError(f"Rating must be an integer between 1 and 5, got {rating}.")
    return val


def validate_date_range(start_date: date, end_date: Optional[date]) -> None:
    if end_date is not None and end_date < start_date:
        raise ValueError(f"end_date ({end_date}) cannot be earlier than start_date ({start_date}).")


def validate_project_dates(start_date: date, end_date: Optional[date]) -> None:
    """Validate that a project's end_date (when provided) is strictly later than start_date."""
    if end_date is not None:
        if end_date == start_date:
            raise ValueError(
                f"Project End Date ({end_date}) cannot be the same as Start Date ({start_date})."
            )
        if end_date < start_date:
            raise ValueError(
                f"Project End Date ({end_date}) must be later than Start Date ({start_date})."
            )


def validate_project_status_for_start_date(start_date: date, status: str) -> None:
    if start_date > date.today() and status not in {"Planned", "On Hold"}:
        raise ValueError(
            "Projects with a future start date must have status 'Planned' or 'On Hold'."
        )