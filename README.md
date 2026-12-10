# Enterprise Employee Analytics & Data Warehouse System

An end-to-end **Enterprise HR Operations & Analytical Data Warehouse Platform** combining a normalized 3NF MySQL 8+ OLTP database, a Star Schema OLAP Data Warehouse with **Slowly Changing Dimension (SCD) Type 2** historical tracking, a scalable **100,000+ employee** synthetic data generator, an idempotent Python ETL pipeline, a genuine OOP backend, and an interactive **Streamlit + Plotly** executive portal.

---

## 1. Business Problem & Objectives
HR and executive teams often struggle with fragmented operational spreadsheets that overwrite employee history whenever someone transfers departments, receives a promotion, or gets a salary revision. This platform solves that by separating:
- **Operational Transactions (OLTP):** Current employee profiles, projects, many-to-many project allocations (enforcing `<= 100%` active allocation), and performance reviews.
- **Analytical History (OLAP Star Schema):** Preserving every historical employee version via **SCD Type 2** so point-in-time performance reviews, attrition trends, and compensation progressions remain 100% accurate over time.

## 2. Key Features
- **3NF OLTP Schema (`enterprise_hr_oltp`):** `Departments`, `JobRoles`, `EmployeeStatus`, `Employees`, `Projects`, `EmployeeAssignments`, `AssignmentHistory`, `PerformanceReviews`, plus MySQL trigger & check constraints.
- **Star Schema DW (`enterprise_hr_dw`):** `Fact_PerformanceReviews` (grain: 1 row per employee review per project & period) linked via surrogate keys to `Dim_Employee` (SCD Type 2), `Dim_Project`, `Dim_Department`, and `Dim_Date`.
- **100,000+ Record Data Synthesizer:** Vectorized `pandas` + `Faker` generator grounded in the **IBM HR Analytics Employee Attrition & Performance** dataset (1,470 rows), generating non-overlapping SCD Type 2 history in memory-bounded chunks.
- **Idempotent Python ETL Pipeline:** Cleans, normalizes, deduplicates, computes SHA-256 attribute hashes for SCD Type 2 change detection, resolves point-in-time surrogate keys, and logs batch metrics to `etl_batch_log`.
- **Python OOP Architecture:** Thread-safe Singleton `DatabaseConnection` (MySQL 8+ connection pool + SQLite fallback for offline testing), `TransactionManager`, encapsulated `Employee`/`Project`/`PerformanceReview` entities, and `EmployeeManager`/`ProjectManager`/`ReviewManager`/`AnalyticsManager`.
- **Multi-Page Streamlit Portal:** Employee onboarding & SCD2 updates, Project staffing & bottleneck detection, Performance review submission with duplicate prevention, and a Star Schema Analytics Dashboard with 8 Plotly visualizations.

## 3. Technology Stack
- **Language:** Python 3.11+
- **Databases:** MySQL 8+ (OLTP, Staging, DW) with MySQL Workbench; SQLite fallback for local offline testing
- **Data & ETL:** `pandas`, `numpy`, `Faker`, `mysql-connector-python`, `SQLAlchemy`, `python-dotenv`
- **Frontend & Visualization:** `Streamlit`, `Plotly`
- **Testing & Diagrams:** `pytest`, Draw.io (`.drawio` editable XML)

## 4. Architecture & Repository Structure
```
employee-analytics-data-warehouse/
├── app.py                          # Main Streamlit portal
├── requirements.txt                # Python dependencies
├── packages.txt                    # System packages for Streamlit Cloud
├── .env.example                    # Environment variable template
├── .gitignore                      # Excludes secrets, caches, large CSVs
├── GITHUB_WORKFLOW.md              # Git branching & PR guide
├── config/settings.py              # Env + Streamlit Secrets loader
├── data/
│   ├── raw/                        # IBM HR dataset CSV
│   ├── processed/                  # Local SQLite DB (if used)
│   └── generated/                  # Synthesized 100k+ staging CSVs
├── database/                       # MySQL 8+ DDL, DML, CTEs, Window Functions, SPs
├── diagrams/                       # Editable .drawio XML diagrams
├── docs/PROJECT_REPORT.md          # Formal training assignment report
├── pages/                          # Streamlit multipage modules
├── scripts/                        # CLI entrypoints (download, synthesize, init, ETL)
├── src/                            # Modular OOP Python backend
└── tests/                          # pytest unit & integration tests
```

## 5. OLTP vs. OLAP Star Schema & SCD Type 2
- **Why Star Schema?** `Fact_PerformanceReviews` sits at the center with numeric measures (`performance_score`, `rating`, `productivity_index`, `review_count`) and foreign keys to denormalized, query-optimized dimension tables (`Dim_Employee`, `Dim_Project`, `Dim_Department`, `Dim_Date`). This minimizes join depth and accelerates executive aggregations across 100,000+ employees.
- **How SCD Type 2 Works:** In `Dim_Employee`, `employee_key` is the surrogate primary key while `employee_id` is the business key. When an employee's `department`, `job_role`, `job_level`, `salary`, or `status` changes:
  1. The current row (`is_current = TRUE`) is expired by setting `effective_end_date = effective_start_date_of_new_row - 1 day` and `is_current = FALSE`.
  2. A new row is inserted with a new `employee_key`, `effective_end_date = '9999-12-31'`, and `is_current = TRUE`.
  3. Fact loading matches `review_date BETWEEN effective_start_date AND effective_end_date`, preserving exact historical department/role attribution.

## 6. Python OOP & Singleton Considerations
`DatabaseConnection` (`src/database/db_manager.py`) uses a thread-safe Singleton (`threading.Lock`) to manage a single `MySQLConnectionPool` per process. **Limitation in multi-threaded/cloud environments:** A Singleton is scoped to a single OS process; in multi-worker deployments (e.g., Gunicorn workers or Streamlit Cloud horizontal replicas), each process maintains its own pool, so pool sizes must be sized within the MySQL server's `max_connections` budget. Crucially, `DatabaseConnection` never stores a shared mutable connection/cursor on `self`—each query borrows and closes a pooled connection cleanly.

## 7. Setup & Execution Instructions

### Step 1: Clone & Install Dependencies
```bash
git clone <your-repo-url>
cd employee-analytics-data-warehouse
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Step 2: Configure Environment
```bash
cp .env.example .env
# Edit .env with your MySQL 8+ credentials (or set DB_BACKEND=sqlite for local offline testing)
```

### Step 3: Download Dataset & Generate 100,000+ Employees
If direct download is blocked in your network, manually download `WA_Fn-UseC_-HR-Employee-Attrition.csv` from [Kaggle IBM HR Analytics](https://www.kaggle.com/datasets/pavansubhasht/ibm-hr-analytics-attrition-dataset) and place it at `data/raw/WA_Fn-UseC_-HR-Employee-Attrition.csv`.
```bash
python -m scripts.download_dataset
python -m scripts.generate_data --employees 100000 --seed 42
```

### Step 4: Initialize Databases & Run ETL
```bash
python -m scripts.initialize_database
python -m scripts.load_staging   # Reloads generated CSVs into staging tables
python -m scripts.run_etl        # Reads staging by default, then loads OLTP and the warehouse
```
To bypass staging and read the generated CSV files directly, use
`python -m scripts.run_etl --source csv`.

### Step 5: Launch Streamlit Application
```bash
streamlit run app.py
```

### Step 6: Run Automated Tests
```bash
pytest -v
```
Unit tests (`test_entities.py`, `test_data_synthesizer.py`) and SQLite-backed integration tests (`test_scd_type2.py`, `test_managers.py`, `test_etl_pipeline.py`) run without requiring an external MySQL server.

## 8. Streamlit Community Cloud Deployment
> **Important:** Streamlit Community Cloud runs in a remote container and **cannot connect to a `localhost` MySQL database** on your personal computer. You must host your MySQL 8+ database on a cloud provider (e.g., AWS RDS, Google Cloud SQL, Azure Database for MySQL, PlanetScale/Aiven, or Railway) with public/allowlisted TLS access.

1. Push this repository to GitHub (ensure `.env` and `.streamlit/secrets.toml` are **not** committed).
2. In Streamlit Community Cloud, create a new app pointing to `app.py`.
3. Open **App Settings -> Secrets** and configure:
   ```toml
   DB_BACKEND = "mysql"
   MYSQL_HOST = "your-cloud-mysql-host.example.com"
   MYSQL_PORT = "3306"
   MYSQL_USER = "your_db_user"
   MYSQL_PASSWORD = "your_secure_password"
   MYSQL_OLTP_DB = "enterprise_hr_oltp"
   MYSQL_STAGING_DB = "enterprise_hr_staging"
   MYSQL_DW_DB = "enterprise_hr_dw"
   ```
4. Deploy and verify the connection status in the sidebar.

## 9. Screenshots
*(Add screenshots of your local or deployed Streamlit pages here after launching `streamlit run app.py`:)*
- `docs/screenshots/home_portal.png` — Executive Portal Overview
- `docs/screenshots/employee_scd2.png` — Employee SCD Type 2 History
- `docs/screenshots/analytics_dashboard.png` — Star Schema Analytics Dashboard

## 10. Limitations & Future Improvements
- **Limitations:** Synthetic data models 3 core departments from the IBM HR dataset; MySQL stored procedures require MySQL 8+ (SQLite fallback uses Python-side SCD2/ETL logic).
- **Future Improvements:** Add incremental CDC (Change Data Capture) streaming with Debezium/Kafka, integrate ML-based attrition risk scoring directly into the Streamlit dashboard, and add role-based authentication (RBAC) for HR vs. Executive views.
