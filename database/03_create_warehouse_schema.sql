-- ============================================================================
-- 03_create_warehouse_schema.sql
-- Star Schema Data Warehouse (MySQL 8+)
-- Fact Grain: One row per employee performance review per project & period.
-- ============================================================================

CREATE DATABASE IF NOT EXISTS enterprise_hr_dw
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE enterprise_hr_dw;

-- 1. Calendar Dimension
CREATE TABLE IF NOT EXISTS Dim_Date (
    date_key        INT PRIMARY KEY,          -- YYYYMMDD
    full_date       DATE NOT NULL UNIQUE,
    day             TINYINT UNSIGNED NOT NULL,
    month           TINYINT UNSIGNED NOT NULL,
    month_name      VARCHAR(15) NOT NULL,
    quarter         TINYINT UNSIGNED NOT NULL,
    year            SMALLINT UNSIGNED NOT NULL,
    weekday         VARCHAR(12) NOT NULL,
    weekend_flag    BOOLEAN NOT NULL
) ENGINE=InnoDB;

-- 2. Department Dimension
CREATE TABLE IF NOT EXISTS Dim_Department (
    department_key  INT AUTO_INCREMENT PRIMARY KEY,
    department_id   INT NOT NULL UNIQUE,
    department_code VARCHAR(16) NOT NULL,
    department_name VARCHAR(100) NOT NULL,
    cost_center     VARCHAR(32) NOT NULL,
    location        VARCHAR(100) NOT NULL
) ENGINE=InnoDB;

-- 3. Project Dimension
CREATE TABLE IF NOT EXISTS Dim_Project (
    project_key         INT AUTO_INCREMENT PRIMARY KEY,
    project_id          INT NOT NULL UNIQUE,
    project_code        VARCHAR(24) NOT NULL,
    project_name        VARCHAR(150) NOT NULL,
    department_name     VARCHAR(100) NOT NULL,
    project_category    VARCHAR(80) NOT NULL,
    status              VARCHAR(30) NOT NULL,
    start_date          DATE NOT NULL,
    end_date            DATE NULL,
    budget              DECIMAL(14,2) NOT NULL DEFAULT 0.00
) ENGINE=InnoDB;

-- 4. Employee Dimension (SCD Type 2)
CREATE TABLE IF NOT EXISTS Dim_Employee (
    employee_key            BIGINT AUTO_INCREMENT PRIMARY KEY,
    employee_id             VARCHAR(20) NOT NULL,
    employee_name           VARCHAR(125) NOT NULL,
    email                   VARCHAR(150) NULL,
    gender                  VARCHAR(20) NULL,
    age                     TINYINT UNSIGNED NULL,
    department              VARCHAR(100) NOT NULL,
    job_role                VARCHAR(100) NOT NULL,
    job_level               TINYINT UNSIGNED NOT NULL DEFAULT 1,
    salary                  DECIMAL(12,2) NOT NULL,
    hire_date               DATE NULL,
    status                  VARCHAR(30) NOT NULL,
    attrition               VARCHAR(5) NOT NULL DEFAULT 'No',
    effective_start_date    DATE NOT NULL,
    effective_end_date      DATE NOT NULL DEFAULT '9999-12-31',
    is_current              BOOLEAN NOT NULL DEFAULT TRUE,
    change_reason           VARCHAR(100) NULL,
    record_hash             CHAR(64) NULL,
    CONSTRAINT chk_dim_emp_dates CHECK (effective_end_date >= effective_start_date)
) ENGINE=InnoDB;

-- 5. Fact Table: Fact_PerformanceReviews
-- Grain: One row per employee performance review (employee_id + project_id + review_period).
CREATE TABLE IF NOT EXISTS Fact_PerformanceReviews (
    review_fact_key     BIGINT AUTO_INCREMENT PRIMARY KEY,
    source_review_id    BIGINT NULL UNIQUE,
    business_review_key VARCHAR(80) NOT NULL UNIQUE, -- employee_id|project_id|review_period for idempotency
    employee_key        BIGINT NOT NULL,
    project_key         INT NOT NULL,
    department_key      INT NOT NULL,
    review_date_key     INT NOT NULL,
    review_period       VARCHAR(20) NOT NULL,
    performance_score   DECIMAL(4,2) NOT NULL,
    rating              TINYINT UNSIGNED NOT NULL,
    productivity_index  DECIMAL(5,2) NOT NULL,
    review_count        TINYINT UNSIGNED NOT NULL DEFAULT 1,
    CONSTRAINT fk_fact_emp FOREIGN KEY (employee_key)
        REFERENCES Dim_Employee(employee_key),
    CONSTRAINT fk_fact_proj FOREIGN KEY (project_key)
        REFERENCES Dim_Project(project_key),
    CONSTRAINT fk_fact_dept FOREIGN KEY (department_key)
        REFERENCES Dim_Department(department_key),
    CONSTRAINT fk_fact_date FOREIGN KEY (review_date_key)
        REFERENCES Dim_Date(date_key)
) ENGINE=InnoDB;
