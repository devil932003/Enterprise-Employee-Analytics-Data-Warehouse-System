-- ============================================================================
-- 04_seed_reference_data.sql
-- Reference seed data for OLTP lookups and Dim_Date (MySQL 8+ Recursive CTE)
-- ============================================================================

USE enterprise_hr_oltp;

INSERT INTO Departments (department_id, department_code, department_name, cost_center, location)
VALUES
    (1, 'RND', 'Research & Development', 'CC-100', 'Bengaluru'),
    (2, 'SLS', 'Sales', 'CC-200', 'Mumbai'),
    (3, 'HRS', 'Human Resources', 'CC-300', 'Delhi NCR')
ON DUPLICATE KEY UPDATE
    department_name = VALUES(department_name),
    cost_center = VALUES(cost_center),
    location = VALUES(location);

INSERT INTO EmployeeStatus (status_id, status_name, is_active_flag)
VALUES
    (1, 'Active', TRUE),
    (2, 'On Leave', TRUE),
    (3, 'Resigned', FALSE),
    (4, 'Terminated', FALSE)
ON DUPLICATE KEY UPDATE
    is_active_flag = VALUES(is_active_flag);

INSERT INTO JobRoles (role_name, department_id, min_salary, max_salary)
VALUES
    ('Research Scientist', 1, 30000.00, 240000.00),
    ('Laboratory Technician', 1, 24000.00, 150000.00),
    ('Manufacturing Director', 1, 80000.00, 280000.00),
    ('Healthcare Representative', 1, 35000.00, 180000.00),
    ('Research Director', 1, 100000.00, 350000.00),
    ('Sales Executive', 2, 40000.00, 220000.00),
    ('Sales Representative', 2, 24000.00, 120000.00),
    ('Manager', 2, 90000.00, 320000.00),
    ('Human Resources', 3, 28000.00, 180000.00)
ON DUPLICATE KEY UPDATE
    department_id = VALUES(department_id);

-- Populate Dim_Date from 2015-01-01 to 2030-12-31 using MySQL 8+ Recursive CTE
USE enterprise_hr_dw;

SET SESSION cte_max_recursion_depth = 10000;

INSERT IGNORE INTO Dim_Date (
    date_key, full_date, day, month, month_name, quarter, year, weekday, weekend_flag
)
WITH RECURSIVE date_series AS (
    SELECT DATE('2015-01-01') AS dt
    UNION ALL
    SELECT DATE_ADD(dt, INTERVAL 1 DAY)
    FROM date_series
    WHERE dt < '2030-12-31'
)
SELECT
    CAST(DATE_FORMAT(dt, '%Y%m%d') AS UNSIGNED) AS date_key,
    dt AS full_date,
    DAY(dt) AS day,
    MONTH(dt) AS month,
    MONTHNAME(dt) AS month_name,
    QUARTER(dt) AS quarter,
    YEAR(dt) AS year,
    DAYNAME(dt) AS weekday,
    CASE WHEN DAYOFWEEK(dt) IN (1, 7) THEN TRUE ELSE FALSE END AS weekend_flag
FROM date_series;
