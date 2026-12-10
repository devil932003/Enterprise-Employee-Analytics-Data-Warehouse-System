"""DimensionLoader: Idempotent loading of Dim_Date, Dim_Department, Dim_Project, and SCD2 Dim_Employee."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from src.managers.base_manager import BaseManager

OPEN_ENDED_DATE = "9999-12-31"


@dataclass
class LoadStats:
    inserted: int = 0
    updated: int = 0
    skipped: int = 0


class DimensionLoader(BaseManager):
    """Loads all Star Schema dimensions idempotently in batches."""

    @staticmethod
    def _compute_hash(dept: str, role: str, level: int, salary: float, status: str) -> str:
        raw = f"{dept}|{role}|{level}|{salary:.2f}|{status}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def ensure_dim_date(self, start_date: date = date(2015, 1, 1), end_date: date = date(2030, 12, 31)) -> int:
        existing = self.db.execute_query(f"SELECT COUNT(*) AS cnt FROM {self.dw('Dim_Date')}")
        if existing and int(existing[0]["cnt"]) > 0:
            return 0

        rows: List[Tuple[Any, ...]] = []
        curr = start_date
        while curr <= end_date:
            dk = int(curr.strftime("%Y%m%d"))
            rows.append(
                (
                    dk,
                    curr.isoformat(),
                    curr.day,
                    curr.month,
                    curr.strftime("%B"),
                    (curr.month - 1) // 3 + 1,
                    curr.year,
                    curr.strftime("%A"),
                    1 if curr.weekday() >= 5 else 0,
                )
            )
            curr += timedelta(days=1)

        if self.db.backend == "mysql":
            sql = f"""
                INSERT IGNORE INTO {self.dw('Dim_Date')} (
                    date_key, full_date, day, month, month_name, quarter, year, weekday, weekend_flag
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
        else:
            sql = f"""
                INSERT OR IGNORE INTO {self.dw('Dim_Date')} (
                    date_key, full_date, day, month, month_name, quarter, year, weekday, weekend_flag
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
        inserted = self.db.execute_many(sql, rows, batch_size=5000)
        self.logger.info("Populated Dim_Date with %d calendar rows", inserted)
        return inserted

    def load_dim_department(self, dept_df: pd.DataFrame) -> LoadStats:
        stats = LoadStats()
        existing_rows = self.db.execute_query(
            f"SELECT department_id, department_name, cost_center, location FROM {self.dw('Dim_Department')}"
        )
        existing_map = {int(r["department_id"]): r for r in existing_rows}

        to_insert: List[Tuple[Any, ...]] = []
        for _, row in dept_df.iterrows():
            did = int(row["department_id"])
            if did in existing_map:
                stats.skipped += 1
                continue
            to_insert.append(
                (
                    did,
                    str(row["department_code"]),
                    str(row["department_name"]),
                    str(row["cost_center"]),
                    str(row["location"]),
                )
            )

        if to_insert:
            sql = f"""
                INSERT INTO {self.dw('Dim_Department')} (
                    department_id, department_code, department_name, cost_center, location
                ) VALUES (%s, %s, %s, %s, %s)
            """
            self.db.execute_many(sql, to_insert)
            stats.inserted = len(to_insert)
        return stats

    def load_dim_project(self, proj_df: pd.DataFrame) -> LoadStats:
        stats = LoadStats()
        existing_rows = self.db.execute_query(
            f"SELECT project_id, status, budget FROM {self.dw('Dim_Project')}"
        )
        existing_map = {int(r["project_id"]): r for r in existing_rows}

        to_insert: List[Tuple[Any, ...]] = []
        to_update: List[Tuple[Any, ...]] = []
        for _, row in proj_df.iterrows():
            pid = int(row["project_id"])
            end_dt = str(row["end_date"]) if pd.notna(row.get("end_date")) else None
            if pid not in existing_map:
                to_insert.append(
                    (
                        pid,
                        str(row["project_code"]),
                        str(row["project_name"]),
                        str(row["department_name"]),
                        str(row["project_category"]),
                        str(row["status"]),
                        str(row["start_date"]),
                        end_dt,
                        float(row["budget"]),
                    )
                )
            else:
                ex = existing_map[pid]
                if ex["status"] != str(row["status"]) or abs(float(ex["budget"]) - float(row["budget"])) > 1e-6:
                    to_update.append((str(row["status"]), float(row["budget"]), pid))
                else:
                    stats.skipped += 1

        if to_insert:
            sql = f"""
                INSERT INTO {self.dw('Dim_Project')} (
                    project_id, project_code, project_name, department_name,
                    project_category, status, start_date, end_date, budget
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            self.db.execute_many(sql, to_insert)
            stats.inserted = len(to_insert)

        if to_update:
            upd_sql = f"UPDATE {self.dw('Dim_Project')} SET status = %s, budget = %s WHERE project_id = %s"
            self.db.execute_many(upd_sql, to_update)
            stats.updated = len(to_update)

        return stats

    def load_dim_employee_scd2(
        self,
        scd2_df: pd.DataFrame,
        emp_meta_df: Optional[pd.DataFrame] = None,
        batch_size: int = 5000,
    ) -> LoadStats:
        """
        Idempotent SCD Type 2 loader.
        - If an employee has no rows in Dim_Employee, inserts all their historical versions.
        - If an employee already exists and their current record_hash changed, expires the
          existing current row and inserts a new current version.
        - If unchanged, skips without creating duplicates.
        """
        stats = LoadStats()
        meta_map: Dict[str, Dict[str, Any]] = {}
        if emp_meta_df is not None and not emp_meta_df.empty:
            for row in emp_meta_df.to_dict("records"):
                meta_map[str(row["employee_id"])] = row

        existing_rows = self.db.execute_query(
            f"""
            SELECT employee_key, employee_id, effective_start_date, record_hash, is_current
            FROM {self.dw('Dim_Employee')}
            """
        )
        existing_keys = {(r["employee_id"], str(r["effective_start_date"])) for r in existing_rows}
        current_map = {
            r["employee_id"]: r for r in existing_rows if int(r["is_current"]) == 1
        }

        to_insert: List[Tuple[Any, ...]] = []
        to_expire: List[Tuple[Any, ...]] = []

        for row in scd2_df.to_dict("records"):
            eid = str(row["employee_id"])
            eff_start = str(row["effective_start_date"])
            eff_end = str(row["effective_end_date"])
            is_curr = bool(row["is_current"])
            dept = str(row["department"])
            role = str(row["job_role"])
            level = int(row["job_level"])
            salary = float(row["salary"])
            status = str(row["status"])
            rhash = self._compute_hash(dept, role, level, salary, status)

            if (eid, eff_start) in existing_keys:
                stats.skipped += 1
                continue

            # If this is a new current version for an existing employee whose attributes changed
            if is_curr and eid in current_map:
                curr_rec = current_map[eid]
                if curr_rec["record_hash"] == rhash:
                    stats.skipped += 1
                    continue
                curr_start = date.fromisoformat(str(curr_rec["effective_start_date"]))
                new_start = date.fromisoformat(eff_start)
                if new_start <= curr_start:
                    new_start = curr_start + timedelta(days=1)
                    eff_start = new_start.isoformat()
                expire_end = (new_start - timedelta(days=1)).isoformat()
                to_expire.append((expire_end, curr_rec["employee_key"]))

            meta = meta_map.get(eid, {})
            to_insert.append(
                (
                    eid,
                    str(row["employee_name"]),
                    meta.get("email"),
                    meta.get("gender"),
                    int(meta["age"]) if meta.get("age") is not None else None,
                    dept,
                    role,
                    level,
                    salary,
                    str(meta["hire_date"]) if meta.get("hire_date") else None,
                    status,
                    str(meta.get("attrition", "Yes" if status in ("Resigned", "Terminated") else "No")),
                    eff_start,
                    eff_end,
                    1 if is_curr else 0,
                    str(row.get("change_reason", "ETL Load")),
                    rhash,
                )
            )
            existing_keys.add((eid, eff_start))

        if to_expire:
            exp_sql = f"""
                UPDATE {self.dw('Dim_Employee')}
                   SET effective_end_date = %s,
                       is_current = 0
                 WHERE employee_key = %s
            """
            self.db.execute_many(exp_sql, to_expire, batch_size=batch_size)
            stats.updated = len(to_expire)

        if to_insert:
            ins_sql = f"""
                INSERT INTO {self.dw('Dim_Employee')} (
                    employee_id, employee_name, email, gender, age,
                    department, job_role, job_level, salary, hire_date,
                    status, attrition, effective_start_date, effective_end_date,
                    is_current, change_reason, record_hash
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            self.db.execute_many(ins_sql, to_insert, batch_size=batch_size)
            stats.inserted = len(to_insert)

        self.logger.info("Dim_Employee SCD2 load stats: %s", stats)
        return stats
