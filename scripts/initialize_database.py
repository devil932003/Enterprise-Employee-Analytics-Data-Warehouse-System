"""Initialize MySQL 8+ or SQLite database schemas (OLTP, Staging, Data Warehouse)."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

from config.settings import get_settings
from src.database.db_manager import DatabaseConnection
from src.utils.logger import get_logger

logger = get_logger(__name__)

SQLITE_SCHEMA_DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS Departments (
    department_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    department_code TEXT NOT NULL UNIQUE,
    department_name TEXT NOT NULL UNIQUE,
    cost_center     TEXT NOT NULL,
    location        TEXT NOT NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS JobRoles (
    role_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    role_name       TEXT NOT NULL UNIQUE,
    department_id   INTEGER NOT NULL REFERENCES Departments(department_id),
    min_salary      REAL NOT NULL DEFAULT 24000.0,
    max_salary      REAL NOT NULL DEFAULT 350000.0
);

CREATE TABLE IF NOT EXISTS EmployeeStatus (
    status_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    status_name     TEXT NOT NULL UNIQUE,
    is_active_flag  INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS Employees (
    employee_id         TEXT PRIMARY KEY,
    first_name          TEXT NOT NULL,
    last_name           TEXT NOT NULL,
    employee_name       TEXT NOT NULL,
    email               TEXT NOT NULL UNIQUE,
    gender              TEXT NOT NULL,
    age                 INTEGER NOT NULL CHECK (age BETWEEN 18 AND 100),
    department_id       INTEGER NOT NULL REFERENCES Departments(department_id),
    role_id             INTEGER NOT NULL REFERENCES JobRoles(role_id),
    job_level           INTEGER NOT NULL DEFAULT 1 CHECK (job_level BETWEEN 1 AND 10),
    salary              REAL NOT NULL CHECK (salary > 0),
    hire_date           TEXT NOT NULL,
    termination_date    TEXT NULL,
    status_id           INTEGER NOT NULL REFERENCES EmployeeStatus(status_id),
    attrition           TEXT NOT NULL DEFAULT 'No',
    education_level     INTEGER NOT NULL DEFAULT 3,
    education_field     TEXT NOT NULL DEFAULT 'Other',
    total_working_years INTEGER NOT NULL DEFAULT 0,
    years_at_company    INTEGER NOT NULL DEFAULT 0,
    work_life_balance   INTEGER NOT NULL DEFAULT 3,
    job_satisfaction    INTEGER NOT NULL DEFAULT 3,
    over_time           TEXT NOT NULL DEFAULT 'No',
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS EmployeeIdSequence (
    seq_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS Projects (
    project_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_code        TEXT NOT NULL UNIQUE,
    project_name        TEXT NOT NULL,
    department_id       INTEGER NOT NULL REFERENCES Departments(department_id),
    project_category    TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'Active',
    start_date          TEXT NOT NULL,
    end_date            TEXT NULL,
    budget              REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS EmployeeAssignments (
    assignment_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id     TEXT NOT NULL REFERENCES Employees(employee_id) ON DELETE CASCADE,
    project_id      INTEGER NOT NULL REFERENCES Projects(project_id) ON DELETE CASCADE,
    allocation_pct  REAL NOT NULL CHECK (allocation_pct > 0 AND allocation_pct <= 100),
    start_date      TEXT NOT NULL,
    end_date        TEXT NULL,
    role_on_project TEXT NOT NULL DEFAULT 'Contributor',
    is_active       INTEGER NOT NULL DEFAULT 1,
    UNIQUE (employee_id, project_id, start_date)
);

CREATE TABLE IF NOT EXISTS PerformanceReviews (
    review_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id         TEXT NOT NULL REFERENCES Employees(employee_id) ON DELETE CASCADE,
    project_id          INTEGER NOT NULL REFERENCES Projects(project_id),
    review_date         TEXT NOT NULL,
    review_period       TEXT NOT NULL,
    performance_score   REAL NOT NULL CHECK (performance_score BETWEEN 1.0 AND 5.0),
    rating              INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    productivity_index  REAL NOT NULL DEFAULT 75.0,
    reviewer_comments   TEXT NULL,
    UNIQUE (employee_id, project_id, review_period)
);

CREATE TABLE IF NOT EXISTS stg_departments (
    department_id   INTEGER,
    department_code TEXT,
    department_name TEXT,
    cost_center     TEXT,
    location        TEXT,
    loaded_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg_projects (
    project_id          INTEGER,
    project_code        TEXT,
    project_name        TEXT,
    department_id       INTEGER,
    department_name     TEXT,
    project_category    TEXT,
    status              TEXT,
    start_date          TEXT,
    end_date            TEXT,
    budget              REAL,
    loaded_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg_employees (
    employee_id             TEXT,
    first_name              TEXT,
    last_name               TEXT,
    employee_name           TEXT,
    email                   TEXT,
    gender                  TEXT,
    age                     INTEGER,
    department_id           INTEGER,
    department              TEXT,
    job_role                TEXT,
    job_level               INTEGER,
    salary                  REAL,
    hire_date               TEXT,
    termination_date        TEXT,
    status                  TEXT,
    attrition               TEXT,
    education_level         INTEGER,
    education_field         TEXT,
    total_working_years     INTEGER,
    years_at_company        INTEGER,
    work_life_balance       INTEGER,
    job_satisfaction        INTEGER,
    over_time               TEXT,
    base_performance_rating INTEGER,
    loaded_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg_employee_history_scd2 (
    employee_id          TEXT,
    employee_name        TEXT,
    department           TEXT,
    job_role             TEXT,
    job_level            INTEGER,
    salary               REAL,
    status               TEXT,
    effective_start_date TEXT,
    effective_end_date   TEXT,
    is_current           INTEGER,
    change_reason        TEXT,
    loaded_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg_employee_assignments (
    employee_id     TEXT,
    project_id      INTEGER,
    allocation_pct  REAL,
    start_date      TEXT,
    end_date        TEXT,
    role_on_project TEXT,
    is_active       INTEGER,
    loaded_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS stg_performance_reviews (
    employee_id         TEXT,
    project_id          INTEGER,
    review_date         TEXT,
    review_period       TEXT,
    performance_score   REAL,
    rating              INTEGER,
    productivity_index  REAL,
    reviewer_comments   TEXT,
    loaded_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS etl_batch_log (
    batch_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_name   TEXT NOT NULL,
    step_name       TEXT NOT NULL,
    inserted_count  INTEGER NOT NULL DEFAULT 0,
    updated_count   INTEGER NOT NULL DEFAULT 0,
    skipped_count   INTEGER NOT NULL DEFAULT 0,
    rejected_count  INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL,
    started_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finished_at     TIMESTAMP NULL,
    message         TEXT NULL
);

CREATE TABLE IF NOT EXISTS Dim_Date (
    date_key        INTEGER PRIMARY KEY,
    full_date       TEXT NOT NULL UNIQUE,
    day             INTEGER NOT NULL,
    month           INTEGER NOT NULL,
    month_name      TEXT NOT NULL,
    quarter         INTEGER NOT NULL,
    year            INTEGER NOT NULL,
    weekday         TEXT NOT NULL,
    weekend_flag    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS Dim_Department (
    department_key  INTEGER PRIMARY KEY AUTOINCREMENT,
    department_id   INTEGER NOT NULL UNIQUE,
    department_code TEXT NOT NULL,
    department_name TEXT NOT NULL,
    cost_center     TEXT NOT NULL,
    location        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS Dim_Project (
    project_key         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER NOT NULL UNIQUE,
    project_code        TEXT NOT NULL,
    project_name        TEXT NOT NULL,
    department_name     TEXT NOT NULL,
    project_category    TEXT NOT NULL,
    status              TEXT NOT NULL,
    start_date          TEXT NOT NULL,
    end_date            TEXT NULL,
    budget              REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS Dim_Employee (
    employee_key            INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id             TEXT NOT NULL,
    employee_name           TEXT NOT NULL,
    email                   TEXT NULL,
    gender                  TEXT NULL,
    age                     INTEGER NULL,
    department              TEXT NOT NULL,
    job_role                TEXT NOT NULL,
    job_level               INTEGER NOT NULL DEFAULT 1,
    salary                  REAL NOT NULL,
    hire_date               TEXT NULL,
    status                  TEXT NOT NULL,
    attrition               TEXT NOT NULL DEFAULT 'No',
    effective_start_date    TEXT NOT NULL,
    effective_end_date      TEXT NOT NULL DEFAULT '9999-12-31',
    is_current              INTEGER NOT NULL DEFAULT 1,
    change_reason           TEXT NULL,
    record_hash             TEXT NULL
);

CREATE TABLE IF NOT EXISTS Fact_PerformanceReviews (
    review_fact_key     INTEGER PRIMARY KEY AUTOINCREMENT,
    source_review_id    INTEGER NULL UNIQUE,
    business_review_key TEXT NOT NULL UNIQUE,
    employee_key        INTEGER NOT NULL REFERENCES Dim_Employee(employee_key),
    project_key         INTEGER NOT NULL REFERENCES Dim_Project(project_key),
    department_key      INTEGER NOT NULL REFERENCES Dim_Department(department_key),
    review_date_key     INTEGER NOT NULL REFERENCES Dim_Date(date_key),
    review_period       TEXT NOT NULL,
    performance_score   REAL NOT NULL,
    rating              INTEGER NOT NULL,
    productivity_index  REAL NOT NULL,
    review_count        INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_sqlite_dim_emp_biz ON Dim_Employee(employee_id, is_current);
CREATE INDEX IF NOT EXISTS idx_sqlite_dim_emp_range ON Dim_Employee(employee_id, effective_start_date, effective_end_date);
CREATE INDEX IF NOT EXISTS idx_sqlite_fact_emp ON Fact_PerformanceReviews(employee_key);
CREATE INDEX IF NOT EXISTS idx_sqlite_fact_dept ON Fact_PerformanceReviews(department_key, review_date_key);
"""


def _execute_mysql_script(db: DatabaseConnection, sql_path: Path) -> None:
    """Execute a MySQL DDL/procedure file handling DELIMITER changes."""
    import mysql.connector

    cfg = db.config.db
    conn = mysql.connector.connect(host=cfg.host, port=cfg.port, user=cfg.user, password=cfg.password)
    cursor = conn.cursor()
    delimiter = ";"
    buffer = []

    try:
        for raw_line in sql_path.read_text(encoding="utf-8").splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("--"):
                continue
            if stripped.upper().startswith("DELIMITER "):
                delimiter = stripped.split(None, 1)[1].strip()
                continue
            buffer.append(raw_line)
            joined = "\n".join(buffer)
            if joined.rstrip().endswith(delimiter):
                stmt = joined.rstrip()[:-len(delimiter)].strip()
                if stmt:
                    cursor.execute(stmt)
                buffer.clear()
        conn.commit()
        logger.info("Executed MySQL script: %s", sql_path.name)
    finally:
        cursor.close()
        conn.close()


def initialize_database(db: Optional[DatabaseConnection] = None) -> None:
    db = db or DatabaseConnection()
    settings = get_settings()

    if db.backend == "sqlite":
        conn = db.get_connection()
        try:
            conn.executescript(SQLITE_SCHEMA_DDL)
            conn.commit()
            logger.info("SQLite schema initialized at %s", settings.db.sqlite_path)
        finally:
            conn.close()
        return

    sql_dir = settings.base_dir / "database"
    for fname in (
        "01_create_oltp_schema.sql",
        "02_create_staging_schema.sql",
        "03_create_warehouse_schema.sql",
        "04_seed_reference_data.sql",
        "06_stored_procedures.sql",
        "07_indexes_and_constraints.sql",
    ):
        _execute_mysql_script(db, sql_dir / fname)


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize OLTP, Staging, and Data Warehouse schemas.")
    parser.parse_args()
    initialize_database()
    print("Database schemas initialized successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())