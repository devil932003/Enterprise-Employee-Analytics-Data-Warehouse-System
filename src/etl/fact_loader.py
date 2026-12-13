"""FactLoader: Resolves surrogate keys and loads Fact_PerformanceReviews idempotently."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Tuple

import pandas as pd

from src.entities.review import PerformanceReview
from src.managers.base_manager import BaseManager


@dataclass
class FactLoadStats:
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    rejected: int = 0


class FactLoader(BaseManager):
    """Loads Fact_PerformanceReviews with surrogate key resolution and idempotency."""

    def load_fact_performance_reviews(
        self,
        reviews_df: pd.DataFrame,
        emp_dept_map: Dict[str, str],
        batch_size: int = 5000,
    ) -> FactLoadStats:
        stats = FactLoadStats()
        if reviews_df.empty:
            return stats

        # Build surrogate key lookup maps
        dept_rows = self.db.execute_query(
            f"SELECT department_key, department_name FROM {self.dw('Dim_Department')}"
        )
        dept_key_map = {r["department_name"]: int(r["department_key"]) for r in dept_rows}

        proj_rows = self.db.execute_query(
            f"SELECT project_key, project_id, department_name FROM {self.dw('Dim_Project')}"
        )
        proj_key_map = {int(r["project_id"]): int(r["project_key"]) for r in proj_rows}
        proj_dept_map = {int(r["project_id"]): r["department_name"] for r in proj_rows}

        # Load Dim_Employee versions for point-in-time surrogate key resolution
        emp_rows = self.db.execute_query(
            f"""
            SELECT employee_key, employee_id, department, effective_start_date, effective_end_date, is_current
            FROM {self.dw('Dim_Employee')}
            """
        )
        emp_versions: Dict[str, List[Tuple[str, str, int, str, int]]] = {}
        for r in emp_rows:
            eid = r["employee_id"]
            emp_versions.setdefault(eid, []).append(
                (
                    str(r["effective_start_date"]),
                    str(r["effective_end_date"]),
                    int(r["employee_key"]),
                    str(r["department"]),
                    int(r["is_current"]),
                )
            )

        existing_facts = {
            r["business_review_key"]: r
            for r in self.db.execute_query(
                f"""
                SELECT business_review_key, employee_key, project_key, department_key,
                       review_date_key, performance_score, rating, productivity_index, review_count
                FROM {self.dw('Fact_PerformanceReviews')}
                """
            )
        }

        to_insert: List[Tuple[Any, ...]] = []
        to_update: List[Tuple[Any, ...]] = []
        for row in reviews_df.to_dict("records"):
            eid = str(row["employee_id"])
            pid = int(row["project_id"])
            period = str(row["review_period"])
            rev_date_str = str(row["review_date"])
            biz_key = f"{eid}|{pid}|{period}"

            proj_key = proj_key_map.get(pid)
            versions = emp_versions.get(eid)
            if not proj_key or not versions:
                stats.rejected += 1
                continue

            # Point-in-time SCD2 surrogate key match
            matched_emp_key = None
            matched_dept_name = None
            for start_s, end_s, ekey, dname, is_curr in versions:
                if start_s <= rev_date_str <= end_s:
                    matched_emp_key = ekey
                    matched_dept_name = dname
                    break
            if matched_emp_key is None:
                # Fallback to current version if review_date predates earliest effective_start
                curr_versions = [v for v in versions if v[4] == 1] or versions
                matched_emp_key = curr_versions[-1][2]
                matched_dept_name = curr_versions[-1][3]

            dept_name = matched_dept_name or emp_dept_map.get(eid) or proj_dept_map.get(pid)
            dept_key = dept_key_map.get(dept_name) if dept_name else None
            if not dept_key:
                stats.rejected += 1
                continue

            date_key = int(row["review_date_key"])
            source_id = int(row["review_id"]) if "review_id" in row and pd.notna(row["review_id"]) else None
            performance_score = float(row["performance_score"])
            rating = int(row["rating"])
            productivity_index = float(row["productivity_index"])
            existing = existing_facts.get(biz_key)

            if existing is not None:
                unchanged = (
                    int(existing["employee_key"]) == matched_emp_key
                    and int(existing["project_key"]) == proj_key
                    and int(existing["department_key"]) == dept_key
                    and int(existing["review_date_key"]) == date_key
                    and abs(float(existing["performance_score"]) - performance_score) < 1e-6
                    and int(existing["rating"]) == rating
                    and abs(float(existing["productivity_index"]) - productivity_index) < 1e-6
                    and int(existing["review_count"]) == 1
                )
                if unchanged:
                    stats.skipped += 1
                    continue
                to_update.append(
                    (
                        source_id,
                        matched_emp_key,
                        proj_key,
                        dept_key,
                        date_key,
                        period,
                        performance_score,
                        rating,
                        productivity_index,
                        1,
                        biz_key,
                    )
                )
                continue

            to_insert.append(
                (
                    source_id,
                    biz_key,
                    matched_emp_key,
                    proj_key,
                    dept_key,
                    date_key,
                    period,
                    performance_score,
                    rating,
                    productivity_index,
                    1,
                )
            )

        if to_insert:
            ins_sql = f"""
                INSERT INTO {self.dw('Fact_PerformanceReviews')} (
                    source_review_id, business_review_key, employee_key, project_key,
                    department_key, review_date_key, review_period,
                    performance_score, rating, productivity_index, review_count
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            self.db.execute_many(ins_sql, to_insert, batch_size=batch_size)
            stats.inserted = len(to_insert)

        if to_update:
            upd_sql = f"""
                UPDATE {self.dw('Fact_PerformanceReviews')}
                SET source_review_id = COALESCE(%s, source_review_id),
                    employee_key = %s,
                    project_key = %s,
                    department_key = %s,
                    review_date_key = %s,
                    review_period = %s,
                    performance_score = %s,
                    rating = %s,
                    productivity_index = %s,
                    review_count = %s
                WHERE business_review_key = %s
            """
            self.db.execute_many(upd_sql, to_update, batch_size=batch_size)
            stats.updated = len(to_update)

        self.logger.info("Fact_PerformanceReviews load stats: %s", stats)
        return stats

    def sync_review_fact(self, cursor: Any, review: PerformanceReview) -> None:
        """Insert or update one warehouse fact using the caller's transaction."""
        if review.review_id is None:
            raise ValueError("A persisted review_id is required to sync its warehouse fact.")

        review_date = review.review_date.isoformat()
        date_key = int(review.review_date.strftime("%Y%m%d"))
        self._ensure_review_date(cursor, review.review_date)

        cursor.execute(
            self.db._adapt_sql(
                f"""
                SELECT employee_key, department
                FROM {self.dw('Dim_Employee')}
                WHERE employee_id = %s
                  AND effective_start_date <= %s
                  AND effective_end_date >= %s
                ORDER BY is_current DESC
                LIMIT 1
                """
            ),
            (review.employee_id, review_date, review_date),
        )
        employee_row = cursor.fetchone()
        if not employee_row:
            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    SELECT employee_key, department
                    FROM {self.dw('Dim_Employee')}
                    WHERE employee_id = %s AND is_current = 1
                    ORDER BY employee_key DESC
                    LIMIT 1
                    """
                ),
                (review.employee_id,),
            )
            employee_row = cursor.fetchone()
        if not employee_row:
            raise ValueError(f"No warehouse employee dimension found for {review.employee_id}.")

        cursor.execute(
            self.db._adapt_sql(
                f"SELECT project_key FROM {self.dw('Dim_Project')} WHERE project_id = %s"
            ),
            (review.project_id,),
        )
        project_row = cursor.fetchone()
        if not project_row:
            raise ValueError(f"No warehouse project dimension found for project {review.project_id}.")

        cursor.execute(
            self.db._adapt_sql(
                f"SELECT department_key FROM {self.dw('Dim_Department')} WHERE department_name = %s"
            ),
            (employee_row["department"],),
        )
        department_row = cursor.fetchone()
        if not department_row:
            raise ValueError(
                f"No warehouse department dimension found for '{employee_row['department']}'."
            )

        business_key = f"{review.employee_id}|{review.project_id}|{review.review_period}"
        cursor.execute(
            self.db._adapt_sql(
                f"""
                SELECT review_fact_key, business_review_key
                FROM {self.dw('Fact_PerformanceReviews')}
                WHERE source_review_id = %s
                LIMIT 1
                """
            ),
            (review.review_id,),
        )
        existing = cursor.fetchone()
        if existing and existing["business_review_key"] != business_key:
            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    SELECT review_fact_key FROM {self.dw('Fact_PerformanceReviews')}
                    WHERE business_review_key = %s AND review_fact_key <> %s
                    LIMIT 1
                    """
                ),
                (business_key, existing["review_fact_key"]),
            )
            if cursor.fetchone():
                raise ValueError(
                    f"Warehouse review business key '{business_key}' already exists."
                )
        elif not existing:
            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    SELECT review_fact_key, business_review_key
                    FROM {self.dw('Fact_PerformanceReviews')}
                    WHERE business_review_key = %s
                    LIMIT 1
                    """
                ),
                (business_key,),
            )
            existing = cursor.fetchone()

        values = (
            int(employee_row["employee_key"]),
            int(project_row["project_key"]),
            int(department_row["department_key"]),
            date_key,
            review.review_period,
            review.performance_score,
            review.rating,
            review.productivity_index,
        )
        if existing:
            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    UPDATE {self.dw('Fact_PerformanceReviews')}
                    SET source_review_id = COALESCE(source_review_id, %s),
                        business_review_key = %s,
                        employee_key = %s,
                        project_key = %s,
                        department_key = %s,
                        review_date_key = %s,
                        review_period = %s,
                        performance_score = %s,
                        rating = %s,
                        productivity_index = %s,
                        review_count = 1
                    WHERE review_fact_key = %s
                    """
                ),
                (review.review_id, business_key, *values, existing["review_fact_key"]),
            )
            return

        cursor.execute(
            self.db._adapt_sql(
                f"""
                INSERT INTO {self.dw('Fact_PerformanceReviews')} (
                    source_review_id, business_review_key, employee_key, project_key,
                    department_key, review_date_key, review_period,
                    performance_score, rating, productivity_index, review_count
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1)
                """
            ),
            (review.review_id, business_key, *values),
        )

    def _ensure_review_date(self, cursor: Any, review_date: date) -> None:
        date_key = int(review_date.strftime("%Y%m%d"))
        date_string = review_date.isoformat()
        cursor.execute(
            self.db._adapt_sql(
                f"SELECT date_key FROM {self.dw('Dim_Date')} WHERE date_key = %s"
            ),
            (date_key,),
        )
        if cursor.fetchone():
            return

        if self.db.backend == "mysql":
            insert_prefix = "INSERT IGNORE"
        else:
            insert_prefix = "INSERT OR IGNORE"
        cursor.execute(
            self.db._adapt_sql(
                f"""
                {insert_prefix} INTO {self.dw('Dim_Date')} (
                    date_key, full_date, day, month, month_name, quarter, year, weekday, weekend_flag
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
            ),
            (
                date_key,
                date_string,
                review_date.day,
                review_date.month,
                review_date.strftime("%B"),
                (review_date.month - 1) // 3 + 1,
                review_date.year,
                review_date.strftime("%A"),
                1 if review_date.weekday() >= 5 else 0,
            ),
        )
