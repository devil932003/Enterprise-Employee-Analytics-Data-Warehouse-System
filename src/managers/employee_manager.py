"""EmployeeManager: OLTP CRUD + Data Warehouse SCD Type 2 history management."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from src.entities.employee import Employee
from src.managers.base_manager import BaseManager
from src.utils.validators import VALID_STATUSES, validate_employee_id

OPEN_ENDED_DATE = "9999-12-31"


class EmployeeManager(BaseManager):
    """Manages operational employees (OLTP) and SCD Type 2 history (Data Warehouse)."""

    def _resolve_department_id(self, cursor: Any, department_name: str) -> int:
        sql = self.db._adapt_sql(
            f"SELECT department_id FROM {self.oltp('Departments')} WHERE department_name = %s"
        )
        cursor.execute(sql, (department_name,))
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Department '{department_name}' does not exist.")
        return int(row["department_id"] if isinstance(row, dict) else row[0])

    def _resolve_role_id(self, cursor: Any, role_name: str, department_id: int) -> int:
        sql = self.db._adapt_sql(f"SELECT role_id FROM {self.oltp('JobRoles')} WHERE role_name = %s")
        cursor.execute(sql, (role_name,))
        row = cursor.fetchone()
        if row:
            return int(row["role_id"] if isinstance(row, dict) else row[0])
        ins_sql = self.db._adapt_sql(
            f"INSERT INTO {self.oltp('JobRoles')} (role_name, department_id) VALUES (%s, %s)"
        )
        cursor.execute(ins_sql, (role_name, department_id))
        return int(cursor.lastrowid)

    def _resolve_status_id(self, cursor: Any, status_name: str) -> int:
        sql = self.db._adapt_sql(
            f"SELECT status_id FROM {self.oltp('EmployeeStatus')} WHERE status_name = %s"
        )
        cursor.execute(sql, (status_name,))
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Employee status '{status_name}' does not exist.")
        return int(row["status_id"] if isinstance(row, dict) else row[0])

    def _ensure_sequence_seeded(self, cursor: Any) -> None:
        """Seed EmployeeIdSequence once if empty and Employees already contains EMP-XXXXXX rows."""
        chk_sql = self.db._adapt_sql(f"SELECT 1 FROM {self.oltp('EmployeeIdSequence')} LIMIT 1")
        cursor.execute(chk_sql)
        if cursor.fetchone() is not None:
            return

        if self.db.backend == "mysql":
            seed_sql = f"""
                INSERT INTO {self.oltp('EmployeeIdSequence')} (seq_id)
                SELECT max_num
                FROM (
                    SELECT COALESCE(MAX(CAST(SUBSTRING(employee_id, 5) AS UNSIGNED)), 0) AS max_num
                    FROM {self.oltp('Employees')}
                    WHERE employee_id REGEXP '^EMP-[0-9]+$'
                ) AS t
                WHERE t.max_num > 0
                  AND NOT EXISTS (SELECT 1 FROM {self.oltp('EmployeeIdSequence')})
            """
        else:
            seed_sql = """
                INSERT INTO EmployeeIdSequence (seq_id)
                SELECT COALESCE(MAX(CAST(SUBSTR(employee_id, 5) AS INTEGER)), 0)
                FROM Employees
                WHERE employee_id GLOB 'EMP-[0-9]*'
                  AND NOT EXISTS (SELECT 1 FROM EmployeeIdSequence)
                HAVING COALESCE(MAX(CAST(SUBSTR(employee_id, 5) AS INTEGER)), 0) > 0
            """
        cursor.execute(seed_sql)

    def _generate_employee_id(self, cursor: Any) -> str:
        """Generate the next concurrency-safe EMP-XXXXXX ID via database AUTO_INCREMENT."""
        self._ensure_sequence_seeded(cursor)
        if self.db.backend == "mysql":
            cursor.execute(f"INSERT INTO {self.oltp('EmployeeIdSequence')} () VALUES ()")
        else:
            cursor.execute("INSERT INTO EmployeeIdSequence DEFAULT VALUES")

        if not cursor.lastrowid:
            raise RuntimeError("Database did not return a generated sequence ID for EmployeeIdSequence.")
        seq_id = int(cursor.lastrowid)
        return validate_employee_id(f"EMP-{seq_id:06d}")

    def create_employee(self, emp: Employee) -> str:
        """Insert a new employee into OLTP and create initial SCD Type 2 record in DW."""
        was_auto = emp.employee_id is None
        try:
            with self.tx.atomic() as (_, cursor):
                eid = self._generate_employee_id(cursor) if was_auto else validate_employee_id(emp.employee_id or "")
                dept_id = self._resolve_department_id(cursor, emp.department)
                role_id = self._resolve_role_id(cursor, emp.job_role, dept_id)
                status_id = self._resolve_status_id(cursor, emp.status)

                oltp_sql = self.db._adapt_sql(
                    f"""
                    INSERT INTO {self.oltp('Employees')} (
                        employee_id, first_name, last_name, employee_name, email,
                        gender, age, department_id, role_id, job_level, salary,
                        hire_date, termination_date, status_id, attrition,
                        education_level, education_field, over_time
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """
                )
                cursor.execute(
                    oltp_sql,
                    (
                        eid,
                        emp.first_name,
                        emp.last_name,
                        emp.full_name,
                        emp.email,
                        emp.gender,
                        emp.age,
                        dept_id,
                        role_id,
                        emp.job_level,
                        emp.salary,
                        emp.hire_date.isoformat(),
                        emp.termination_date.isoformat() if emp.termination_date else None,
                        status_id,
                        emp.attrition,
                        emp.education_level,
                        emp.education_field,
                        emp.over_time,
                    ),
                )

                dw_sql = self.db._adapt_sql(
                    f"""
                    INSERT INTO {self.dw('Dim_Employee')} (
                        employee_id, employee_name, email, gender, age,
                        department, job_role, job_level, salary, hire_date,
                        status, attrition, effective_start_date, effective_end_date,
                        is_current, change_reason
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """
                )
                cursor.execute(
                    dw_sql,
                    (
                        eid,
                        emp.full_name,
                        emp.email,
                        emp.gender,
                        emp.age,
                        emp.department,
                        emp.job_role,
                        emp.job_level,
                        emp.salary,
                        emp.hire_date.isoformat(),
                        emp.status,
                        emp.attrition,
                        emp.hire_date.isoformat(),
                        OPEN_ENDED_DATE,
                        True,
                        "Initial Hire",
                    ),
                )

            emp.employee_id = eid
            self.logger.info("Created employee %s (%s)", eid, emp.full_name)
            return eid
        except Exception as exc:
            self.logger.error("Failed to create employee %s: %s", emp.employee_id or "<auto>", exc)
            raise

    def get_employee(self, employee_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single employee's current operational details."""
        eid = validate_employee_id(employee_id)
        sql = f"""
            SELECT e.employee_id, e.first_name, e.last_name, e.employee_name, e.email,
                   e.gender, e.age, d.department_name AS department, r.role_name AS job_role,
                   e.job_level, e.salary, e.hire_date, e.termination_date,
                   s.status_name AS status, e.attrition, e.education_level,
                   e.education_field, e.over_time
            FROM {self.oltp('Employees')} e
            JOIN {self.oltp('Departments')} d ON e.department_id = d.department_id
            JOIN {self.oltp('JobRoles')} r ON e.role_id = r.role_id
            JOIN {self.oltp('EmployeeStatus')} s ON e.status_id = s.status_id
            WHERE e.employee_id = %s
        """
        rows = self.db.execute_query(sql, (eid,))
        return rows[0] if rows else None

    def search_employees(
        self,
        search_term: str = "",
        department: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Paginated search & filter across OLTP Employees."""
        clauses = ["1=1"]
        params: List[Any] = []
        if search_term:
            clauses.append("(e.employee_id LIKE %s OR e.employee_name LIKE %s OR e.email LIKE %s)")
            like = f"%{search_term.strip()}%"
            params.extend([like, like, like])
        if department and department != "All":
            clauses.append("d.department_name = %s")
            params.append(department)
        if status and status != "All":
            clauses.append("s.status_name = %s")
            params.append(status)

        where_sql = " AND ".join(clauses)
        params.extend([int(limit), int(offset)])
        sql = f"""
            SELECT e.employee_id, e.employee_name, e.email, d.department_name AS department,
                   r.role_name AS job_role, e.job_level, e.salary, e.hire_date,
                   s.status_name AS status, e.attrition
            FROM {self.oltp('Employees')} e
            JOIN {self.oltp('Departments')} d ON e.department_id = d.department_id
            JOIN {self.oltp('JobRoles')} r ON e.role_id = r.role_id
            JOIN {self.oltp('EmployeeStatus')} s ON e.status_id = s.status_id
            WHERE {where_sql}
            ORDER BY e.employee_id ASC
            LIMIT %s OFFSET %s
        """
        return self.db.execute_query(sql, tuple(params))

    def count_employees(
        self,
        search_term: str = "",
        department: Optional[str] = None,
        status: Optional[str] = None,
    ) -> int:
        clauses = ["1=1"]
        params: List[Any] = []
        if search_term:
            clauses.append("(e.employee_id LIKE %s OR e.employee_name LIKE %s OR e.email LIKE %s)")
            like = f"%{search_term.strip()}%"
            params.extend([like, like, like])
        if department and department != "All":
            clauses.append("d.department_name = %s")
            params.append(department)
        if status and status != "All":
            clauses.append("s.status_name = %s")
            params.append(status)

        where_sql = " AND ".join(clauses)
        sql = f"""
            SELECT COUNT(*) AS cnt
            FROM {self.oltp('Employees')} e
            JOIN {self.oltp('Departments')} d ON e.department_id = d.department_id
            JOIN {self.oltp('EmployeeStatus')} s ON e.status_id = s.status_id
            WHERE {where_sql}
        """
        rows = self.db.execute_query(sql, tuple(params))
        return int(rows[0]["cnt"]) if rows else 0

    def update_employee_with_scd2(
        self,
        employee_id: str,
        department: Optional[str] = None,
        job_role: Optional[str] = None,
        job_level: Optional[int] = None,
        salary: Optional[float] = None,
        status: Optional[str] = None,
        effective_date: Optional[date] = None,
        change_reason: str = "HR Update",
    ) -> bool:
        """
        Update OLTP employee and create a new SCD Type 2 version in Dim_Employee
        if any tracked attribute (department, job_role, job_level, salary, status) changed.
        Returns True if a new SCD2 version was created, False if no tracked attributes changed.
        """
        eid = validate_employee_id(employee_id)
        eff_dt = effective_date or date.today()
        current = self.get_employee(eid)
        if not current:
            raise ValueError(f"Employee '{eid}' not found.")

        new_dept = department or current["department"]
        new_role = job_role or current["job_role"]
        new_level = int(job_level if job_level is not None else current["job_level"])
        new_salary = round(float(salary if salary is not None else current["salary"]), 2)
        new_status = status or current["status"]
        if new_status not in VALID_STATUSES:
            raise ValueError(f"Invalid employee status '{new_status}'. Must be one of {sorted(VALID_STATUSES)}.")
        new_attrition = "Yes" if new_status in ("Resigned", "Terminated") else "No"

        if new_salary <= 0:
            raise ValueError("Salary must be positive.")

        changed = (
            new_dept != current["department"]
            or new_role != current["job_role"]
            or new_level != int(current["job_level"])
            or abs(new_salary - float(current["salary"])) > 1e-6
            or new_status != current["status"]
        )
        if not changed:
            return False
        raw_hire_date = current.get("hire_date")
        hire_dt = (
        raw_hire_date
        if isinstance(raw_hire_date, date)
        else date.fromisoformat(str(raw_hire_date)[:10])
        if raw_hire_date
        else None
        )

        if hire_dt is not None and eff_dt <= hire_dt:
            raise ValueError(
                f"Effective date ({eff_dt}) must be later than hire date ({hire_dt})."
        )
        with self.tx.atomic() as (_, cursor):
            dept_id = self._resolve_department_id(cursor, new_dept)
            role_id = self._resolve_role_id(cursor, new_role, dept_id)
            status_id = self._resolve_status_id(cursor, new_status)

            # 1. Update OLTP operational snapshot
            upd_oltp = self.db._adapt_sql(
                f"""
                UPDATE {self.oltp('Employees')}
                   SET department_id = %s,
                       role_id = %s,
                       job_level = %s,
                       salary = %s,
                       status_id = %s,
                       attrition = %s,
                       termination_date = %s
                 WHERE employee_id = %s
                """
            )
            term_dt = eff_dt.isoformat() if new_attrition == "Yes" else None
            cursor.execute(
                upd_oltp,
                (dept_id, role_id, new_level, new_salary, status_id, new_attrition, term_dt, eid),
            )

            if new_status in ("Resigned", "Terminated"):
                deactivate_assignments_sql = self.db._adapt_sql(
                    f"""
                    UPDATE {self.oltp('EmployeeAssignments')}
                       SET is_active = 0,
                           end_date = CASE
                               WHEN start_date <= %s AND (end_date IS NULL OR end_date > %s) THEN %s
                               ELSE end_date
                           END
                     WHERE employee_id = %s AND is_active = 1
                    """
                )
                effective_status_date = eff_dt.isoformat()
                cursor.execute(
                    deactivate_assignments_sql,
                    (effective_status_date, effective_status_date, effective_status_date, eid),
                )

            # 2. Expire current SCD Type 2 version in Dim_Employee (non-overlapping)
            curr_dw_sql = self.db._adapt_sql(
                f"""
                SELECT employee_key, effective_start_date
                  FROM {self.dw('Dim_Employee')}
                 WHERE employee_id = %s AND is_current = 1
                 LIMIT 1
                """
            )
            cursor.execute(curr_dw_sql, (eid,))
            curr_dw = cursor.fetchone()

            if curr_dw:
                curr_key = curr_dw["employee_key"] if isinstance(curr_dw, dict) else curr_dw[0]
                raw_start = curr_dw["effective_start_date"] if isinstance(curr_dw, dict) else curr_dw[1]
                start_dt = raw_start if isinstance(raw_start, date) else date.fromisoformat(str(raw_start))
                if eff_dt <= start_dt:
                    eff_dt = start_dt + timedelta(days=1)
                expire_end = (eff_dt - timedelta(days=1)).isoformat()

                exp_sql = self.db._adapt_sql(
                    f"""
                    UPDATE {self.dw('Dim_Employee')}
                       SET effective_end_date = %s,
                           is_current = 0
                     WHERE employee_key = %s
                    """
                )
                cursor.execute(exp_sql, (expire_end, curr_key))

            # 3. Insert new current SCD Type 2 version
            hire_val = current["hire_date"]
            hire_str = hire_val.isoformat() if isinstance(hire_val, date) else str(hire_val)
            ins_dw = self.db._adapt_sql(
                f"""
                INSERT INTO {self.dw('Dim_Employee')} (
                    employee_id, employee_name, email, gender, age,
                    department, job_role, job_level, salary, hire_date,
                    status, attrition, effective_start_date, effective_end_date,
                    is_current, change_reason
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
            )
            cursor.execute(
                ins_dw,
                (
                    eid,
                    current["employee_name"],
                    current["email"],
                    current["gender"],
                    current["age"],
                    new_dept,
                    new_role,
                    new_level,
                    new_salary,
                    hire_str,
                    new_status,
                    new_attrition,
                    eff_dt.isoformat(),
                    OPEN_ENDED_DATE,
                    True,
                    change_reason,
                ),
            )

        self.logger.info("Created new SCD2 version for %s (%s)", eid, change_reason)
        return True

    def get_employee_history(self, employee_id: str) -> List[Dict[str, Any]]:
        """Retrieve complete SCD Type 2 version history for an employee."""
        eid = validate_employee_id(employee_id)
        sql = f"""
            SELECT employee_key, employee_id, employee_name, department, job_role,
                   job_level, salary, status, effective_start_date,
                   effective_end_date, is_current, change_reason
            FROM {self.dw('Dim_Employee')}
            WHERE employee_id = %s
            ORDER BY effective_start_date ASC
        """
        return self.db.execute_query(sql, (eid,))
