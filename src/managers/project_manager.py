"""ProjectManager: Project CRUD, many-to-many assignments, and staffing bottleneck detection."""

from __future__ import annotations

from typing import Any, Dict, List

from src.entities.project import Project, ProjectAssignment
from src.managers.base_manager import BaseManager
from src.utils.validators import validate_employee_id, validate_project_dates


class ProjectManager(BaseManager):
    """Manages Projects and EmployeeAssignments in OLTP and Dim_Project in DW."""

    def create_project(self, project: Project) -> int:
        validate_project_dates(project.start_date, project.end_date)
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

    def get_employee_assigned_projects(self, employee_id: str) -> List[Dict[str, Any]]:
        """Fetch only the projects assigned to the given employee via parameterized SQL."""
        eid = validate_employee_id(employee_id)
        sql = f"""
            SELECT p.project_id,
                   p.project_code,
                   p.project_name,
                   p.status,
                   MAX(ea.allocation_pct) AS allocation_pct,
                   MAX(ea.is_active) AS is_active
            FROM {self.oltp('EmployeeAssignments')} ea
            JOIN {self.oltp('Projects')} p ON ea.project_id = p.project_id
            WHERE ea.employee_id = %s
            GROUP BY p.project_id, p.project_code, p.project_name, p.status
            ORDER BY is_active DESC, p.project_code ASC
        """
        return self.db.execute_query(sql, (eid,))

    def update_project_status(self, project_id: int, status: str) -> None:
        with self.tx.atomic() as (_, cursor):
            cursor.execute(
                self.db._adapt_sql(f"UPDATE {self.oltp('Projects')} SET status = %s WHERE project_id = %s"),
                (status, project_id),
            )
            cursor.execute(
                self.db._adapt_sql(f"UPDATE {self.dw('Dim_Project')} SET status = %s WHERE project_id = %s"),
                (status, project_id),
            )

    def assign_employee(self, assignment: ProjectAssignment) -> int:
        """Assign an employee to a project while enforcing <= 100% active total allocation."""
        with self.tx.atomic() as (_, cursor):
            if assignment.is_active:
                check_sql = self.db._adapt_sql(
                    f"""
                    SELECT COALESCE(SUM(allocation_pct), 0) AS total_alloc
                    FROM {self.oltp('EmployeeAssignments')}
                    WHERE employee_id = %s AND is_active = 1
                    """
                )
                cursor.execute(check_sql, (assignment.employee_id,))
                row = cursor.fetchone()
                curr_total = float(row["total_alloc"] if isinstance(row, dict) else row[0])
                if curr_total + assignment.allocation_pct > 100.0:
                    raise ValueError(
                        f"Over-allocation prevented: {assignment.employee_id} currently has "
                        f"{curr_total:.1f}% active allocation; adding {assignment.allocation_pct:.1f}% exceeds 100%."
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
                    assignment.end_date.isoformat() if assignment.end_date else None,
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