"""Project and ProjectAssignment domain entities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from src.utils.validators import (
    VALID_PROJECT_STATUSES,
    validate_allocation_pct,
    validate_date_range,
    validate_employee_id,
    validate_project_dates,
)


@dataclass
class Project:
    """Represents an enterprise Project."""

    project_code: str
    project_name: str
    department: str
    project_category: str
    start_date: date
    status: str = "Active"
    end_date: Optional[date] = None
    budget: float = 0.0
    project_id: Optional[int] = None

    def __post_init__(self) -> None:
        self.project_code = self.project_code.strip().upper()
        self.project_name = self.project_name.strip()
        if not self.project_code or not self.project_name:
            raise ValueError("project_code and project_name must be non-empty.")
        if self.status not in VALID_PROJECT_STATUSES:
            raise ValueError(f"Invalid project status '{self.status}'.")
        if float(self.budget) < 0:
            raise ValueError("Project budget cannot be negative.")
        self.budget = round(float(self.budget), 2)
        validate_project_dates(self.start_date, self.end_date)

    def is_open(self) -> bool:
        return self.status in {"Planned", "Active"}

    def __str__(self) -> str:
        return f"Project({self.project_code} | {self.project_name} | {self.department} | {self.status})"


@dataclass
class ProjectAssignment:
    """Represents a many-to-many Employee-to-Project allocation."""

    employee_id: str
    project_id: int
    allocation_pct: float
    start_date: date
    end_date: Optional[date] = None
    role_on_project: str = "Contributor"
    is_active: bool = True

    def __post_init__(self) -> None:
        self.employee_id = validate_employee_id(self.employee_id)
        if int(self.project_id) <= 0:
            raise ValueError("project_id must be positive.")
        self.allocation_pct = validate_allocation_pct(self.allocation_pct)
        validate_date_range(self.start_date, self.end_date)

    def __str__(self) -> str:
        return (
            f"Assignment({self.employee_id} -> Project#{self.project_id} | "
            f"{self.allocation_pct:.1f}% | Active={self.is_active})"
        )