"""ProjectManager: Project CRUD, many-to-many assignments, and staffing bottleneck detection."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from src.entities.project import Project, ProjectAssignment
from src.managers.base_manager import BaseManager
from src.utils.validators import (
    validate_employee_id,
    validate_project_dates,
    validate_project_status_for_start_date,
)

CLOSED_PROJECT_STATUSES = {"Completed", "Cancelled"}


class ProjectManager(BaseManager):
    """Manages Projects and EmployeeAssignments in OLTP and Dim_Project in DW."""

    @staticmethod
    def _parse_optional_date(val: Any) -> Optional[date]:
        if val is None or val == "":
            return None
        if isinstance(val, date):
            return val
        try:
            return date.fromisoformat(str(val)[:10])
        except ValueError:
            return None

    @staticmethod
    def _compute_peak_overlap(
        assignments: List[Dict[str, Any]],
        window_start: date,
        window_end: Optional[date],
    ) -> Dict[str, Any]:
        """
        Compute peak concurrent allocation across overlapping date windows using boundary sweep-line.
        Avoids double-counting sequential non-overlapping projects while catching true concurrent spikes.
        """
        eff_end = window_end if window_end is not None else date(9999, 12, 31)
        if eff_end < window_start:
            raise ValueError(
                f"Target end date ({eff_end}) cannot be earlier than start date ({window_start})."
            )

        overlapping: List[Dict[str, Any]] = []
        for row in assignments:
            proj_status = str(row.get("project_status") or "")
            if proj_status in CLOSED_PROJECT_STATUSES:
                continue

            a_start = ProjectManager._parse_optional_date(row.get("start_date"))
            if a_start is None:
                a_start = ProjectManager._parse_optional_date(row.get("project_start_date"))
            if a_start is None:
                continue
            if not bool(row.get("is_active", True)) and (
                window_start >= date.today() or a_start > date.today()
            ):
                continue

            a_end = ProjectManager._parse_optional_date(row.get("end_date"))
            if a_end is None:
                a_end = ProjectManager._parse_optional_date(row.get("project_end_date"))
            eff_a_end = a_end if a_end is not None else date(9999, 12, 31)

            if a_start <= eff_end and eff_a_end >= window_start:
                clamped_start = max(a_start, window_start)
                clamped_end = min(eff_a_end, eff_end)
                if clamped_start <= clamped_end:
                    overlapping.append(
                        {
                            "project_id": int(row["project_id"]),
                            "project_code": str(row["project_code"]),
                            "project_name": str(row["project_name"]),
                            "role_on_project": str(row.get("role_on_project") or "Contributor"),
                            "allocation_pct": round(float(row["allocation_pct"]), 2),
                            "start_date": a_start.isoformat(),
                            "end_date": a_end.isoformat() if a_end is not None else None,
                            "overlap_start": clamped_start.isoformat(),
                            "overlap_end": clamped_end.isoformat(),
                            "_start_dt": clamped_start,
                            "_end_dt": clamped_end,
                        }
                    )

        if not overlapping:
            return {
                "peak_allocated_pct": 0.0,
                "available_pct": 100.0,
                "peak_date": None,
                "peak_clashing_projects": [],
                "clashing_projects": [],
            }

        candidate_dates = set()
        for item in overlapping:
            candidate_dates.add(item["_start_dt"])
            if item["_end_dt"].year < 9999:
                next_day = item["_end_dt"] + timedelta(days=1)
                if next_day <= eff_end:
                    candidate_dates.add(next_day)

        peak_pct = 0.0
        peak_dt: Optional[date] = None
        peak_items: List[Dict[str, Any]] = []

        for dt in sorted(candidate_dates):
            active_on_dt = [
                it for it in overlapping if it["_start_dt"] <= dt <= it["_end_dt"]
            ]
            total_on_dt = round(sum(it["allocation_pct"] for it in active_on_dt), 2)
            if total_on_dt > peak_pct:
                peak_pct = total_on_dt
                peak_dt = dt
                peak_items = active_on_dt

        clean_clash_list = [
            {k: v for k, v in item.items() if not k.startswith("_")}
            for item in overlapping
        ]
        clean_peak_list = [
            {k: v for k, v in item.items() if not k.startswith("_")}
            for item in peak_items
        ]

        return {
            "peak_allocated_pct": peak_pct,
            "available_pct": round(max(0.0, 100.0 - peak_pct), 2),
            "peak_date": peak_dt.isoformat() if peak_dt is not None else None,
            "peak_clashing_projects": clean_peak_list,
            "clashing_projects": clean_clash_list,
        }

    def _fetch_scheduled_assignments(self, cursor: Any, employee_id: str) -> List[Dict[str, Any]]:
        """Fetch scheduled assignments on open projects for date-window overlap checks."""
        sql = self.db._adapt_sql(
            f"""
            SELECT ea.assignment_id,
                   ea.project_id,
                   p.project_code,
                   p.project_name,
                   p.status AS project_status,
                   p.start_date AS project_start_date,
                   p.end_date AS project_end_date,
                   ea.role_on_project,
                   ea.allocation_pct,
                   ea.start_date,
                   ea.end_date,
                   ea.is_active
            FROM {self.oltp('EmployeeAssignments')} ea
            JOIN {self.oltp('Projects')} p ON ea.project_id = p.project_id
            WHERE ea.employee_id = %s
              AND p.status NOT IN ('Completed', 'Cancelled')
            ORDER BY ea.start_date ASC, ea.allocation_pct DESC
            """
        )
        cursor.execute(sql, (employee_id,))
        raw_rows = cursor.fetchall()
        cols = [
            "assignment_id",
            "project_id",
            "project_code",
            "project_name",
            "project_status",
            "project_start_date",
            "project_end_date",
            "role_on_project",
            "allocation_pct",
            "start_date",
            "end_date",
            "is_active",
        ]
        normalized: List[Dict[str, Any]] = []
        for r in raw_rows:
            if isinstance(r, dict):
                normalized.append(r)
            else:
                normalized.append(dict(zip(cols, r)))
        return normalized

    def _sync_completed_projects_and_trigger_headroom(
        self,
        cursor: Any,
        employee_id: str,
        new_start: date,
        incoming_alloc_pct: float,
    ) -> None:
        """
        1) Deactivate assignments on projects marked Completed/Cancelled.
        2) If an existing DB trigger checks SUM(allocation_pct) WHERE is_active = 1 across all rows,
           retire active rows whose window ended strictly before new_start so non-overlapping
           subsequent project bookings (e.g., Jan 15-Feb 15 -> Feb 16-Mar 15) succeed cleanly.
        """
        close_proj_sql = self.db._adapt_sql(
            f"""
            UPDATE {self.oltp('EmployeeAssignments')}
               SET is_active = 0
             WHERE employee_id = %s
               AND is_active = 1
               AND project_id IN (
                   SELECT project_id FROM {self.oltp('Projects')}
                   WHERE status IN ('Completed', 'Cancelled')
               )
            """
        )
        cursor.execute(close_proj_sql, (employee_id,))

        active_sum_sql = self.db._adapt_sql(
            f"""
            SELECT COALESCE(SUM(allocation_pct), 0) AS total_active
              FROM {self.oltp('EmployeeAssignments')}
             WHERE employee_id = %s AND is_active = 1
            """
        )
        cursor.execute(active_sum_sql, (employee_id,))
        sum_row = cursor.fetchone()
        curr_active_sum = float(sum_row["total_active"] if isinstance(sum_row, dict) else sum_row[0])

        if curr_active_sum + incoming_alloc_pct > 100.0:
            list_sql = self.db._adapt_sql(
                f"""
                SELECT ea.assignment_id, ea.allocation_pct, ea.start_date, ea.end_date, p.end_date AS p_end
                  FROM {self.oltp('EmployeeAssignments')} ea
                  JOIN {self.oltp('Projects')} p ON ea.project_id = p.project_id
                 WHERE ea.employee_id = %s AND ea.is_active = 1
                 ORDER BY ea.start_date ASC, ea.assignment_id ASC
                """
            )
            cursor.execute(list_sql, (employee_id,))
            rows = cursor.fetchall()
            for r in rows:
                if curr_active_sum + incoming_alloc_pct <= 100.0:
                    break
                aid = r["assignment_id"] if isinstance(r, dict) else r[0]
                apct = float(r["allocation_pct"] if isinstance(r, dict) else r[1])
                raw_a_end = r["end_date"] if isinstance(r, dict) else r[3]
                raw_p_end = r["p_end"] if isinstance(r, dict) else r[4]
                eff_end = self._parse_optional_date(raw_a_end) or self._parse_optional_date(raw_p_end)
                if eff_end is not None and eff_end < new_start:
                    upd_sql = self.db._adapt_sql(
                        f"UPDATE {self.oltp('EmployeeAssignments')} SET is_active = 0 WHERE assignment_id = %s"
                    )
                    cursor.execute(upd_sql, (aid,))
                    curr_active_sum = round(curr_active_sum - apct, 2)

    def create_project(self, project: Project) -> int:
        validate_project_dates(project.start_date, project.end_date)
        validate_project_status_for_start_date(project.start_date, project.status)
        with self.tx.atomic() as (_, cursor):
            dept_sql = self.db._adapt_sql(
                f"SELECT department_id FROM {self.oltp('Departments')} WHERE department_name = %s"
            )
            cursor.execute(dept_sql, (project.department,))
            dept_row = cursor.fetchone()
            if not dept_row:
                raise ValueError(f"Department '{project.department}' not found.")
            dept_id = int(dept_row["department_id"] if isinstance(dept_row, dict) else dept_row[0])

            ins_sql = self.db._adapt_sql(
                f"""
                INSERT INTO {self.oltp('Projects')} (
                    project_code, project_name, department_id, project_category,
                    status, start_date, end_date, budget
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """
            )
            cursor.execute(
                ins_sql,
                (
                    project.project_code,
                    project.project_name,
                    dept_id,
                    project.project_category,
                    project.status,
                    project.start_date.isoformat(),
                    project.end_date.isoformat() if project.end_date else None,
                    project.budget,
                ),
            )
            proj_id = int(cursor.lastrowid)

            dw_sql = self.db._adapt_sql(
                f"""
                INSERT INTO {self.dw('Dim_Project')} (
                    project_id, project_code, project_name, department_name,
                    project_category, status, start_date, end_date, budget
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
            )
            cursor.execute(
                dw_sql,
                (
                    proj_id,
                    project.project_code,
                    project.project_name,
                    project.department,
                    project.project_category,
                    project.status,
                    project.start_date.isoformat(),
                    project.end_date.isoformat() if project.end_date else None,
                    project.budget,
                ),
            )
            return proj_id

    def list_projects(self) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT p.project_id, p.project_code, p.project_name,
                   d.department_name AS department, p.project_category,
                   p.status, p.start_date, p.end_date, p.budget,
                   COUNT(CASE WHEN ea.is_active = 1 THEN 1 END) AS active_members,
                   COALESCE(SUM(CASE WHEN ea.is_active = 1 THEN ea.allocation_pct ELSE 0 END), 0) AS total_allocation_pct
            FROM {self.oltp('Projects')} p
            JOIN {self.oltp('Departments')} d ON p.department_id = d.department_id
            LEFT JOIN {self.oltp('EmployeeAssignments')} ea ON p.project_id = ea.project_id
            GROUP BY p.project_id, p.project_code, p.project_name, d.department_name,
                     p.project_category, p.status, p.start_date, p.end_date, p.budget
            ORDER BY p.project_id ASC
        """
        return self.db.execute_query(sql)

    def update_project(self, project: Project) -> None:
        """Update an existing project in OLTP and Dim_Project with strict date validation."""
        if project.project_id is None or int(project.project_id) <= 0:
            raise ValueError("A valid project_id is required to update a project.")
        validate_project_dates(project.start_date, project.end_date)
        validate_project_status_for_start_date(project.start_date, project.status)

        with self.tx.atomic() as (_, cursor):
            dept_sql = self.db._adapt_sql(
                f"SELECT department_id FROM {self.oltp('Departments')} WHERE department_name = %s"
            )
            cursor.execute(dept_sql, (project.department,))
            dept_row = cursor.fetchone()
            if not dept_row:
                raise ValueError(f"Department '{project.department}' not found.")
            dept_id = int(dept_row["department_id"] if isinstance(dept_row, dict) else dept_row[0])

            upd_oltp = self.db._adapt_sql(
                f"""
                UPDATE {self.oltp('Projects')}
                   SET project_name = %s,
                       department_id = %s,
                       project_category = %s,
                       status = %s,
                       start_date = %s,
                       end_date = %s,
                       budget = %s
                 WHERE project_id = %s
                """
            )
            cursor.execute(
                upd_oltp,
                (
                    project.project_name,
                    dept_id,
                    project.project_category,
                    project.status,
                    project.start_date.isoformat(),
                    project.end_date.isoformat() if project.end_date else None,
                    project.budget,
                    project.project_id,
                ),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Project #{project.project_id} was not found.")

            if project.status in CLOSED_PROJECT_STATUSES:
                deact_sql = self.db._adapt_sql(
                    f"UPDATE {self.oltp('EmployeeAssignments')} SET is_active = 0 WHERE project_id = %s"
                )
                cursor.execute(deact_sql, (project.project_id,))

            upd_dw = self.db._adapt_sql(
                f"""
                UPDATE {self.dw('Dim_Project')}
                   SET project_name = %s,
                       department_name = %s,
                       project_category = %s,
                       status = %s,
                       start_date = %s,
                       end_date = %s,
                       budget = %s
                 WHERE project_id = %s
                """
            )
            cursor.execute(
                upd_dw,
                (
                    project.project_name,
                    project.department,
                    project.project_category,
                    project.status,
                    project.start_date.isoformat(),
                    project.end_date.isoformat() if project.end_date else None,
                    project.budget,
                    project.project_id,
                ),
            )

    def get_employee_bandwidth(
        self,
        employee_id: str,
        window_start: Optional[date] = None,
        window_end: Optional[date] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Fetch employee profile, peak concurrent allocation %, available bandwidth %,
        and clashing projects for a given date window [window_start, window_end].
        """
        eid = validate_employee_id(employee_id)
        emp_sql = f"""
            SELECT e.employee_id,
                   e.employee_name,
                   e.hire_date,
                   d.department_name AS department,
                   jr.role_name AS job_role,
                   es.status_name AS status
            FROM {self.oltp('Employees')} e
            JOIN {self.oltp('Departments')} d ON e.department_id = d.department_id
            JOIN {self.oltp('JobRoles')} jr ON e.role_id = jr.role_id
            JOIN {self.oltp('EmployeeStatus')} es ON e.status_id = es.status_id
            WHERE e.employee_id = %s
        """
        emp_rows = self.db.execute_query(emp_sql, (eid,))
        if not emp_rows:
            return None

        emp = emp_rows[0]
        eff_start = window_start or date.today()
        eff_end = window_end

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            try:
                scheduled = self._fetch_scheduled_assignments(cursor, eid)
            finally:
                cursor.close()

        overlap = self._compute_peak_overlap(scheduled, eff_start, eff_end)
        clashing = overlap["clashing_projects"]

        return {
            "employee_id": emp["employee_id"],
            "employee_name": emp["employee_name"],
            "hire_date": emp["hire_date"],
            "department": emp["department"],
            "job_role": emp["job_role"],
            "status": emp["status"],
            "window_start": eff_start.isoformat(),
            "window_end": eff_end.isoformat() if eff_end is not None else None,
            "allocated_pct": overlap["peak_allocated_pct"],
            "available_pct": overlap["available_pct"],
            "peak_date": overlap["peak_date"],
            "peak_clashing_projects": overlap["peak_clashing_projects"],
            "active_projects_count": len(clashing),
            "clashing_projects": clashing,
            "active_assignments": clashing,
        }

    def get_employee_assigned_projects(self, employee_id: str) -> List[Dict[str, Any]]:
        """Fetch only the projects assigned to the given employee via parameterized SQL."""
        eid = validate_employee_id(employee_id)
        sql = f"""
            SELECT p.project_id,
                   p.project_code,
                   p.project_name,
                   p.status,
                   p.start_date,
                   p.end_date,
                   MAX(ea.allocation_pct) AS allocation_pct,
                   MAX(ea.is_active) AS is_active
            FROM {self.oltp('EmployeeAssignments')} ea
            JOIN {self.oltp('Projects')} p ON ea.project_id = p.project_id
            WHERE ea.employee_id = %s
            GROUP BY p.project_id, p.project_code, p.project_name, p.status, p.start_date, p.end_date
            ORDER BY is_active DESC, p.project_code ASC
        """
        return self.db.execute_query(sql, (eid,))

    def update_project_status(self, project_id: int, status: str) -> None:
        with self.tx.atomic() as (_, cursor):
            cursor.execute(
                self.db._adapt_sql(
                    f"SELECT start_date FROM {self.oltp('Projects')} WHERE project_id = %s"
                ),
                (project_id,),
            )
            project_row = cursor.fetchone()
            if project_row:
                raw_start = project_row["start_date"] if isinstance(project_row, dict) else project_row[0]
                project_start = (
                    raw_start if isinstance(raw_start, date) else date.fromisoformat(str(raw_start)[:10])
                )
                validate_project_status_for_start_date(project_start, status)

            cursor.execute(
                self.db._adapt_sql(f"UPDATE {self.oltp('Projects')} SET status = %s WHERE project_id = %s"),
                (status, project_id),
            )
            if status in CLOSED_PROJECT_STATUSES:
                cursor.execute(
                    self.db._adapt_sql(
                        f"UPDATE {self.oltp('EmployeeAssignments')} SET is_active = 0 WHERE project_id = %s"
                    ),
                    (project_id,),
                )
            cursor.execute(
                self.db._adapt_sql(f"UPDATE {self.dw('Dim_Project')} SET status = %s WHERE project_id = %s"),
                (status, project_id),
            )

    def assign_employee(self, assignment: ProjectAssignment) -> int:
        """Assign an employee to a project while enforcing project date bounds and date-window peak <= 100%."""
        with self.tx.atomic() as (_, cursor):
            employee_hire_date = self._require_active_employee(cursor, assignment.employee_id)

            proj_sql = self.db._adapt_sql(
                f"SELECT start_date, end_date, status FROM {self.oltp('Projects')} WHERE project_id = %s"
            )
            cursor.execute(proj_sql, (assignment.project_id,))
            proj_row = cursor.fetchone()
            if not proj_row:
                raise ValueError(f"Project #{assignment.project_id} does not exist.")

            raw_start = proj_row["start_date"] if isinstance(proj_row, dict) else proj_row[0]
            raw_end = proj_row["end_date"] if isinstance(proj_row, dict) else proj_row[1]
            proj_status = str(proj_row["status"] if isinstance(proj_row, dict) else proj_row[2])
            if not raw_start:
                raise ValueError(f"Project #{assignment.project_id} has no valid start date.")

            if proj_status in CLOSED_PROJECT_STATUSES:
                raise ValueError(
                    f"Cannot assign employee to Project #{assignment.project_id} because its status is '{proj_status}'."
                )

            proj_start = raw_start if isinstance(raw_start, date) else date.fromisoformat(str(raw_start)[:10])
            proj_end = (
                (raw_end if isinstance(raw_end, date) else date.fromisoformat(str(raw_end)[:10]))
                if raw_end
                else None
            )

            if assignment.start_date < proj_start:
                raise ValueError(
                    f"Assignment date ({assignment.start_date}) cannot be earlier than "
                    f"Project Start Date ({proj_start})."
                )
            if assignment.start_date <= employee_hire_date:
                raise ValueError(
                    f"Assignment Start Date ({assignment.start_date}) must be after "
                    f"Employee Hire Date ({employee_hire_date})."
                )
            if proj_end is not None and assignment.start_date > proj_end:
                raise ValueError(
                    f"Assignment date ({assignment.start_date}) cannot be later than "
                    f"Project End Date ({proj_end})."
                )
            if assignment.end_date is not None:
                if assignment.end_date < proj_start:
                    raise ValueError(
                        f"Assignment end date ({assignment.end_date}) cannot be earlier than "
                        f"Project Start Date ({proj_start})."
                    )
                if proj_end is not None and assignment.end_date > proj_end:
                    raise ValueError(
                        f"Assignment end date ({assignment.end_date}) cannot be later than "
                        f"Project End Date ({proj_end})."
                    )

            eff_assign_end = assignment.end_date if assignment.end_date is not None else proj_end

            if assignment.is_active:
                scheduled = self._fetch_scheduled_assignments(cursor, assignment.employee_id)
                overlap = self._compute_peak_overlap(
                    scheduled, assignment.start_date, eff_assign_end
                )
                peak_total = float(overlap["peak_allocated_pct"])
                if round(peak_total + assignment.allocation_pct, 2) > 100.0:
                    clash_desc = ", ".join(
                        f"{c['project_code']} ({c['allocation_pct']:.1f}%, {c['start_date']} to {c['end_date'] or 'Ongoing'})"
                        for c in overlap["peak_clashing_projects"]
                    )
                    raise ValueError(
                        f"Over-allocation prevented: {assignment.employee_id} reaches {peak_total:.1f}% "
                        f"concurrent allocation on {overlap['peak_date']} across [{clash_desc}]; "
                        f"adding {assignment.allocation_pct:.1f}% would exceed 100%."
                    )

                self._sync_completed_projects_and_trigger_headroom(
                    cursor=cursor,
                    employee_id=assignment.employee_id,
                    new_start=assignment.start_date,
                    incoming_alloc_pct=assignment.allocation_pct,
                )

            ins_sql = self.db._adapt_sql(
                f"""
                INSERT INTO {self.oltp('EmployeeAssignments')} (
                    employee_id, project_id, allocation_pct, start_date,
                    end_date, role_on_project, is_active
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
            )
            cursor.execute(
                ins_sql,
                (
                    assignment.employee_id,
                    assignment.project_id,
                    assignment.allocation_pct,
                    assignment.start_date.isoformat(),
                    eff_assign_end.isoformat() if eff_assign_end is not None else None,
                    assignment.role_on_project,
                    1 if assignment.is_active else 0,
                ),
            )
            return int(cursor.lastrowid)

    def get_project_team(self, project_id: int, limit: int = 100) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT ea.assignment_id, ea.employee_id, e.employee_name,
                   d.department_name AS department, ea.role_on_project,
                   ea.allocation_pct, ea.start_date, ea.end_date, ea.is_active
            FROM {self.oltp('EmployeeAssignments')} ea
            JOIN {self.oltp('Employees')} e ON ea.employee_id = e.employee_id
            JOIN {self.oltp('Departments')} d ON e.department_id = d.department_id
            WHERE ea.project_id = %s
            ORDER BY ea.is_active DESC, ea.allocation_pct DESC
            LIMIT %s
        """
        return self.db.execute_query(sql, (project_id, limit))

    def deactivate_assignment(self, assignment_id: int) -> None:
        """Deactivate one assignment while preserving its historical record."""
        aid = int(assignment_id)
        if aid <= 0:
            raise ValueError("A valid assignment_id is required.")

        with self.tx.atomic() as (_, cursor):
            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    SELECT start_date, end_date, is_active
                    FROM {self.oltp('EmployeeAssignments')}
                    WHERE assignment_id = %s
                    """
                ),
                (aid,),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Assignment #{aid} was not found.")

            raw_start = row["start_date"] if isinstance(row, dict) else row[0]
            raw_end = row["end_date"] if isinstance(row, dict) else row[1]
            is_active = row["is_active"] if isinstance(row, dict) else row[2]
            if not bool(is_active):
                raise ValueError(f"Assignment #{aid} is already inactive.")

            start_date = self._parse_optional_date(raw_start)
            if start_date is None:
                raise ValueError(f"Assignment #{aid} has no valid start date.")
            end_date = self._parse_optional_date(raw_end)
            if start_date <= date.today() and (end_date is None or end_date > date.today()):
                end_date = date.today()

            cursor.execute(
                self.db._adapt_sql(
                    f"""
                    UPDATE {self.oltp('EmployeeAssignments')}
                    SET is_active = 0, end_date = %s
                    WHERE assignment_id = %s AND is_active = 1
                    """
                ),
                (end_date.isoformat() if end_date else None, aid),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Assignment #{aid} is no longer active.")

    def detect_over_allocated_employees(self) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT ea.employee_id, e.employee_name,
                   COUNT(ea.project_id) AS active_projects,
                   SUM(ea.allocation_pct) AS total_allocation_pct
            FROM {self.oltp('EmployeeAssignments')} ea
            JOIN {self.oltp('Employees')} e ON ea.employee_id = e.employee_id
            WHERE ea.is_active = 1
            GROUP BY ea.employee_id, e.employee_name
            HAVING SUM(ea.allocation_pct) > 100.0
            ORDER BY total_allocation_pct DESC
        """
        return self.db.execute_query(sql)

    def detect_understaffed_projects(self, min_members: int = 5) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT p.project_id, p.project_code, p.project_name,
                   d.department_name AS department, p.status,
                   COUNT(CASE WHEN ea.is_active = 1 THEN 1 END) AS active_members
            FROM {self.oltp('Projects')} p
            JOIN {self.oltp('Departments')} d ON p.department_id = d.department_id
            LEFT JOIN {self.oltp('EmployeeAssignments')} ea ON p.project_id = ea.project_id
            WHERE p.status = 'Active'
            GROUP BY p.project_id, p.project_code, p.project_name, d.department_name, p.status
            HAVING COUNT(CASE WHEN ea.is_active = 1 THEN 1 END) < %s
            ORDER BY active_members ASC
        """
        return self.db.execute_query(sql, (min_members,))