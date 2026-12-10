-- ============================================================================
-- 06_stored_procedures.sql
-- MySQL 8+ Stored Procedures for Warehouse Loading & SCD Type 2 Updates
-- ============================================================================

USE enterprise_hr_dw;

-- 1. Load Dim_Department from OLTP
DROP PROCEDURE IF EXISTS sp_load_dim_department;
DELIMITER $$
CREATE PROCEDURE sp_load_dim_department()
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    INSERT INTO enterprise_hr_dw.Dim_Department (
        department_id, department_code, department_name, cost_center, location
    )
    SELECT
        d.department_id, d.department_code, d.department_name, d.cost_center, d.location
    FROM enterprise_hr_oltp.Departments d
    ON DUPLICATE KEY UPDATE
        department_code = VALUES(department_code),
        department_name = VALUES(department_name),
        cost_center     = VALUES(cost_center),
        location        = VALUES(location);
    COMMIT;
END$$
DELIMITER ;

-- 2. Load Dim_Project from OLTP
DROP PROCEDURE IF EXISTS sp_load_dim_project;
DELIMITER $$
CREATE PROCEDURE sp_load_dim_project()
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    INSERT INTO enterprise_hr_dw.Dim_Project (
        project_id, project_code, project_name, department_name,
        project_category, status, start_date, end_date, budget
    )
    SELECT
        p.project_id,
        p.project_code,
        p.project_name,
        d.department_name,
        p.project_category,
        p.status,
        p.start_date,
        p.end_date,
        p.budget
    FROM enterprise_hr_oltp.Projects p
    JOIN enterprise_hr_oltp.Departments d ON p.department_id = d.department_id
    ON DUPLICATE KEY UPDATE
        project_name     = VALUES(project_name),
        department_name  = VALUES(department_name),
        project_category = VALUES(project_category),
        status           = VALUES(status),
        end_date         = VALUES(end_date),
        budget           = VALUES(budget);
    COMMIT;
END$$
DELIMITER ;

-- 3. Handle SCD Type 2 Employee Attribute Change (Department, Role, Level, Salary, Status)
DROP PROCEDURE IF EXISTS sp_upsert_dim_employee_scd2;
DELIMITER $$
CREATE PROCEDURE sp_upsert_dim_employee_scd2(
    IN p_employee_id      VARCHAR(20),
    IN p_employee_name    VARCHAR(125),
    IN p_email            VARCHAR(150),
    IN p_gender           VARCHAR(20),
    IN p_age              INT,
    IN p_department       VARCHAR(100),
    IN p_job_role         VARCHAR(100),
    IN p_job_level        INT,
    IN p_salary           DECIMAL(12,2),
    IN p_hire_date        DATE,
    IN p_status           VARCHAR(30),
    IN p_attrition        VARCHAR(5),
    IN p_effective_date   DATE,
    IN p_change_reason    VARCHAR(100)
)
BEGIN
    DECLARE v_existing_key BIGINT DEFAULT NULL;
    DECLARE v_curr_dept VARCHAR(100);
    DECLARE v_curr_role VARCHAR(100);
    DECLARE v_curr_level INT;
    DECLARE v_curr_salary DECIMAL(12,2);
    DECLARE v_curr_status VARCHAR(30);

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;

    SELECT employee_key, department, job_role, job_level, salary, status
      INTO v_existing_key, v_curr_dept, v_curr_role, v_curr_level, v_curr_salary, v_curr_status
      FROM enterprise_hr_dw.Dim_Employee
     WHERE employee_id = p_employee_id
       AND is_current = TRUE
     LIMIT 1;

    IF v_existing_key IS NULL THEN
        INSERT INTO enterprise_hr_dw.Dim_Employee (
            employee_id, employee_name, email, gender, age,
            department, job_role, job_level, salary, hire_date,
            status, attrition, effective_start_date, effective_end_date,
            is_current, change_reason
        ) VALUES (
            p_employee_id, p_employee_name, p_email, p_gender, p_age,
            p_department, p_job_role, p_job_level, p_salary, p_hire_date,
            p_status, p_attrition, p_effective_date, '9999-12-31',
            TRUE, COALESCE(p_change_reason, 'Initial Load')
        );
    ELSEIF (
        v_curr_dept <> p_department
        OR v_curr_role <> p_job_role
        OR v_curr_level <> p_job_level
        OR v_curr_salary <> p_salary
        OR v_curr_status <> p_status
    ) THEN
        -- Expire current version cleanly without date overlap
        UPDATE enterprise_hr_dw.Dim_Employee
           SET effective_end_date = DATE_SUB(p_effective_date, INTERVAL 1 DAY),
               is_current = FALSE
         WHERE employee_key = v_existing_key;

        -- Insert new current version
        INSERT INTO enterprise_hr_dw.Dim_Employee (
            employee_id, employee_name, email, gender, age,
            department, job_role, job_level, salary, hire_date,
            status, attrition, effective_start_date, effective_end_date,
            is_current, change_reason
        ) VALUES (
            p_employee_id, p_employee_name, p_email, p_gender, p_age,
            p_department, p_job_role, p_job_level, p_salary, p_hire_date,
            p_status, p_attrition, p_effective_date, '9999-12-31',
            TRUE, COALESCE(p_change_reason, 'Attribute Update')
        );
    END IF;

    COMMIT;
END$$
DELIMITER ;

-- 4. Incremental Idempotent Load of Fact_PerformanceReviews
DROP PROCEDURE IF EXISTS sp_load_fact_performance_reviews;
DELIMITER $$
CREATE PROCEDURE sp_load_fact_performance_reviews()
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    INSERT IGNORE INTO enterprise_hr_dw.Fact_PerformanceReviews (
        source_review_id,
        business_review_key,
        employee_key,
        project_key,
        department_key,
        review_date_key,
        review_period,
        performance_score,
        rating,
        productivity_index,
        review_count
    )
    SELECT
        r.review_id,
        CONCAT(r.employee_id, '|', r.project_id, '|', r.review_period) AS business_review_key,
        de.employee_key,
        dp.project_key,
        dd.department_key,
        CAST(DATE_FORMAT(r.review_date, '%Y%m%d') AS UNSIGNED) AS review_date_key,
        r.review_period,
        r.performance_score,
        r.rating,
        r.productivity_index,
        1
    FROM enterprise_hr_oltp.PerformanceReviews r
    JOIN enterprise_hr_dw.Dim_Employee de
      ON de.employee_id = r.employee_id
     AND r.review_date BETWEEN de.effective_start_date AND de.effective_end_date
    JOIN enterprise_hr_dw.Dim_Project dp
      ON dp.project_id = r.project_id
    JOIN enterprise_hr_oltp.Employees oe
      ON oe.employee_id = r.employee_id
    JOIN enterprise_hr_dw.Dim_Department dd
      ON dd.department_id = oe.department_id;
    COMMIT;
END$$
DELIMITER ;

-- 5. Master ETL Orchestration Stored Procedure
DROP PROCEDURE IF EXISTS sp_run_full_etl;
DELIMITER $$
CREATE PROCEDURE sp_run_full_etl()
BEGIN
    CALL sp_load_dim_department();
    CALL sp_load_dim_project();
    CALL sp_load_fact_performance_reviews();
END$$
DELIMITER ;
