-- ============================================================================
-- 05_advanced_analytics.sql
-- Advanced MySQL 8+ Analytical Queries (CTEs, Recursive CTEs, Window Functions)
-- ============================================================================

USE enterprise_hr_dw;

-- ----------------------------------------------------------------------------
-- Query 1: Top-Performing Employees by Department (DENSE_RANK & ROW_NUMBER)
-- Business Purpose: Identify top 5 performers per department for recognition
-- and succession planning without skipping ties.
-- ----------------------------------------------------------------------------
WITH emp_avg_perf AS (
    SELECT
        e.employee_id,
        e.employee_name,
        d.department_name,
        e.job_role,
        ROUND(AVG(f.performance_score), 2) AS avg_score,
        ROUND(AVG(f.productivity_index), 2) AS avg_productivity,
        COUNT(f.review_fact_key) AS total_reviews
    FROM Fact_PerformanceReviews f
    JOIN Dim_Employee e ON f.employee_key = e.employee_key
    JOIN Dim_Department d ON f.department_key = d.department_key
    WHERE e.is_current = TRUE
      AND e.status IN ('Active', 'On Leave')
    GROUP BY e.employee_id, e.employee_name, d.department_name, e.job_role
),
ranked_employees AS (
    SELECT
        *,
        DENSE_RANK() OVER (
            PARTITION BY department_name
            ORDER BY avg_score DESC, avg_productivity DESC
        ) AS dept_dense_rank,
        ROW_NUMBER() OVER (
            PARTITION BY department_name
            ORDER BY avg_score DESC, avg_productivity DESC, employee_id ASC
        ) AS dept_row_num
    FROM emp_avg_perf
)
SELECT
    department_name,
    dept_dense_rank,
    employee_id,
    employee_name,
    job_role,
    avg_score,
    avg_productivity,
    total_reviews
FROM ranked_employees
WHERE dept_dense_rank <= 5
ORDER BY department_name, dept_dense_rank, dept_row_num;

-- ----------------------------------------------------------------------------
-- Query 2: Year-over-Year Performance Trends (LAG & Running SUM OVER)
-- Business Purpose: Track annual performance trajectory and cumulative reviews.
-- ----------------------------------------------------------------------------
WITH yearly_perf AS (
    SELECT
        dt.year,
        d.department_name,
        ROUND(AVG(f.performance_score), 3) AS avg_score,
        ROUND(AVG(f.productivity_index), 2) AS avg_productivity,
        SUM(f.review_count) AS reviews_completed
    FROM Fact_PerformanceReviews f
    JOIN Dim_Date dt ON f.review_date_key = dt.date_key
    JOIN Dim_Department d ON f.department_key = d.department_key
    GROUP BY dt.year, d.department_name
)
SELECT
    year,
    department_name,
    avg_score,
    LAG(avg_score) OVER (PARTITION BY department_name ORDER BY year) AS prev_year_score,
    ROUND(avg_score - LAG(avg_score) OVER (PARTITION BY department_name ORDER BY year), 3) AS yoy_delta,
    reviews_completed,
    SUM(reviews_completed) OVER (
        PARTITION BY department_name
        ORDER BY year
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_reviews
FROM yearly_perf
ORDER BY department_name, year;

-- ----------------------------------------------------------------------------
-- Query 3: Department Salary Comparisons & Percentile/Rank Analysis
-- Business Purpose: Benchmark compensation equity across departments and roles.
-- ----------------------------------------------------------------------------
WITH dept_salary_stats AS (
    SELECT
        department,
        job_role,
        COUNT(*) AS headcount,
        ROUND(AVG(salary), 2) AS avg_salary,
        ROUND(MIN(salary), 2) AS min_salary,
        ROUND(MAX(salary), 2) AS max_salary,
        ROUND(SUM(salary), 2) AS total_payroll
    FROM Dim_Employee
    WHERE is_current = TRUE
      AND status IN ('Active', 'On Leave')
    GROUP BY department, job_role
)
SELECT
    department,
    job_role,
    headcount,
    avg_salary,
    min_salary,
    max_salary,
    total_payroll,
    RANK() OVER (PARTITION BY department ORDER BY avg_salary DESC) AS role_salary_rank,
    ROUND(total_payroll * 100.0 / SUM(total_payroll) OVER (PARTITION BY department), 2) AS pct_of_dept_payroll
FROM dept_salary_stats
ORDER BY department, role_salary_rank;

-- ----------------------------------------------------------------------------
-- Query 4: Employee Attrition Analysis by Department & Job Level
-- Business Purpose: Identify high-attrition segments for retention programs.
-- ----------------------------------------------------------------------------
WITH attrition_summary AS (
    SELECT
        department,
        job_level,
        COUNT(*) AS total_employees,
        SUM(CASE WHEN attrition = 'Yes' THEN 1 ELSE 0 END) AS exited_employees,
        ROUND(AVG(salary), 2) AS avg_salary
    FROM Dim_Employee
    WHERE is_current = TRUE
    GROUP BY department, job_level
)
SELECT
    department,
    job_level,
    total_employees,
    exited_employees,
    ROUND(exited_employees * 100.0 / NULLIF(total_employees, 0), 2) AS attrition_rate_pct,
    avg_salary,
    DENSE_RANK() OVER (ORDER BY (exited_employees * 1.0 / NULLIF(total_employees, 0)) DESC) AS risk_rank
FROM attrition_summary
ORDER BY attrition_rate_pct DESC;

-- ----------------------------------------------------------------------------
-- Query 5: Project Allocation & Bottleneck Analysis (OLTP Bridge)
-- Business Purpose: Detect over-allocated employees (>100%) and under-staffed projects.
-- ----------------------------------------------------------------------------
WITH active_allocations AS (
    SELECT
        p.project_code,
        p.project_name,
        d.department_name,
        p.status AS project_status,
        COUNT(DISTINCT ea.employee_id) AS assigned_headcount,
        ROUND(COALESCE(SUM(ea.allocation_pct), 0) / 100.0, 2) AS total_fte
    FROM enterprise_hr_oltp.Projects p
    JOIN enterprise_hr_oltp.Departments d ON p.department_id = d.department_id
    LEFT JOIN enterprise_hr_oltp.EmployeeAssignments ea
        ON p.project_id = ea.project_id AND ea.is_active = TRUE
    GROUP BY p.project_code, p.project_name, d.department_name, p.status
)
SELECT
    project_code,
    project_name,
    department_name,
    project_status,
    assigned_headcount,
    total_fte,
    CASE
        WHEN project_status = 'Active' AND assigned_headcount < 5 THEN 'Under-staffed'
        WHEN total_fte > 100 THEN 'High Concentration'
        ELSE 'Balanced'
    END AS staffing_health
FROM active_allocations
ORDER BY assigned_headcount ASC, total_fte DESC;

-- ----------------------------------------------------------------------------
-- Query 6: Employee Promotion & Salary History (SCD Type 2 + LAG/LEAD)
-- Business Purpose: Reconstruct full career progression and salary raises.
-- ----------------------------------------------------------------------------
SELECT
    employee_id,
    employee_name,
    department,
    job_role,
    job_level,
    salary,
    LAG(salary) OVER (PARTITION BY employee_id ORDER BY effective_start_date) AS previous_salary,
    ROUND(
        salary - LAG(salary) OVER (PARTITION BY employee_id ORDER BY effective_start_date),
        2
    ) AS salary_change,
    LEAD(effective_start_date) OVER (PARTITION BY employee_id ORDER BY effective_start_date) AS next_version_start,
    effective_start_date,
    effective_end_date,
    is_current,
    change_reason
FROM Dim_Employee
WHERE employee_id IN (
    SELECT employee_id
    FROM Dim_Employee
    GROUP BY employee_id
    HAVING COUNT(*) > 1
)
ORDER BY employee_id, effective_start_date
LIMIT 100;

-- ----------------------------------------------------------------------------
-- Query 7: Employees with Declining Performance (LAG Comparison)
-- Business Purpose: Early-warning detection of consecutive performance drops.
-- ----------------------------------------------------------------------------
WITH ordered_reviews AS (
    SELECT
        e.employee_id,
        e.employee_name,
        e.department,
        f.review_period,
        dt.full_date AS review_date,
        f.performance_score,
        LAG(f.performance_score) OVER (
            PARTITION BY e.employee_id
            ORDER BY dt.full_date
        ) AS prior_score
    FROM Fact_PerformanceReviews f
    JOIN Dim_Employee e ON f.employee_key = e.employee_key
    JOIN Dim_Date dt ON f.review_date_key = dt.date_key
)
SELECT
    employee_id,
    employee_name,
    department,
    review_period,
    review_date,
    prior_score,
    performance_score AS current_score,
    ROUND(performance_score - prior_score, 2) AS score_drop
FROM ordered_reviews
WHERE prior_score IS NOT NULL
  AND (performance_score - prior_score) <= -0.75
ORDER BY score_drop ASC
LIMIT 100;

-- ----------------------------------------------------------------------------
-- Query 8: Department-Level Performance Rankings & Data Deduplication Example
-- Business Purpose: Executive scorecard ranking departments by composite KPIs.
-- ----------------------------------------------------------------------------
WITH dept_kpis AS (
    SELECT
        d.department_name,
        COUNT(DISTINCT e.employee_id) AS reviewed_employees,
        ROUND(AVG(f.performance_score), 2) AS avg_performance_score,
        ROUND(AVG(f.productivity_index), 2) AS avg_productivity_index,
        SUM(f.review_count) AS total_reviews
    FROM Fact_PerformanceReviews f
    JOIN Dim_Department d ON f.department_key = d.department_key
    JOIN Dim_Employee e ON f.employee_key = e.employee_key
    GROUP BY d.department_name
)
SELECT
    department_name,
    reviewed_employees,
    avg_performance_score,
    avg_productivity_index,
    total_reviews,
    RANK() OVER (ORDER BY avg_performance_score DESC) AS performance_rank,
    DENSE_RANK() OVER (ORDER BY avg_productivity_index DESC) AS productivity_rank
FROM dept_kpis
ORDER BY performance_rank;

-- ----------------------------------------------------------------------------
-- Bonus: Staging Data Deduplication Using ROW_NUMBER()
-- ----------------------------------------------------------------------------
WITH dedup_staging AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY employee_id
            ORDER BY loaded_at DESC
        ) AS rn
    FROM enterprise_hr_staging.stg_employees
)
SELECT COUNT(*) AS unique_clean_employees
FROM dedup_staging
WHERE rn = 1;
