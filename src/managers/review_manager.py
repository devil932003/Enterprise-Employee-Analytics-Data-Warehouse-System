"""ReviewManager: Performance review submission, validation, and duplicate prevention."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List

from src.entities.review import PerformanceReview
from src.etl.fact_loader import FactLoader
from src.managers.base_manager import BaseManager
from src.utils.review_periods import review_period_bounds, review_period_for_date
from src.utils.validators import validate_employee_id


class ReviewManager(BaseManager):
    """Manages performance reviews in OLTP and syncs new facts to the Data Warehouse."""

    def _validate_review_date_against_project(
        self, cursor: Any, project_id: int, review_date: date
    ) -> None:
        """Ensure review_date is on or after the selected project's start date."""
        proj_sql = self.db._adapt_sql(
            f"SELECT start_date FROM {self.oltp('Projects')} WHERE project_id = %s"
        )
        cursor.execute(proj_sql, (project_id,))
        proj_row = cursor.fetchone()
        if not proj_row:
            raise ValueError(f"Project #{project_id} does not exist.")

        raw_start = proj_row["start_date"] if isinstance(proj_row, dict) else proj_row[0]
        if not raw_start:
            raise ValueError(f"Project #{project_id} has no valid start date.")

        proj_start = raw_start if isinstance(raw_start, date) else date.fromisoformat(str(raw_start)[:10])

        if review_date < proj_start:
            raise ValueError(
                f"Review Date ({review_date}) cannot be earlier than Project Start Date ({proj_start})."
            )

    def _validate_employee_assignment_on_review_date(
        self,
        cursor: Any,
        employee_id: str,
        project_id: int,
        review_date: date,
    ) -> None:
        assign_sql = self.db._adapt_sql(
            f"""
            SELECT assignment_id FROM {self.oltp('EmployeeAssignments')}
            WHERE employee_id = %s
              AND project_id = %s
              AND start_date <= %s
              AND (end_date IS NULL OR end_date >= %s)
            LIMIT 1
            """
        )
        cursor.execute(
            assign_sql,
            (employee_id, project_id, review_date.isoformat(), review_date.isoformat()),
        )
        if not cursor.fetchone():
            raise ValueError(
                f"{employee_id} was not assigned to Project#{project_id} on {review_date}. "
                "The review date must fall within an assignment's start and end dates."
            )

    @staticmethod
    def _validate_review_period(review_period: str, review_date: date) -> None:
        period_start, period_end = review_period_bounds(review_period)
        expected_period = review_period_for_date(review_date)
        if review_period != expected_period:
            raise ValueError(
                f"Review Date ({review_date}) does not fall within Review Period "
                f"'{review_period}' ({period_start} to {period_end})."
            )

    def submit_review(self, review: PerformanceReview) -> int:
        with self.tx.atomic() as (_, cursor):
            self._require_active_employee(cursor, review.employee_id)
            self._validate_review_date_against_project(cursor, review.project_id, review.review_date)
            self._validate_employee_assignment_on_review_date(
                cursor, review.employee_id, review.project_id, review.review_date
            )
            self._validate_review_period(review.review_period, review.review_date)

            # Prevent duplicate review for (employee_id, project_id, review_period)
            dup_sql = self.db._adapt_sql(
                f"""
                SELECT review_id FROM {self.oltp('PerformanceReviews')}
                WHERE employee_id = %s AND project_id = %s AND review_period = %s
                """
            )
            cursor.execute(dup_sql, (review.employee_id, review.project_id, review.review_period))
            if cursor.fetchone():
                raise ValueError(
                    f"Duplicate review rejected: {review.employee_id} already has a review "
                    f"for Project#{review.project_id} in period '{review.review_period}'."
                )

            ins_sql = self.db._adapt_sql(
                f"""
                INSERT INTO {self.oltp('PerformanceReviews')} (
                    employee_id, project_id, review_date, review_period,
                    performance_score, rating, productivity_index, reviewer_comments
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """
            )
            cursor.execute(
                ins_sql,
                (
                    review.employee_id,
                    review.project_id,
                    review.review_date.isoformat(),
                    review.review_period,
                    review.performance_score,
                    review.rating,
                    review.productivity_index,
                    review.reviewer_comments,
                ),
            )
            review_id = int(cursor.lastrowid)
            review.review_id = review_id
            FactLoader(self.db).sync_review_fact(cursor, review)
            return review_id

    def update_review(self, review: PerformanceReview) -> int:
        """Update a review and its warehouse fact atomically."""
        if review.review_id is None or int(review.review_id) <= 0:
            raise ValueError("A valid review_id is required to update a review.")

        with self.tx.atomic() as (_, cursor):
            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    SELECT employee_id, project_id, review_period
                    FROM {self.oltp('PerformanceReviews')}
                    WHERE review_id = %s
                    """
                ),
                (review.review_id,),
            )
            existing = cursor.fetchone()
            if not existing:
                raise ValueError(f"Review #{review.review_id} was not found.")

            if (
                existing["employee_id"] != review.employee_id
                or int(existing["project_id"]) != int(review.project_id)
            ):
                raise ValueError("Employee and project cannot be changed when editing.")

            self._require_active_employee(cursor, review.employee_id)
            self._validate_review_date_against_project(cursor, review.project_id, review.review_date)
            self._validate_employee_assignment_on_review_date(
                cursor, review.employee_id, review.project_id, review.review_date
            )
            self._validate_review_period(review.review_period, review.review_date)

            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    SELECT review_id FROM {self.oltp('PerformanceReviews')}
                    WHERE employee_id = %s AND project_id = %s AND review_period = %s
                      AND review_id <> %s
                    """
                ),
                (review.employee_id, review.project_id, review.review_period, review.review_id),
            )
            if cursor.fetchone():
                raise ValueError(
                    f"Duplicate review rejected: {review.employee_id} already has a review "
                    f"for Project#{review.project_id} in period '{review.review_period}'."
                )

            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    UPDATE {self.oltp('PerformanceReviews')}
                    SET review_date = %s,
                        review_period = %s,
                        performance_score = %s,
                        rating = %s,
                        productivity_index = %s,
                        reviewer_comments = %s
                    WHERE review_id = %s
                    """
                ),
                (
                    review.review_date.isoformat(),
                    review.review_period,
                    review.performance_score,
                    review.rating,
                    review.productivity_index,
                    review.reviewer_comments,
                    review.review_id,
                ),
            )
            FactLoader(self.db).sync_review_fact(cursor, review)
            return int(review.review_id)

    def get_employee_reviews(self, employee_id: str) -> List[Dict[str, Any]]:
        eid = validate_employee_id(employee_id)
        sql = f"""
            SELECT r.review_id, r.employee_id, p.project_name, r.review_period,
                   r.review_date, r.performance_score, r.rating,
                   r.productivity_index, r.reviewer_comments
            FROM {self.oltp('PerformanceReviews')} r
            JOIN {self.oltp('Projects')} p ON r.project_id = p.project_id
            WHERE r.employee_id = %s
            ORDER BY r.review_date DESC
        """
        return self.db.execute_query(sql, (eid,))

    def get_recent_reviews(self, limit: int = 100) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT r.review_id, r.employee_id, r.project_id, e.employee_name, p.project_name,
                   p.start_date AS project_start_date, p.end_date AS project_end_date,
                   r.review_period, r.review_date, r.performance_score,
                   r.rating, r.productivity_index, r.reviewer_comments
            FROM {self.oltp('PerformanceReviews')} r
            JOIN {self.oltp('Employees')} e ON r.employee_id = e.employee_id
            JOIN {self.oltp('Projects')} p ON r.project_id = p.project_id
            ORDER BY r.review_date DESC, r.review_id DESC
            LIMIT %s
        """
        return self.db.execute_query(sql, (limit,))