"""ETLPipeline: End-to-end Extract-Transform-Load orchestrator."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from config.settings import get_settings
from src.database.db_manager import DatabaseConnection
from src.etl.data_cleaner import DataCleaner
from src.etl.dimension_loader import DimensionLoader
from src.etl.fact_loader import FactLoader
from src.managers.base_manager import BaseManager


@dataclass
class ETLRunResult:
    departments_inserted: int
    projects_inserted: int
    employees_oltp_inserted: int
    dim_employee_inserted: int
    dim_employee_updated: int
    dim_employee_skipped: int
    facts_inserted: int
    facts_updated: int
    facts_skipped: int
    facts_rejected: int
    duration_seconds: float


class ETLPipeline(BaseManager):
    """Orchestrates Staging/CSV -> OLTP -> Star Schema Data Warehouse ETL."""

    def __init__(self, db: Optional[DatabaseConnection] = None) -> None:
        super().__init__(db=db)
        self.cleaner = DataCleaner()
        self.dim_loader = DimensionLoader(db=self.db)
        self.fact_loader = FactLoader(db=self.db)

    def _log_batch(
        self,
        step_name: str,
        inserted: int,
        updated: int,
        skipped: int,
        rejected: int,
        status: str,
        message: str = "",
    ) -> None:
        sql = f"""
            INSERT INTO {self.stg('etl_batch_log')} (
                pipeline_name, step_name, inserted_count, updated_count,
                skipped_count, rejected_count, status, finished_at, message
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s)
        """
        try:
            self.db.execute_non_query(
                sql,
                ("enterprise_hr_etl", step_name, inserted, updated, skipped, rejected, status, message),
            )
        except Exception as exc:
            self.logger.warning("Could not write etl_batch_log: %s", exc)

    def load_oltp_from_dataframes(
        self,
        dept_df: pd.DataFrame,
        proj_df: pd.DataFrame,
        emp_df: pd.DataFrame,
        assign_df: Optional[pd.DataFrame] = None,
        reviews_df: Optional[pd.DataFrame] = None,
        batch_size: int = 5000,
    ) -> int:
        """Idempotently load OLTP tables from cleaned DataFrames."""
        if "status" in emp_df.columns and emp_df["status"].eq("On Leave").any():
            emp_df = emp_df.copy()
            emp_df["status"] = emp_df["status"].replace({"On Leave": "Active"})

        # 1. Departments
        existing_depts = {
            r["department_name"]: int(r["department_id"])
            for r in self.db.execute_query(f"SELECT department_id, department_name FROM {self.oltp('Departments')}")
        }
        dept_rows = []
        for r in dept_df.to_dict("records"):
            if r["department_name"] not in existing_depts:
                dept_rows.append(
                    (int(r["department_id"]), r["department_code"], r["department_name"], r["cost_center"], r["location"])
                )
        if dept_rows:
            self.db.execute_many(
                f"INSERT INTO {self.oltp('Departments')} (department_id, department_code, department_name, cost_center, location) VALUES (%s, %s, %s, %s, %s)",
                dept_rows,
            )
        dept_map = {
            r["department_name"]: int(r["department_id"])
            for r in self.db.execute_query(f"SELECT department_id, department_name FROM {self.oltp('Departments')}")
        }

        # 2. EmployeeStatus
        existing_statuses = {
            r["status_name"]: int(r["status_id"])
            for r in self.db.execute_query(f"SELECT status_id, status_name FROM {self.oltp('EmployeeStatus')}")
        }
        for sid, sname, active in [(1, "Active", 1), (3, "Resigned", 0), (4, "Terminated", 0)]:
            if sname not in existing_statuses:
                self.db.execute_non_query(
                    f"INSERT INTO {self.oltp('EmployeeStatus')} (status_id, status_name, is_active_flag) VALUES (%s, %s, %s)",
                    (sid, sname, active),
                )
        status_map = {
            r["status_name"]: int(r["status_id"])
            for r in self.db.execute_query(f"SELECT status_id, status_name FROM {self.oltp('EmployeeStatus')}")
        }

        # 3. JobRoles
        existing_roles = {
            r["role_name"]: int(r["role_id"])
            for r in self.db.execute_query(f"SELECT role_id, role_name FROM {self.oltp('JobRoles')}")
        }
        new_roles = []
        for pair in emp_df[["job_role", "department"]].drop_duplicates(subset=["job_role"]).to_dict("records"):
            rname = str(pair["job_role"])
            if rname not in existing_roles:
                new_roles.append((rname, dept_map[str(pair["department"])]))
        if new_roles:
            self.db.execute_many(
                f"INSERT INTO {self.oltp('JobRoles')} (role_name, department_id) VALUES (%s, %s)",
                new_roles,
            )
        role_map = {
            r["role_name"]: int(r["role_id"])
            for r in self.db.execute_query(f"SELECT role_id, role_name FROM {self.oltp('JobRoles')}")
        }

        # 4. Employees
        existing_emps = {
            r["employee_id"]
            for r in self.db.execute_query(f"SELECT employee_id FROM {self.oltp('Employees')}")
        }
        emp_rows: List[Tuple[Any, ...]] = []
        for r in emp_df.to_dict("records"):
            eid = str(r["employee_id"])
            if eid in existing_emps:
                continue
            term_dt = str(r["termination_date"]) if pd.notna(r.get("termination_date")) else None
            emp_rows.append(
                (
                    eid,
                    str(r["first_name"]),
                    str(r["last_name"]),
                    str(r["employee_name"]),
                    str(r["email"]),
                    str(r["gender"]),
                    int(r["age"]),
                    dept_map[str(r["department"])],
                    role_map[str(r["job_role"])],
                    int(r["job_level"]),
                    float(r["salary"]),
                    str(r["hire_date"]),
                    term_dt,
                    status_map[str(r["status"])],
                    str(r["attrition"]),
                    int(r.get("education_level", 3)),
                    str(r.get("education_field", "Other")),
                    int(r.get("total_working_years", 0)),
                    int(r.get("years_at_company", 0)),
                    int(r.get("work_life_balance", 3)),
                    int(r.get("job_satisfaction", 3)),
                    str(r.get("over_time", "No")),
                )
            )
        if emp_rows:
            self.db.execute_many(
                f"""
                INSERT INTO {self.oltp('Employees')} (
                    employee_id, first_name, last_name, employee_name, email,
                    gender, age, department_id, role_id, job_level, salary,
                    hire_date, termination_date, status_id, attrition,
                    education_level, education_field, total_working_years,
                    years_at_company, work_life_balance, job_satisfaction, over_time
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                emp_rows,
                batch_size=batch_size,
            )

        # 5. Projects
        existing_projs = {
            int(r["project_id"])
            for r in self.db.execute_query(f"SELECT project_id FROM {self.oltp('Projects')}")
        }
        proj_rows = []
        for r in proj_df.to_dict("records"):
            pid = int(r["project_id"])
            if pid in existing_projs:
                continue
            end_dt = str(r["end_date"]) if pd.notna(r.get("end_date")) else None
            proj_rows.append(
                (
                    pid,
                    str(r["project_code"]),
                    str(r["project_name"]),
                    dept_map[str(r["department_name"])],
                    str(r["project_category"]),
                    str(r["status"]),
                    str(r["start_date"]),
                    end_dt,
                    float(r["budget"]),
                )
            )
        if proj_rows:
            self.db.execute_many(
                f"""
                INSERT INTO {self.oltp('Projects')} (
                    project_id, project_code, project_name, department_id,
                    project_category, status, start_date, end_date, budget
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                proj_rows,
            )

        # 6. Assignments
        if assign_df is not None and not assign_df.empty:
            existing_assign = {
                (r["employee_id"], int(r["project_id"]), str(r["start_date"]))
                for r in self.db.execute_query(
                    f"SELECT employee_id, project_id, start_date FROM {self.oltp('EmployeeAssignments')}"
                )
            }
            assign_rows = []
            for r in assign_df.to_dict("records"):
                key = (str(r["employee_id"]), int(r["project_id"]), str(r["start_date"]))
                if key in existing_assign:
                    continue
                end_dt = str(r["end_date"]) if pd.notna(r.get("end_date")) else None
                assign_rows.append(
                    (
                        key[0],
                        key[1],
                        float(r["allocation_pct"]),
                        key[2],
                        end_dt,
                        str(r.get("role_on_project", "Contributor")),
                        1 if bool(r["is_active"]) else 0,
                    )
                )
            if assign_rows:
                self.db.execute_many(
                    f"""
                    INSERT INTO {self.oltp('EmployeeAssignments')} (
                        employee_id, project_id, allocation_pct, start_date,
                        end_date, role_on_project, is_active
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    assign_rows,
                    batch_size=batch_size,
                )

        # 7. Reviews
        if reviews_df is not None and not reviews_df.empty:
            existing_revs = {
                (r["employee_id"], int(r["project_id"]), str(r["review_period"]))
                for r in self.db.execute_query(
                    f"SELECT employee_id, project_id, review_period FROM {self.oltp('PerformanceReviews')}"
                )
            }
            rev_rows = []
            for r in reviews_df.to_dict("records"):
                key = (str(r["employee_id"]), int(r["project_id"]), str(r["review_period"]))
                if key in existing_revs:
                    continue
                rev_rows.append(
                    (
                        key[0],
                        key[1],
                        str(r["review_date"]),
                        key[2],
                        float(r["performance_score"]),
                        int(r["rating"]),
                        float(r["productivity_index"]),
                        str(r.get("reviewer_comments", "")),
                    )
                )
            if rev_rows:
                self.db.execute_many(
                    f"""
                    INSERT INTO {self.oltp('PerformanceReviews')} (
                        employee_id, project_id, review_date, review_period,
                        performance_score, rating, productivity_index, reviewer_comments
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    rev_rows,
                    batch_size=batch_size,
                )

        return len(emp_rows)

    def run_from_staging(self, batch_size: int = 5000) -> ETLRunResult:
        """Load staged records into OLTP and the Data Warehouse."""
        t0 = datetime.now()
        dept_df = self._read_staging_dataframe(
            "stg_departments",
            ["department_id", "department_code", "department_name", "cost_center", "location"],
        )
        proj_df = self._read_staging_dataframe(
            "stg_projects",
            [
                "project_id", "project_code", "project_name", "department_id",
                "department_name", "project_category", "status", "start_date",
                "end_date", "budget",
            ],
        )
        emp_raw = self._read_staging_dataframe(
            "stg_employees",
            [
                "employee_id", "first_name", "last_name", "employee_name", "email",
                "gender", "age", "department_id", "department", "job_role",
                "job_level", "salary", "hire_date", "termination_date", "status",
                "attrition", "education_level", "education_field", "total_working_years",
                "years_at_company", "work_life_balance", "job_satisfaction", "over_time",
                "base_performance_rating",
            ],
        )
        scd2_raw = self._read_staging_dataframe(
            "stg_employee_history_scd2",
            [
                "employee_id", "employee_name", "department", "job_role", "job_level",
                "salary", "status", "effective_start_date", "effective_end_date",
                "is_current", "change_reason",
            ],
        )
        assign_df = self._read_staging_dataframe(
            "stg_employee_assignments",
            [
                "employee_id", "project_id", "allocation_pct", "start_date", "end_date",
                "role_on_project", "is_active",
            ],
        )
        rev_raw = self._read_staging_dataframe(
            "stg_performance_reviews",
            [
                "employee_id", "project_id", "review_date", "review_period",
                "performance_score", "rating", "productivity_index", "reviewer_comments",
            ],
        )

        for table_name, frame in (
            ("stg_departments", dept_df),
            ("stg_projects", proj_df),
            ("stg_employees", emp_raw),
            ("stg_employee_history_scd2", scd2_raw),
        ):
            if frame.empty:
                raise ValueError(
                    f"Required staging table {table_name} is empty. Load the generated CSVs into staging first."
                )

        return self._run_from_dataframes(
            dept_df, proj_df, emp_raw, scd2_raw, assign_df, rev_raw, batch_size, t0
        )

    def _read_staging_dataframe(self, table_name: str, columns: List[str]) -> pd.DataFrame:
        column_sql = ", ".join(columns)
        rows = self.db.execute_query(
            f"SELECT {column_sql} FROM {self.stg(table_name)}"
        )
        return pd.DataFrame(rows, columns=columns)

    def run_from_csv(self, data_dir: Optional[Path] = None, batch_size: int = 5000) -> ETLRunResult:
        """Execute the ETL pipeline directly from generated CSVs."""
        t0 = datetime.now()
        settings = get_settings()
        src_dir = Path(data_dir or settings.generated_data_dir)

        dept_df = pd.read_csv(src_dir / "departments.csv")
        proj_df = pd.read_csv(src_dir / "projects.csv")
        emp_raw = pd.read_csv(src_dir / "employees_current.csv")
        scd2_raw = pd.read_csv(src_dir / "employee_history_scd2.csv")
        assign_df = pd.read_csv(src_dir / "employee_assignments.csv")
        rev_raw = pd.read_csv(src_dir / "performance_reviews.csv")
        return self._run_from_dataframes(
            dept_df, proj_df, emp_raw, scd2_raw, assign_df, rev_raw, batch_size, t0
        )

    def _run_from_dataframes(
        self,
        dept_df: pd.DataFrame,
        proj_df: pd.DataFrame,
        emp_raw: pd.DataFrame,
        scd2_raw: pd.DataFrame,
        assign_df: pd.DataFrame,
        rev_raw: pd.DataFrame,
        batch_size: int,
        t0: datetime,
    ) -> ETLRunResult:
        """Clean source frames and load them through OLTP into the warehouse."""
        if "status" in emp_raw.columns and emp_raw["status"].eq("On Leave").any():
            emp_raw = emp_raw.copy()
            emp_raw["status"] = emp_raw["status"].replace({"On Leave": "Active"})
        if "status" in scd2_raw.columns and scd2_raw["status"].eq("On Leave").any():
            scd2_raw = scd2_raw.copy()
            scd2_raw["status"] = scd2_raw["status"].replace({"On Leave": "Active"})

        emp_df, emp_metrics = self.cleaner.clean_employees(emp_raw)
        scd2_df, scd2_metrics = self.cleaner.clean_scd2_history(scd2_raw)
        rev_df, rev_metrics = self.cleaner.clean_reviews(rev_raw)

        oltp_emp_inserted = self.load_oltp_from_dataframes(
            dept_df, proj_df, emp_df, assign_df, rev_df, batch_size=batch_size
        )

        # Load Star Schema Dimensions BEFORE Fact Table
        self.dim_loader.ensure_dim_date()
        dept_stats = self.dim_loader.load_dim_department(dept_df)
        proj_stats = self.dim_loader.load_dim_project(proj_df)
        emp_dw_stats = self.dim_loader.load_dim_employee_scd2(
            scd2_df, emp_meta_df=emp_df, batch_size=batch_size
        )
        self._log_batch(
            "load_dim_employee_scd2",
            emp_dw_stats.inserted,
            emp_dw_stats.updated,
            emp_dw_stats.skipped,
            scd2_metrics.rejected_rows,
            "SUCCESS",
        )

        # Load facts from OLTP so app-entered edits remain the source of truth on later ETL runs.
        oltp_reviews = self.db.execute_query(
            f"""
            SELECT review_id, employee_id, project_id, review_date, review_period,
                   performance_score, rating, productivity_index
            FROM {self.oltp('PerformanceReviews')}
            """
        )
        fact_reviews_df = pd.DataFrame(oltp_reviews)
        if not fact_reviews_df.empty:
            review_dates = pd.to_datetime(fact_reviews_df["review_date"])
            fact_reviews_df["review_date"] = review_dates.dt.strftime("%Y-%m-%d")
            fact_reviews_df["review_date_key"] = review_dates.dt.strftime("%Y%m%d").astype(int)

        # Load Fact Table
        emp_dept_map = dict(zip(emp_df["employee_id"], emp_df["department"]))
        fact_stats = self.fact_loader.load_fact_performance_reviews(
            fact_reviews_df, emp_dept_map=emp_dept_map, batch_size=batch_size
        )
        self._log_batch(
            "load_fact_performance_reviews",
            fact_stats.inserted,
            fact_stats.updated,
            fact_stats.skipped,
            fact_stats.rejected + rev_metrics.rejected_rows,
            "SUCCESS",
        )

        elapsed = round((datetime.now() - t0).total_seconds(), 2)
        return ETLRunResult(
            departments_inserted=dept_stats.inserted,
            projects_inserted=proj_stats.inserted,
            employees_oltp_inserted=oltp_emp_inserted,
            dim_employee_inserted=emp_dw_stats.inserted,
            dim_employee_updated=emp_dw_stats.updated,
            dim_employee_skipped=emp_dw_stats.skipped,
            facts_inserted=fact_stats.inserted,
            facts_updated=fact_stats.updated,
            facts_skipped=fact_stats.skipped,
            facts_rejected=fact_stats.rejected + rev_metrics.rejected_rows,
            duration_seconds=elapsed,
        )
