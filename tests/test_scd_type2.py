"""Integration tests for SCD Type 2 department and salary changes."""

from datetime import date
from pathlib import Path

import pytest

from config.settings import AppConfig, DatabaseConfig, get_settings
from scripts.initialize_database import initialize_database
from src.database.db_manager import DatabaseConnection
from src.entities.employee import Employee
from src.etl.etl_pipeline import ETLPipeline
from src.managers.employee_manager import EmployeeManager


@pytest.fixture()
def isolated_db(tmp_path: Path) -> DatabaseConnection:
    DatabaseConnection.reset_instance()
    base = get_settings()
    db_cfg = DatabaseConfig(
        backend="sqlite",
        host="localhost",
        port=3306,
        user="root",
        password="",
        oltp_db="oltp",
        staging_db="stg",
        dw_db="dw",
        pool_size=2,
        sqlite_path=tmp_path / "test_scd2.db",
    )
    cfg = AppConfig(
        base_dir=base.base_dir,
        ibm_dataset_path=base.ibm_dataset_path,
        generated_data_dir=base.generated_data_dir,
        processed_data_dir=tmp_path,
        default_synthetic_employees=100,
        default_random_seed=42,
        etl_batch_size=100,
        log_level="WARNING",
        log_file=tmp_path / "test.log",
        db=db_cfg,
    )
    db = DatabaseConnection(cfg)
    initialize_database(db)

    # Seed lookup tables
    import pandas as pd

    pipe = ETLPipeline(db)
    dept_df = pd.DataFrame(
        [
            {"department_id": 1, "department_code": "RND", "department_name": "Research & Development", "cost_center": "CC-100", "location": "Bengaluru"},
            {"department_id": 2, "department_code": "SLS", "department_name": "Sales", "cost_center": "CC-200", "location": "Mumbai"},
        ]
    )
    proj_df = pd.DataFrame(columns=["project_id", "project_code", "project_name", "department_name", "project_category", "status", "start_date", "end_date", "budget"])
    emp_df = pd.DataFrame(columns=["employee_id", "first_name", "last_name", "employee_name", "email", "gender", "age", "department", "job_role", "job_level", "salary", "hire_date", "status", "attrition"])
    pipe.load_oltp_from_dataframes(dept_df, proj_df, emp_df)
    yield db
    DatabaseConnection.reset_instance()


def test_scd2_department_and_salary_history(isolated_db: DatabaseConnection) -> None:
    mgr = EmployeeManager(isolated_db)
    emp = Employee(
        employee_id="EMP-000010",
        first_name="Aarav",
        last_name="Patel",
        email="aarav.patel@enterprise-hr.com",
        gender="Male",
        age=28,
        department="Research & Development",
        job_role="Research Scientist",
        job_level=2,
        salary=80000.0,
        hire_date=date(2023, 1, 10),
    )
    mgr.create_employee(emp)

    # 1. Department transfer
    changed_dept = mgr.update_employee_with_scd2(
        employee_id="EMP-000010",
        department="Sales",
        job_role="Sales Executive",
        effective_date=date(2024, 6, 1),
        change_reason="Department Transfer",
    )
    assert changed_dept is True

    # 2. Salary revision
    changed_sal = mgr.update_employee_with_scd2(
        employee_id="EMP-000010",
        salary=95000.0,
        effective_date=date(2025, 4, 1),
        change_reason="Annual Merit Increase",
    )
    assert changed_sal is True

    # 3. Verify 3 non-overlapping SCD2 versions and only 1 current version
    history = mgr.get_employee_history("EMP-000010")
    assert len(history) == 3
    assert [int(h["is_current"]) for h in history] == [0, 0, 1]
    assert history[0]["department"] == "Research & Development"
    assert history[0]["effective_end_date"] == "2024-05-31"
    assert history[1]["department"] == "Sales"
    assert history[1]["effective_start_date"] == "2024-06-01"
    assert history[1]["effective_end_date"] == "2025-03-31"
    assert history[2]["salary"] == 95000.0
    assert history[2]["effective_start_date"] == "2025-04-01"
    assert history[2]["effective_end_date"] == "9999-12-31"

    # OLTP reflects current snapshot
    curr = mgr.get_employee("EMP-000010")
    assert curr is not None
    assert curr["department"] == "Sales"
    assert float(curr["salary"]) == 95000.0
