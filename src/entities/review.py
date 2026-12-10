"""PerformanceReview domain entity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from src.utils.validators import (
    validate_employee_id,
    validate_performance_score,
    validate_rating,
)


@dataclass
class PerformanceReview:
    """Represents an employee performance review on a project for a given period."""

    employee_id: str
    project_id: int
    review_date: date
    review_period: str
    performance_score: float
    rating: int
    productivity_index: float = 80.0
    reviewer_comments: Optional[str] = None
    review_id: Optional[int] = None

    def __post_init__(self) -> None:
        self.employee_id = validate_employee_id(self.employee_id)
        if int(self.project_id) <= 0:
            raise ValueError("project_id must be positive.")
        self.review_period = self.review_period.strip()
        if not self.review_period:
            raise ValueError("review_period must be non-empty.")
        self.performance_score = validate_performance_score(self.performance_score)
        self.rating = validate_rating(self.rating)
        if not (0.0 <= float(self.productivity_index) <= 100.0):
            raise ValueError("productivity_index must be between 0 and 100.")
        self.productivity_index = round(float(self.productivity_index), 2)

    @property
    def performance_tier(self) -> str:
        if self.performance_score >= 4.25:
            return "Exceeds Expectations"
        if self.performance_score >= 3.25:
            return "Meets Expectations"
        if self.performance_score >= 2.25:
            return "Needs Improvement"
        return "Unsatisfactory"

    def __str__(self) -> str:
        return (
            f"Review({self.employee_id} | Project#{self.project_id} | {self.review_period} | "
            f"Score={self.performance_score:.2f} | Rating={self.rating}/5)"
        )
