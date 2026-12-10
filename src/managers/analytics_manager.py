"""AnalyticsManager: Optimized SQL aggregations directly against the Data Warehouse Star Schema."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.managers.base_manager import BaseManager


class AnalyticsManager(BaseManager):
    """Provides aggregated KPIs and chart datasets from the Star Schema without loading raw tables."""

    def _build_filters(
        self,
        department: Optional[str] = None,
        project_name: Optional[str] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
    ) -> tuple[str, List[Any]]:
        clauses = ["1=1"]
        params: List[Any] = []
        if department and department != "All":
            clauses.append("d.department_name = %s")
            params.append(department)
        if project_name and project_name != "All":
            clauses.append("p.project_name = %s")
            params.append(project_name)
        if start_year is not None:
            clauses.append("dt.year >= %s")
            params.append(int(start_year))
        if end_year is not None:
            clauses.append("dt.year <= %s")
            params.append(int(end_year))
        return " AND ".join(clauses), params

    def get_executive_kpis(self, department: Optional[str] = None) -> Dict[str, Any]:
        dept_clause = "AND department = %s" if (department and department != "All") else ""
        emp_params = (department,) if (department and department != "All") else ()

        emp_sql = f"""
            SELECT
                COUNT(*) AS total_employees,
                SUM(CASE WHEN status IN ('Active', 'On Leave') THEN 1 ELSE 0 END) AS active_employees,
                SUM(CASE WHEN attrition = 'Yes' THEN 1 ELSE 0 END) AS exited_employees,
                ROUND(AVG(salary), 2) AS avg_salary
            FROM {self.dw('Dim_Employee')}
            WHERE is_current = 1 {dept_clause}
        """
        emp_row = self.db.execute_query(emp_sql, emp_params)[0]

        perf_dept_clause = "WHERE d.department_name = %s" if (department and department != "All") else ""
        perf_sql = f"""
            SELECT ROUND(AVG(f.performance_score), 2) AS avg_performance_score,
                   COUNT(*) AS total_reviews
            FROM {self.dw('Fact_PerformanceReviews')} f
            JOIN {self.dw('Dim_Department')} d ON f.department_key = d.department_key
            {perf_dept_clause}
        """
        perf_row = self.db.execute_query(perf_sql, emp_params)[0]

        proj_sql = f"SELECT COUNT(*) AS num_projects FROM {self.dw('Dim_Project')}"
        proj_row = self.db.execute_query(proj_sql)[0]

        alloc_sql = f"""
            SELECT ROUND(AVG(emp_alloc), 1) AS avg_allocation_pct
            FROM (
                SELECT employee_id, SUM(allocation_pct) AS emp_alloc
                FROM {self.oltp('EmployeeAssignments')}
                WHERE is_active = 1
                GROUP BY employee_id
            ) t
        """
        alloc_row = self.db.execute_query(alloc_sql)[0]

        total_emp = int(emp_row["total_employees"] or 0)
        exited = int(emp_row["exited_employees"] or 0)
        attrition_rate = round((exited * 100.0 / total_emp), 2) if total_emp > 0 else 0.0

        return {
            "total_employees": total_emp,
            "active_employees": int(emp_row["active_employees"] or 0),
            "attrition_rate": attrition_rate,
            "avg_performance_score": float(perf_row["avg_performance_score"] or 0.0),
            "avg_salary": float(emp_row["avg_salary"] or 0.0),
            "num_projects": int(proj_row["num_projects"] or 0),
            "avg_allocation_pct": float(alloc_row["avg_allocation_pct"] or 0.0),
            "total_reviews": int(perf_row["total_reviews"] or 0),
        }

    def get_yoy_performance_trends(
        self,
        department: Optional[str] = None,
        project_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        where_sql, params = self._build_filters(department=department, project_name=project_name)
        sql = f"""
            SELECT dt.year, d.department_name AS department,
                   ROUND(AVG(f.performance_score), 3) AS avg_score,
                   ROUND(AVG(f.productivity_index), 2) AS avg_productivity,
                   SUM(f.review_count) AS review_count
            FROM {self.dw('Fact_PerformanceReviews')} f
            JOIN {self.dw('Dim_Date')} dt ON f.review_date_key = dt.date_key
            JOIN {self.dw('Dim_Department')} d ON f.department_key = d.department_key
            JOIN {self.dw('Dim_Project')} p ON f.project_key = p.project_key
            WHERE {where_sql}
            GROUP BY dt.year, d.department_name
            ORDER BY dt.year ASC, d.department_name ASC
        """
        return self.db.execute_query(sql, tuple(params))

    def get_department_performance_comparison(
        self,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        where_sql, params = self._build_filters(start_year=start_year, end_year=end_year)
        sql = f"""
            SELECT d.department_name AS department,
                   ROUND(AVG(f.performance_score), 2) AS avg_performance_score,
                   ROUND(AVG(f.productivity_index), 2) AS avg_productivity_index,
                   SUM(f.review_count) AS total_reviews
            FROM {self.dw('Fact_PerformanceReviews')} f
            JOIN {self.dw('Dim_Department')} d ON f.department_key = d.department_key
            JOIN {self.dw('Dim_Date')} dt ON f.review_date_key = dt.date_key
            JOIN {self.dw('Dim_Project')} p ON f.project_key = p.project_key
            WHERE {where_sql}
            GROUP BY d.department_name
            ORDER BY avg_performance_score DESC
        """
        return self.db.execute_query(sql, tuple(params))

    def get_top_performers_by_department(
        self,
        department: Optional[str] = None,
        top_n: int = 5,
    ) -> List[Dict[str, Any]]:
        dept_filter = "AND d.department_name = %s" if (department and department != "All") else ""
        params: List[Any] = [department] if (department and department != "All") else []
        params.append(int(top_n))
        sql = f"""
            WITH emp_perf AS (
                SELECT e.employee_id, e.employee_name, d.department_name AS department,
                       e.job_role,
                       ROUND(AVG(f.performance_score), 2) AS avg_score,
                       ROUND(AVG(f.productivity_index), 2) AS avg_productivity,
                       COUNT(*) AS review_count
                FROM {self.dw('Fact_PerformanceReviews')} f
                JOIN {self.dw('Dim_Employee')} e ON f.employee_key = e.employee_key
                JOIN {self.dw('Dim_Department')} d ON f.department_key = d.department_key
                WHERE e.is_current = 1 {dept_filter}
                GROUP BY e.employee_id, e.employee_name, d.department_name, e.job_role
            ),
            ranked AS (
                SELECT *,
                       DENSE_RANK() OVER (
                           PARTITION BY department
                           ORDER BY avg_score DESC, avg_productivity DESC
                       ) AS dept_rank
                FROM emp_perf
            )
            SELECT department, dept_rank, employee_id, employee_name, job_role,
                   avg_score, avg_productivity, review_count
            FROM ranked
            WHERE dept_rank <= %s
            ORDER BY department, dept_rank, employee_id
        """
        return self.db.execute_query(sql, tuple(params))

    def get_salary_distribution_buckets(self, department: Optional[str] = None) -> List[Dict[str, Any]]:
        dept_filter = "AND department = %s" if (department and department != "All") else ""
        params = (department,) if (department and department != "All") else ()
        sql = f"""
            SELECT
                department,
                CASE
                    WHEN salary < 50000 THEN '< $50k'
                    WHEN salary < 80000 THEN '$50k - $80k'
                    WHEN salary < 120000 THEN '$80k - $120k'
                    WHEN salary < 180000 THEN '$120k - $180k'
                    ELSE '$180k+'
                END AS salary_band,
                COUNT(*) AS employee_count
            FROM {self.dw('Dim_Employee')}
            WHERE is_current = 1 {dept_filter}
            GROUP BY department, salary_band
            ORDER BY department, MIN(salary)
        """
        return self.db.execute_query(sql, params)

    def get_attrition_trends(self, department: Optional[str] = None) -> List[Dict[str, Any]]:
        dept_filter = "AND department = %s" if (department and department != "All") else ""
        params = (department,) if (department and department != "All") else ()
        sql = f"""
            SELECT department, job_level,
                   COUNT(*) AS total_employees,
                   SUM(CASE WHEN attrition = 'Yes' THEN 1 ELSE 0 END) AS exited_employees,
                   ROUND(SUM(CASE WHEN attrition = 'Yes' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS attrition_rate_pct
            FROM {self.dw('Dim_Employee')}
            WHERE is_current = 1 {dept_filter}
            GROUP BY department, job_level
            ORDER BY department, job_level
        """
        return self.db.execute_query(sql, params)

    def get_project_allocation_bottlenecks(self, limit: int = 20) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT p.project_code, p.project_name, d.department_name AS department,
                   p.status,
                   COUNT(DISTINCT ea.employee_id) AS assigned_employees,
                   ROUND(COALESCE(SUM(ea.allocation_pct), 0) / 100.0, 2) AS total_fte
            FROM {self.oltp('Projects')} p
            JOIN {self.oltp('Departments')} d ON p.department_id = d.department_id
            LEFT JOIN {self.oltp('EmployeeAssignments')} ea
                ON p.project_id = ea.project_id AND ea.is_active = 1
            GROUP BY p.project_code, p.project_name, d.department_name, p.status
            ORDER BY total_fte DESC, assigned_employees DESC
            LIMIT %s
        """
        return self.db.execute_query(sql, (limit,))

    def get_department_headcount(self) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT department,
                   SUM(CASE WHEN status IN ('Active', 'On Leave') THEN 1 ELSE 0 END) AS active_count,
                   SUM(CASE WHEN attrition = 'Yes' THEN 1 ELSE 0 END) AS exited_count,
                   COUNT(*) AS total_count,
                   ROUND(AVG(salary), 2) AS avg_salary
            FROM {self.dw('Dim_Employee')}
            WHERE is_current = 1
            GROUP BY department
            ORDER BY total_count DESC
        """
        return self.db.execute_query(sql)

    def get_employee_performance_history(self, employee_id: str) -> List[Dict[str, Any]]:
        sql = f"""
            SELECT dt.full_date AS review_date, f.review_period, p.project_name,
                   f.performance_score, f.rating, f.productivity_index,
                   e.department, e.job_role, e.salary
            FROM {self.dw('Fact_PerformanceReviews')} f
            JOIN {self.dw('Dim_Employee')} e ON f.employee_key = e.employee_key
            JOIN {self.dw('Dim_Project')} p ON f.project_key = p.project_key
            JOIN {self.dw('Dim_Date')} dt ON f.review_date_key = dt.date_key
            WHERE e.employee_id = %s
            ORDER BY dt.full_date ASC
        """
        return self.db.execute_query(sql, (employee_id,))
