"""Data cleaning, normalization, deduplication, and validation for ETL."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

import pandas as pd

from src.utils.logger import get_logger
from src.utils.validators import EMP_ID_REGEX

logger = get_logger(__name__)

DEPT_NORMALIZATION = {
    "r&d": "Research & Development",
    "research and development": "Research & Development",
    "research & development": "Research & Development",
    "sales": "Sales",
    "hr": "Human Resources",
    "human resources": "Human Resources",
}


@dataclass
class CleaningMetrics:
    input_rows: int
    valid_rows: int
    deduplicated_rows: int
    rejected_rows: int


class DataCleaner:
    """Cleans, normalizes, and deduplicates staging DataFrames before loading."""

    @staticmethod
    def normalize_department(value: str) -> str:
        if not isinstance(value, str):
            return "Research & Development"
        cleaned = value.strip()
        return DEPT_NORMALIZATION.get(cleaned.lower(), cleaned)

    @staticmethod
    def to_date_key(date_series: pd.Series) -> pd.Series:
        dt = pd.to_datetime(date_series, errors="coerce")
        return (dt.dt.year * 10000 + dt.dt.month * 100 + dt.dt.day).astype("Int64")

    def clean_employees(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, CleaningMetrics]:
        input_n = len(df)
        work = df.copy()

        # Normalize identifiers and strings
        work["employee_id"] = work["employee_id"].astype(str).str.strip().str.upper()
        work["email"] = work["email"].astype(str).str.strip().str.lower()
        work["department"] = work["department"].apply(self.normalize_department)
        work["job_role"] = work["job_role"].astype(str).str.strip()
        work["salary"] = pd.to_numeric(work["salary"], errors="coerce")
        work["age"] = pd.to_numeric(work["age"], errors="coerce")

        # Validate required fields
        valid_mask = (
            work["employee_id"].str.match(EMP_ID_REGEX)
            & work["salary"].notna()
            & (work["salary"] > 0)
            & work["age"].between(18, 100)
        )
        rejected_n = int((~valid_mask).sum())
        work = work.loc[valid_mask].copy()

        before_dedup = len(work)
        work = work.drop_duplicates(subset=["employee_id"], keep="last").reset_index(drop=True)
        dedup_n = before_dedup - len(work)

        metrics = CleaningMetrics(
            input_rows=input_n,
            valid_rows=len(work),
            deduplicated_rows=dedup_n,
            rejected_rows=rejected_n,
        )
        logger.info("Cleaned employees: %s", metrics)
        return work, metrics

    def clean_scd2_history(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, CleaningMetrics]:
        input_n = len(df)
        work = df.copy()
        work["employee_id"] = work["employee_id"].astype(str).str.strip().str.upper()
        work["department"] = work["department"].apply(self.normalize_department)
        work["job_role"] = work["job_role"].astype(str).str.strip()
        work["salary"] = pd.to_numeric(work["salary"], errors="coerce")
        from datetime import date as _date
        def _parse_iso_date(val):
            try:
                return _date.fromisoformat(str(val).strip()[:10])
            except Exception:
                return None
        work["effective_start_date"] = work["effective_start_date"].map(_parse_iso_date)
        work["effective_end_date"] = work["effective_end_date"].map(_parse_iso_date)

        valid_mask = (
            work["employee_id"].str.match(EMP_ID_REGEX)
            & work["salary"].notna()
            & (work["salary"] > 0)
            & work["effective_start_date"].notna()
            & work["effective_end_date"].notna()
            & (work["effective_end_date"] >= work["effective_start_date"])
        )
        rejected_n = int((~valid_mask).sum())
        work = work.loc[valid_mask].copy()

        before_dedup = len(work)
        work = work.drop_duplicates(
            subset=["employee_id", "effective_start_date"], keep="last"
        ).reset_index(drop=True)
        dedup_n = before_dedup - len(work)

        metrics = CleaningMetrics(
            input_rows=input_n,
            valid_rows=len(work),
            deduplicated_rows=dedup_n,
            rejected_rows=rejected_n,
        )
        logger.info("Cleaned SCD2 history: %s", metrics)
        return work, metrics

    def clean_reviews(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, CleaningMetrics]:
        input_n = len(df)
        work = df.copy()
        work["employee_id"] = work["employee_id"].astype(str).str.strip().str.upper()
        work["project_id"] = pd.to_numeric(work["project_id"], errors="coerce")
        work["performance_score"] = pd.to_numeric(work["performance_score"], errors="coerce")
        work["rating"] = pd.to_numeric(work["rating"], errors="coerce")
        work["productivity_index"] = pd.to_numeric(work["productivity_index"], errors="coerce").fillna(75.0)
        work["review_date_key"] = self.to_date_key(work["review_date"])

        valid_mask = (
            work["employee_id"].str.match(EMP_ID_REGEX)
            & work["project_id"].notna()
            & work["performance_score"].between(1.0, 5.0)
            & work["rating"].between(1, 5)
            & work["review_date_key"].notna()
        )
        rejected_n = int((~valid_mask).sum())
        work = work.loc[valid_mask].copy()

        before_dedup = len(work)
        work = work.drop_duplicates(
            subset=["employee_id", "project_id", "review_period"], keep="last"
        ).reset_index(drop=True)
        dedup_n = before_dedup - len(work)

        metrics = CleaningMetrics(
            input_rows=input_n,
            valid_rows=len(work),
            deduplicated_rows=dedup_n,
            rejected_rows=rejected_n,
        )
        logger.info("Cleaned reviews: %s", metrics)
        return work, metrics
