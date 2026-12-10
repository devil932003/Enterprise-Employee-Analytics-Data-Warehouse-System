-- ============================================================================
-- 02_create_staging_schema.sql
-- Staging Schema & ETL Audit Logging (MySQL 8+)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS enterprise_hr_staging
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE enterprise_hr_staging;

CREATE TABLE IF NOT EXISTS stg_departments (
    department_id   INT,
    department_code VARCHAR(16),
    department_name VARCHAR(100),
    cost_center     VARCHAR(32),
    location        VARCHAR(100),
    loaded_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS stg_projects (
    project_id          INT,
    project_code        VARCHAR(24),
    project_name        VARCHAR(150),
    department_id       INT,
    department_name     VARCHAR(100),
    project_category    VARCHAR(80),
    status              VARCHAR(30),
    start_date          DATE,
    end_date            DATE,
    budget              DECIMAL(14,2),
    loaded_at           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS stg_employees (
    employee_id             VARCHAR(20),
    first_name              VARCHAR(60),
    last_name               VARCHAR(60),
    employee_name           VARCHAR(125),
    email                   VARCHAR(150),
    gender                  VARCHAR(20),
    age                     INT,
    department_id           INT,
    department              VARCHAR(100),
    job_role                VARCHAR(100),
    job_level               INT,
    salary                  DECIMAL(12,2),
    hire_date               DATE,
    termination_date        DATE,
    status                  VARCHAR(30),
    attrition               VARCHAR(10),
    education_level         INT,
    education_field         VARCHAR(80),
    total_working_years     INT,
    years_at_company        INT,
    work_life_balance       INT,
    job_satisfaction        INT,
    over_time               VARCHAR(10),
    base_performance_rating INT,
    loaded_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS stg_employee_history_scd2 (
    employee_id             VARCHAR(20),
    employee_name           VARCHAR(125),
    department              VARCHAR(100),
    job_role                VARCHAR(100),
    job_level               INT,
    salary                  DECIMAL(12,2),
    status                  VARCHAR(30),
    effective_start_date    DATE,
    effective_end_date      DATE,
    is_current              BOOLEAN,
    change_reason           VARCHAR(100),
    loaded_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS stg_employee_assignments (
    employee_id     VARCHAR(20),
    project_id      INT,
    allocation_pct  DECIMAL(5,2),
    start_date      DATE,
    end_date        DATE,
    role_on_project VARCHAR(80),
    is_active       BOOLEAN,
    loaded_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS stg_performance_reviews (
    employee_id         VARCHAR(20),
    project_id          INT,
    review_date         DATE,
    review_period       VARCHAR(20),
    performance_score   DECIMAL(4,2),
    rating              INT,
    productivity_index  DECIMAL(5,2),
    reviewer_comments   TEXT,
    loaded_at           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS etl_batch_log (
    batch_id        BIGINT AUTO_INCREMENT PRIMARY KEY,
    pipeline_name   VARCHAR(80) NOT NULL,
    step_name       VARCHAR(80) NOT NULL,
    inserted_count  INT NOT NULL DEFAULT 0,
    updated_count   INT NOT NULL DEFAULT 0,
    skipped_count   INT NOT NULL DEFAULT 0,
    rejected_count  INT NOT NULL DEFAULT 0,
    status          ENUM('RUNNING', 'SUCCESS', 'FAILED') NOT NULL DEFAULT 'RUNNING',
    started_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at     TIMESTAMP NULL,
    message         TEXT NULL
) ENGINE=InnoDB;
