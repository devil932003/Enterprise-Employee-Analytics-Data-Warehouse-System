-- ============================================================================
-- 01_create_oltp_schema.sql
-- Normalized 3NF OLTP Database Schema (MySQL 8+)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS enterprise_hr_oltp
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE enterprise_hr_oltp;

-- 1. Departments
CREATE TABLE IF NOT EXISTS Departments (
    department_id   INT AUTO_INCREMENT PRIMARY KEY,
    department_code VARCHAR(16) NOT NULL UNIQUE,
    department_name VARCHAR(100) NOT NULL UNIQUE,
    cost_center     VARCHAR(32) NOT NULL,
    location        VARCHAR(100) NOT NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. JobRoles (3NF lookup linked to Department)
CREATE TABLE IF NOT EXISTS JobRoles (
    role_id         INT AUTO_INCREMENT PRIMARY KEY,
    role_name       VARCHAR(100) NOT NULL UNIQUE,
    department_id   INT NOT NULL,
    min_salary      DECIMAL(12,2) NOT NULL DEFAULT 24000.00,
    max_salary      DECIMAL(12,2) NOT NULL DEFAULT 350000.00,
    CONSTRAINT fk_jobroles_dept FOREIGN KEY (department_id)
        REFERENCES Departments(department_id) ON UPDATE CASCADE,
    CONSTRAINT chk_jobroles_salary CHECK (min_salary > 0 AND max_salary >= min_salary)
) ENGINE=InnoDB;

-- 3. EmployeeStatus
CREATE TABLE IF NOT EXISTS EmployeeStatus (
    status_id       INT AUTO_INCREMENT PRIMARY KEY,
    status_name     VARCHAR(30) NOT NULL UNIQUE,
    is_active_flag  BOOLEAN NOT NULL DEFAULT TRUE
) ENGINE=InnoDB;

-- 4. Employees (Current Operational Snapshot)
CREATE TABLE IF NOT EXISTS Employees (
    employee_id         VARCHAR(20) PRIMARY KEY,
    first_name          VARCHAR(60) NOT NULL,
    last_name           VARCHAR(60) NOT NULL,
    employee_name       VARCHAR(125) NOT NULL,
    email               VARCHAR(150) NOT NULL UNIQUE,
    gender              VARCHAR(20) NOT NULL,
    age                 TINYINT UNSIGNED NOT NULL,
    department_id       INT NOT NULL,
    role_id             INT NOT NULL,
    job_level           TINYINT UNSIGNED NOT NULL DEFAULT 1,
    salary              DECIMAL(12,2) NOT NULL,
    hire_date           DATE NOT NULL,
    termination_date    DATE NULL,
    status_id           INT NOT NULL,
    attrition           ENUM('Yes', 'No') NOT NULL DEFAULT 'No',
    education_level     TINYINT UNSIGNED NOT NULL DEFAULT 3,
    education_field     VARCHAR(80) NOT NULL DEFAULT 'Other',
    total_working_years TINYINT UNSIGNED NOT NULL DEFAULT 0,
    years_at_company    TINYINT UNSIGNED NOT NULL DEFAULT 0,
    work_life_balance   TINYINT UNSIGNED NOT NULL DEFAULT 3,
    job_satisfaction    TINYINT UNSIGNED NOT NULL DEFAULT 3,
    over_time           ENUM('Yes', 'No') NOT NULL DEFAULT 'No',
    updated_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_emp_dept FOREIGN KEY (department_id)
        REFERENCES Departments(department_id) ON UPDATE CASCADE,
    CONSTRAINT fk_emp_role FOREIGN KEY (role_id)
        REFERENCES JobRoles(role_id) ON UPDATE CASCADE,
    CONSTRAINT fk_emp_status FOREIGN KEY (status_id)
        REFERENCES EmployeeStatus(status_id) ON UPDATE CASCADE,
    CONSTRAINT chk_emp_age CHECK (age BETWEEN 18 AND 100),
    CONSTRAINT chk_emp_salary CHECK (salary > 0),
    CONSTRAINT chk_emp_level CHECK (job_level BETWEEN 1 AND 10),
    CONSTRAINT chk_emp_dates CHECK (termination_date IS NULL OR termination_date >= hire_date)
) ENGINE=InnoDB;

-- 4b. Atomic Sequence Table for Auto-Generating EMP-XXXXXX IDs
CREATE TABLE IF NOT EXISTS EmployeeIdSequence (
    seq_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 5. Projects
CREATE TABLE IF NOT EXISTS Projects (
    project_id          INT AUTO_INCREMENT PRIMARY KEY,
    project_code        VARCHAR(24) NOT NULL UNIQUE,
    project_name        VARCHAR(150) NOT NULL,
    department_id       INT NOT NULL,
    project_category    VARCHAR(80) NOT NULL,
    status              ENUM('Planned', 'Active', 'On Hold', 'Completed', 'Cancelled') NOT NULL DEFAULT 'Active',
    start_date          DATE NOT NULL,
    end_date            DATE NULL,
    budget              DECIMAL(14,2) NOT NULL DEFAULT 0.00,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_proj_dept FOREIGN KEY (department_id)
        REFERENCES Departments(department_id) ON UPDATE CASCADE,
    CONSTRAINT chk_proj_budget CHECK (budget >= 0),
    CONSTRAINT chk_proj_dates CHECK (end_date IS NULL OR end_date >= start_date)
) ENGINE=InnoDB;

-- 6. EmployeeAssignments (Many-to-Many Bridge)
CREATE TABLE IF NOT EXISTS EmployeeAssignments (
    assignment_id   BIGINT AUTO_INCREMENT PRIMARY KEY,
    employee_id     VARCHAR(20) NOT NULL,
    project_id      INT NOT NULL,
    allocation_pct  DECIMAL(5,2) NOT NULL,
    start_date      DATE NOT NULL,
    end_date        DATE NULL,
    role_on_project VARCHAR(80) NOT NULL DEFAULT 'Contributor',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_assign_emp FOREIGN KEY (employee_id)
        REFERENCES Employees(employee_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_assign_proj FOREIGN KEY (project_id)
        REFERENCES Projects(project_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT chk_assign_alloc CHECK (allocation_pct > 0 AND allocation_pct <= 100),
    CONSTRAINT chk_assign_dates CHECK (end_date IS NULL OR end_date >= start_date),
    CONSTRAINT uq_emp_proj_start UNIQUE (employee_id, project_id, start_date)
) ENGINE=InnoDB;

-- 7. AssignmentHistory (Audit Trail for Allocation Changes)
CREATE TABLE IF NOT EXISTS AssignmentHistory (
    history_id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    assignment_id           BIGINT NOT NULL,
    employee_id             VARCHAR(20) NOT NULL,
    project_id              INT NOT NULL,
    previous_allocation_pct DECIMAL(5,2) NULL,
    new_allocation_pct      DECIMAL(5,2) NOT NULL,
    changed_at              TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    change_note             VARCHAR(255) NULL,
    CONSTRAINT fk_ahist_assign FOREIGN KEY (assignment_id)
        REFERENCES EmployeeAssignments(assignment_id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 8. PerformanceReviews
CREATE TABLE IF NOT EXISTS PerformanceReviews (
    review_id           BIGINT AUTO_INCREMENT PRIMARY KEY,
    employee_id         VARCHAR(20) NOT NULL,
    project_id          INT NOT NULL,
    review_date         DATE NOT NULL,
    review_period       VARCHAR(20) NOT NULL,
    performance_score   DECIMAL(4,2) NOT NULL,
    rating              TINYINT UNSIGNED NOT NULL,
    productivity_index  DECIMAL(5,2) NOT NULL DEFAULT 75.00,
    reviewer_comments   TEXT NULL,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_rev_emp FOREIGN KEY (employee_id)
        REFERENCES Employees(employee_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_rev_proj FOREIGN KEY (project_id)
        REFERENCES Projects(project_id) ON UPDATE CASCADE,
    CONSTRAINT chk_rev_score CHECK (performance_score BETWEEN 1.00 AND 5.00),
    CONSTRAINT chk_rev_rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT chk_rev_prod CHECK (productivity_index BETWEEN 0.00 AND 100.00),
    CONSTRAINT uq_emp_proj_period UNIQUE (employee_id, project_id, review_period)
) ENGINE=InnoDB;

-- Trigger to prevent active over-allocation (>100%) on INSERT
DROP TRIGGER IF EXISTS trg_prevent_over_allocation_ins;
DELIMITER $$
CREATE TRIGGER trg_prevent_over_allocation_ins
BEFORE INSERT ON EmployeeAssignments
FOR EACH ROW
BEGIN
    DECLARE v_total DECIMAL(6,2) DEFAULT 0.00;
    IF NEW.is_active = TRUE THEN
        SELECT COALESCE(SUM(allocation_pct), 0.00)
          INTO v_total
          FROM EmployeeAssignments
         WHERE employee_id = NEW.employee_id
           AND is_active = TRUE;
        IF (v_total + NEW.allocation_pct) > 100.00 THEN
            SIGNAL SQLSTATE '45000'
                SET MESSAGE_TEXT = 'Total active project allocation for employee cannot exceed 100%.';
        END IF;
    END IF;
END$$
DELIMITER ;