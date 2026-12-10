# Project Report: Enterprise Employee Analytics & Data Warehouse System

**Assignment Title:** Enterprise Employee Analytics & Data Warehouse System  
**Architecture:** 3NF OLTP + Staging + Star Schema OLAP Data Warehouse (SCD Type 2) + Python OOP + Streamlit

---

## 1. Executive Summary
This project delivers a production-oriented Employee Analytics and Data Warehouse platform designed to bridge operational HR transaction processing with historical executive analytics. Built on Python 3, MySQL 8+, and Streamlit, the system ingests and scales the IBM HR Analytics Employee Attrition & Performance dataset (1,470 rows) to **100,000+ synthetic employees**, **131,600+ SCD Type 2 historical versions**, and **290,658+ performance review facts**, while remaining idempotent on repeated ETL runs.

## 2. Architectural Design Decisions

### 2.1 Separation of OLTP and OLAP
Operational HR applications require fast, normalized, consistent single-record updates (e.g., onboarding an employee or checking that project allocations do not exceed 100%). Analytical dashboards, conversely, require fast aggregations across hundreds of thousands of rows and historical point-in-time accuracy.
- **OLTP (`enterprise_hr_oltp`):** Normalized to Third Normal Form (3NF) with `Departments`, `JobRoles`, `EmployeeStatus`, `Employees`, `Projects`, `EmployeeAssignments`, `AssignmentHistory`, and `PerformanceReviews`.
- **Staging (`enterprise_hr_staging`):** Decouples raw CSV ingestion from production tables and maintains `etl_batch_log` for auditability.
- **OLAP (`enterprise_hr_dw`):** Implements a **Star Schema** centered on `Fact_PerformanceReviews` surrounded by `Dim_Employee`, `Dim_Project`, `Dim_Department`, and `Dim_Date`.

### 2.2 Explicit Fact Grain & Surrogate Keys
`Fact_PerformanceReviews` has an explicit, unmixed grain: **one row per employee performance review per project and review period**. All dimension foreign keys (`employee_key`, `project_key`, `department_key`, `review_date_key`) are surrogate keys. A `business_review_key` (`employee_id|project_id|review_period`) enforces uniqueness and idempotency.

### 2.3 Slowly Changing Dimension (SCD) Type 2
`Dim_Employee` tracks changes to `department`, `job_role`, `job_level`, `salary`, and `status`:
- Each version has a unique surrogate `employee_key` and shares the business key `employee_id`.
- Active current versions have `is_current = TRUE` and `effective_end_date = '9999-12-31'`.
- When a tracked attribute changes, the prior active row is expired (`effective_end_date = new_start_date - 1 day`, `is_current = FALSE`) inside an atomic transaction, and a new row is inserted.
- Non-overlapping date ranges are enforced in both the Python `HRDataSynthesizer`, `EmployeeManager`, `DimensionLoader`, and MySQL stored procedure `sp_upsert_dim_employee_scd2`.

## 3. Data Synthesis & ETL Implementation
- **Vectorized Synthesis (`src/etl/data_synthesizer.py`):** Uses `numpy` vectorized sampling conditioned on the IBM HR dataset's `(Department, JobRole, JobLevel, MonthlyIncome, Attrition)` distributions combined with `Faker` name pools, generating 100,000 employees in ~13 seconds in 25,000-row chunks.
- **Idempotent ETL (`src/etl/etl_pipeline.py`):**
  1. `DataCleaner` normalizes department names, validates `EMP-XXXXXX` IDs, parses ISO dates (safely handling `9999-12-31`), and deduplicates records.
  2. `DimensionLoader` loads `Dim_Date`, `Dim_Department`, `Dim_Project`, and `Dim_Employee` using SHA-256 `record_hash` comparisons before `FactLoader` runs.
  3. `FactLoader` resolves point-in-time `employee_key` values by matching `review_date BETWEEN effective_start_date AND effective_end_date`.
  4. Re-running the ETL skips all unchanged records with zero duplicates.

## 4. Python OOP & Database Layer
- **Singleton `DatabaseConnection` (`src/database/db_manager.py`):** Thread-safe pool initialization using `threading.Lock`, borrowing and closing connections per operation rather than sharing mutable cursor state.
- **Domain Entities (`src/entities/`):** `Employee`, `Project`, `ProjectAssignment`, and `PerformanceReview` dataclasses with `__post_init__` validation and business methods (`give_raise`, `transfer_department`, `performance_tier`).
- **Manager Layer (`src/managers/`):** `EmployeeManager`, `ProjectManager`, `ReviewManager`, and `AnalyticsManager` encapsulate all parameterized SQL and transaction boundaries, keeping Streamlit pages clean and focused on UI.

## 5. Advanced SQL & Analytics
`database/05_advanced_analytics.sql` and `06_stored_procedures.sql` demonstrate MySQL 8+ features including:
- **Recursive CTEs** for generating `Dim_Date` (2015–2030).
- **Window Functions** (`DENSE_RANK()`, `RANK()`, `ROW_NUMBER()`, `LAG()`, `LEAD()`, `SUM() OVER()`) for top performers by department, YoY trends, declining performance alerts, and salary progression.
- **Transactional Stored Procedures** with `SQLEXCEPTION` handlers for atomic rollbacks.

## 6. Verification & Test Results
- **Automated `pytest` Suite:** 9/9 unit and integration tests passed (`tests/test_entities.py`, `tests/test_data_synthesizer.py`, `tests/test_scd_type2.py`, `tests/test_managers.py`, `tests/test_etl_pipeline.py`).
- **100,000-Employee ETL Benchmark (Local SQLite):** Initial load inserted 100,000 OLTP employees, 131,600 `Dim_Employee` SCD2 rows, and 290,658 `Fact_PerformanceReviews` rows in 13.26s with 0 rejected rows; immediate rerun skipped 131,600 dimension rows and 290,658 fact rows in 8.36s (100% idempotent).
