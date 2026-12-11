"""Tests for date-window bandwidth calculation, sequential booking, and multi-project peak clashes."""

from __future__ import annotations

import logging
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config.settings import AppConfig, DatabaseConfig, get_settings
from scripts.initialize_database import initialize_database
from src.database.db_manager import DatabaseConnection
from src.entities.employee import Employee
from src.entities.project import Project, ProjectAssignment
from src.etl.dimension_loader import DimensionLoader
from src.etl.etl_pipeline import ETLPipeline
from src.managers.employee_manager import EmployeeManager
from src.managers.project_manager import ProjectManager


def _temp_dir():
    """Create a TemporaryDirectory that cleans up cleanly on Windows even with open file handles."""
    try:
        return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    except TypeError:
        return tempfile.TemporaryDirectory()


def _release_log_handlers(log_path: Path) -> None:
    """Close and detach any logging FileHandler pointing to log_path so Windows releases the file lock."""
    target = str(log_path.resolve())
    for logger_obj in [logging.getLogger(), *logging.Logger.manager.loggerDict.values()]:
        if not isinstance(logger_obj, logging.Logger):
            continue
        for handler in list(logger_obj.handlers):
            if isinstance(handler, logging.FileHandler):
                try:
                    h_path = str(Path(handler.baseFilename).resolve())
                except Exception:
                    h_path = ""
                if h_path == target:
                    handler.close()
                    logger_obj.removeHandler(handler)


def _build_test_env(tmp_dir: Path) -> tuple[EmployeeManager, ProjectManager, Path]:
    DatabaseConnection.reset_instance()
    base = get_settings()
    log_file = tmp_dir / "test.log"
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
        sqlite_path=tmp_dir / "overlap_test.db",
    )
    cfg = AppConfig(
        base_dir=base.base_dir,
        ibm_dataset_path=base.ibm_dataset_path,
        generated_data_dir=base.generated_data_dir,
        processed_data_dir=tmp_dir,
        default_synthetic_employees=100,
        default_random_seed=42,
        etl_batch_size=100,
        log_level="WARNING",
        log_file=log_file,
        db=db_cfg,
    )
    db = DatabaseConnection(cfg)
    initialize_database(db)

    pipe = ETLPipeline(db)
    dept_df = pd.DataFrame(
        [
            {
                "department_id": 1,
                "department_code": "RND",
                "department_name": "Research & Development",
                "cost_center": "CC-100",
                "location": "Bengaluru",
            }
        ]
    )
    proj_df = pd.DataFrame(
        columns=[
            "project_id",
            "project_code",
            "project_name",
            "department_name",
            "project_category",
            "status",
            "start_date",
            "end_date",
            "budget",
        ]
    )
    emp_df = pd.DataFrame(
        columns=[
            "employee_id",
            "first_name",
            "last_name",
            "employee_name",
            "email",
            "gender",
            "age",
            "department",
            "job_role",
            "job_level",
            "salary",
            "hire_date",
            "status",
            "attrition",
        ]
    )
    pipe.load_oltp_from_dataframes(dept_df, proj_df, emp_df)
    DimensionLoader(db).load_dim_department(dept_df)

    emp_mgr = EmployeeManager(db)
    proj_mgr = ProjectManager(db)

    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000010",
            first_name="Aarav",
            last_name="Sharma",
            email="aarav.sharma@enterprise-hr.com",
            gender="Male",
            age=29,
            department="Research & Development",
            job_role="Data Engineer",
            job_level=2,
            salary=95000.0,
            hire_date=date(2023, 1, 10),
        )
    )
    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000011",
            first_name="Diya",
            last_name="Patel",
            email="diya.patel@enterprise-hr.com",
            gender="Female",
            age=32,
            department="Research & Development",
            job_role="ML Engineer",
            job_level=3,
            salary=115000.0,
            hire_date=date(2022, 5, 1),
        )
    )
    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000012",
            first_name="Kabir",
            last_name="Mehta",
            email="kabir.mehta@enterprise-hr.com",
            gender="Male",
            age=35,
            department="Research & Development",
            job_role="Platform Engineer",
            job_level=4,
            salary=130000.0,
            hire_date=date(2021, 7, 1),
        )
    )
    return emp_mgr, proj_mgr, log_file


def test_post_project_allocation_and_overlap_rejection() -> None:
    with _temp_dir() as tmp:
        tmp_path = Path(tmp)
        _, proj_mgr, log_file = _build_test_env(tmp_path)
        try:
            p_a = proj_mgr.create_project(
                Project("PRJ-A", "Project A", "Research & Development", "DE", date(2026, 1, 15), end_date=date(2026, 2, 15))
            )
            p_b = proj_mgr.create_project(
                Project("PRJ-B", "Project B", "Research & Development", "DE", date(2026, 2, 1), end_date=date(2026, 3, 20))
            )

            proj_mgr.assign_employee(
                ProjectAssignment("EMP-000010", p_a, 100.0, date(2026, 1, 15), end_date=date(2026, 2, 15))
            )

            bw_overlap = proj_mgr.get_employee_bandwidth("EMP-000010", date(2026, 2, 1), date(2026, 3, 15))
            assert bw_overlap is not None
            assert bw_overlap["allocated_pct"] == 100.0
            assert bw_overlap["available_pct"] == 0.0

            try:
                proj_mgr.assign_employee(
                    ProjectAssignment("EMP-000010", p_b, 50.0, date(2026, 2, 1), end_date=date(2026, 3, 15))
                )
                raise AssertionError("Expected ValueError for overlapping 100% assignment")
            except ValueError as exc:
                assert "Over-allocation prevented" in str(exc)
                assert "PRJ-A" in str(exc)

            bw_after = proj_mgr.get_employee_bandwidth("EMP-000010", date(2026, 2, 16), date(2026, 3, 15))
            assert bw_after is not None
            assert bw_after["allocated_pct"] == 0.0
            assert bw_after["available_pct"] == 100.0

            aid = proj_mgr.assign_employee(
                ProjectAssignment("EMP-000010", p_b, 80.0, date(2026, 2, 16), end_date=date(2026, 3, 15))
            )
            assert aid > 0
        finally:
            _release_log_handlers(log_file)


def test_sequential_non_overlapping_projects_do_not_double_count() -> None:
    with _temp_dir() as tmp:
        tmp_path = Path(tmp)
        _, proj_mgr, log_file = _build_test_env(tmp_path)
        try:
            p1 = proj_mgr.create_project(
                Project("PRJ-S1", "Seq 1", "Research & Development", "ML", date(2026, 1, 1), end_date=date(2026, 1, 31))
            )
            p2 = proj_mgr.create_project(
                Project("PRJ-S2", "Seq 2", "Research & Development", "ML", date(2026, 2, 1), end_date=date(2026, 2, 28))
            )
            p3 = proj_mgr.create_project(
                Project("PRJ-S3", "Seq 3", "Research & Development", "ML", date(2026, 1, 15), end_date=date(2026, 2, 15))
            )

            proj_mgr.assign_employee(
                ProjectAssignment("EMP-000011", p1, 60.0, date(2026, 1, 1), end_date=date(2026, 1, 31))
            )
            proj_mgr.assign_employee(
                ProjectAssignment("EMP-000011", p2, 60.0, date(2026, 2, 1), end_date=date(2026, 2, 28))
            )

            bw = proj_mgr.get_employee_bandwidth("EMP-000011", date(2026, 1, 15), date(2026, 2, 15))
            assert bw is not None
            assert bw["allocated_pct"] == 60.0
            assert bw["available_pct"] == 40.0
            assert len(bw["clashing_projects"]) == 2

            aid = proj_mgr.assign_employee(
                ProjectAssignment("EMP-000011", p3, 40.0, date(2026, 1, 15), end_date=date(2026, 2, 15))
            )
            assert aid > 0
        finally:
            _release_log_handlers(log_file)


def test_multi_project_peak_spike_and_completed_project_release() -> None:
    with _temp_dir() as tmp:
        tmp_path = Path(tmp)
        _, proj_mgr, log_file = _build_test_env(tmp_path)
        try:
            pk1 = proj_mgr.create_project(
                Project("PRJ-K1", "Spike 1", "Research & Development", "Plat", date(2026, 1, 1), end_date=date(2026, 2, 10))
            )
            pk2 = proj_mgr.create_project(
                Project("PRJ-K2", "Spike 2", "Research & Development", "Plat", date(2026, 2, 1), end_date=date(2026, 2, 28))
            )
            pk3 = proj_mgr.create_project(
                Project("PRJ-K3", "Spike 3", "Research & Development", "Plat", date(2026, 1, 15), end_date=date(2026, 2, 15))
            )

            proj_mgr.assign_employee(
                ProjectAssignment("EMP-000012", pk1, 60.0, date(2026, 1, 1), end_date=date(2026, 2, 10))
            )
            proj_mgr.assign_employee(
                ProjectAssignment("EMP-000012", pk2, 30.0, date(2026, 2, 1), end_date=date(2026, 2, 28))
            )

            bw = proj_mgr.get_employee_bandwidth("EMP-000012", date(2026, 1, 15), date(2026, 2, 15))
            assert bw is not None
            assert bw["allocated_pct"] == 90.0
            assert bw["available_pct"] == 10.0
            assert bw["peak_date"] == "2026-02-01"
            assert len(bw["peak_clashing_projects"]) == 2

            try:
                proj_mgr.assign_employee(
                    ProjectAssignment("EMP-000012", pk3, 20.0, date(2026, 1, 15), end_date=date(2026, 2, 15))
                )
                raise AssertionError("Expected ValueError for 90% + 20% spike")
            except ValueError as exc:
                assert "90.0%" in str(exc)
                assert "PRJ-K1" in str(exc)
                assert "PRJ-K2" in str(exc)

            proj_mgr.assign_employee(
                ProjectAssignment("EMP-000012", pk3, 10.0, date(2026, 1, 15), end_date=date(2026, 2, 15))
            )

            proj_mgr.update_project_status(pk1, "Completed")
            bw_post_complete = proj_mgr.get_employee_bandwidth("EMP-000012", date(2026, 1, 15), date(2026, 2, 15))
            assert bw_post_complete is not None
            assert bw_post_complete["allocated_pct"] == 40.0
            assert bw_post_complete["available_pct"] == 60.0
        finally:
            _release_log_handlers(log_file)
