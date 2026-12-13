"""Integration tests for Singleton DatabaseConnection and Manager business rules."""

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from config.settings import AppConfig, DatabaseConfig, get_settings
from scripts.initialize_database import initialize_database
from src.database.db_manager import DatabaseConnection
from src.entities.employee import Employee
from src.entities.project import Project, ProjectAssignment
from src.entities.review import PerformanceReview
from src.etl.dimension_loader import DimensionLoader
from src.etl.etl_pipeline import ETLPipeline
from src.managers.analytics_manager import AnalyticsManager
from src.managers.employee_manager import EmployeeManager
from src.managers.project_manager import ProjectManager
from src.managers.review_manager import ReviewManager


@pytest.fixture()
def seeded_db(tmp_path: Path) -> DatabaseConnection:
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
        sqlite_path=tmp_path / "test_mgrs.db",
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

    pipe = ETLPipeline(db)
    dept_df = pd.DataFrame(
        [{"department_id": 1, "department_code": "RND", "department_name": "Research & Development", "cost_center": "CC-100", "location": "Bengaluru"}]
    )
    proj_df = pd.DataFrame(columns=["project_id", "project_code", "project_name", "department_name", "project_category", "status", "start_date", "end_date", "budget"])
    emp_df = pd.DataFrame(columns=["employee_id", "first_name", "last_name", "employee_name", "email", "gender", "age", "department", "job_role", "job_level", "salary", "hire_date", "status", "attrition"])
    pipe.load_oltp_from_dataframes(dept_df, proj_df, emp_df)
    DimensionLoader(db).load_dim_department(dept_df)
    yield db
    DatabaseConnection.reset_instance()


def test_singleton_database_connection(seeded_db: DatabaseConnection) -> None:
    db2 = DatabaseConnection()
    assert seeded_db is db2


def test_project_over_allocation_and_duplicate_review_prevention(seeded_db: DatabaseConnection) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    rev_mgr = ReviewManager(seeded_db)

    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000050",
            first_name="Neha",
            last_name="Verma",
            email="neha.verma@enterprise-hr.com",
            gender="Female",
            age=31,
            department="Research & Development",
            job_role="Research Scientist",
            job_level=3,
            salary=110000.0,
            hire_date=date(2022, 3, 1),
        )
    )

    p1 = proj_mgr.create_project(
        Project("PRJ-101", "Alpha", "Research & Development", "ML", date(2025, 1, 1))
    )
    p2 = proj_mgr.create_project(
        Project("PRJ-102", "Beta", "Research & Development", "Data", date(2025, 1, 1))
    )

    proj_mgr.assign_employee(ProjectAssignment("EMP-000050", p1, 60.0, date(2025, 2, 1)))
    with pytest.raises(ValueError, match="Over-allocation prevented"):
        proj_mgr.assign_employee(ProjectAssignment("EMP-000050", p2, 50.0, date(2025, 2, 1)))

    rev_mgr.submit_review(
        PerformanceReview("EMP-000050", p1, date(2025, 12, 15), "2025-H2", 4.4, 5, 91.0)
    )
    with pytest.raises(ValueError, match="Duplicate review rejected"):
        rev_mgr.submit_review(
            PerformanceReview("EMP-000050", p1, date(2025, 12, 20), "2025-H2", 4.6, 5, 93.0)
        )


def test_same_name_projects_cannot_overlap_in_same_department(seeded_db: DatabaseConnection) -> None:
    proj_mgr = ProjectManager(seeded_db)
    project_name = "Global Onboarding Automation Phase 2"
    department = "Research & Development"

    original_id = proj_mgr.create_project(
        Project(
            "PRJ-OVERLAP-1",
            project_name,
            department,
            "Operations",
            date(2024, 3, 15),
            end_date=date(2025, 2, 7),
        )
    )

    with pytest.raises(ValueError, match=f"overlaps dates with existing project #{original_id}"):
        proj_mgr.create_project(
            Project(
                "PRJ-OVERLAP-2",
                project_name,
                department,
                "Operations",
                date(2024, 12, 5),
                end_date=date(2025, 1, 17),
            )
        )

    after_original_id = proj_mgr.create_project(
        Project(
            "PRJ-OVERLAP-3",
            project_name,
            department,
            "Operations",
            date(2025, 2, 8),
            end_date=date(2025, 3, 1),
        )
    )
    proj_mgr.update_project(
        Project(
            "PRJ-OVERLAP-3",
            project_name,
            department,
            "Operations",
            date(2025, 2, 8),
            end_date=date(2025, 3, 1),
            project_id=after_original_id,
        )
    )

    with pytest.raises(ValueError, match=f"overlaps dates with existing project #{original_id}"):
        proj_mgr.update_project(
            Project(
                "PRJ-OVERLAP-3",
                project_name,
                department,
                "Operations",
                date(2025, 1, 15),
                end_date=date(2025, 2, 20),
                project_id=after_original_id,
            )
        )


def test_non_active_employees_cannot_be_assigned_or_reviewed(seeded_db: DatabaseConnection) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    rev_mgr = ReviewManager(seeded_db)

    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000080",
            first_name="Asha",
            last_name="Rao",
            email="asha.rao@enterprise-hr.com",
            gender="Female",
            age=30,
            department="Research & Development",
            job_role="Research Scientist",
            job_level=2,
            salary=90000.0,
            hire_date=date(2023, 1, 1),
        )
    )
    project_id = proj_mgr.create_project(
        Project(
            "PRJ-080",
            "Active Employee Status Test",
            "Research & Development",
            "Data",
            date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
    )
    proj_mgr.assign_employee(
        ProjectAssignment("EMP-000080", project_id, 50.0, date(2026, 1, 15))
    )
    review = PerformanceReview(
        "EMP-000080", project_id, date(2026, 6, 15), "2026-H1", 4.0, 4, 85.0
    )
    rev_mgr.submit_review(review)

    with pytest.raises(ValueError, match="Invalid employee status 'On Leave'"):
        emp_mgr.update_employee_with_scd2(
            employee_id="EMP-000080",
            status="On Leave",
            effective_date=date(2026, 7, 1),
        )

    emp_mgr.update_employee_with_scd2(
        employee_id="EMP-000080",
        status="Terminated",
        effective_date=date(2026, 7, 1),
    )
    assignment_row = seeded_db.execute_query(
        "SELECT is_active, end_date FROM EmployeeAssignments WHERE employee_id = %s",
        ("EMP-000080",),
    )[0]
    assert int(assignment_row["is_active"]) == 0
    assert str(assignment_row["end_date"])[:10] == "2026-07-01"
    project_row = {p["project_id"]: p for p in proj_mgr.list_projects()}[project_id]
    assert int(project_row["active_members"]) == 0
    bandwidth = proj_mgr.get_employee_bandwidth(
        "EMP-000080", window_start=date(2026, 7, 2)
    )
    assert bandwidth is not None
    assert float(bandwidth["allocated_pct"]) == 0.0

    with pytest.raises(ValueError, match="status 'Active'"):
        proj_mgr.assign_employee(
            ProjectAssignment("EMP-000080", project_id, 25.0, date(2026, 8, 1))
        )
    with pytest.raises(ValueError, match="status 'Active'"):
        rev_mgr.submit_review(
            PerformanceReview("EMP-000080", project_id, date(2026, 8, 1), "2026-H2", 4.2, 4, 88.0)
        )

    review.performance_score = 4.5
    with pytest.raises(ValueError, match="status 'Active'"):
        rev_mgr.update_review(review)

    emp_mgr.update_employee_with_scd2(
        employee_id="EMP-000080",
        status="Active",
        effective_date=date(2026, 8, 1),
    )
    assignment_row = seeded_db.execute_query(
        "SELECT is_active FROM EmployeeAssignments WHERE employee_id = %s",
        ("EMP-000080",),
    )[0]
    assert int(assignment_row["is_active"]) == 0


def test_etl_maps_legacy_on_leave_status_to_active(seeded_db: DatabaseConnection) -> None:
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
            "project_id", "project_code", "project_name", "department_name",
            "project_category", "status", "start_date", "end_date", "budget",
        ]
    )
    emp_df = pd.DataFrame(
        [
            {
                "employee_id": "EMP-000081",
                "first_name": "Dev",
                "last_name": "Shah",
                "employee_name": "Dev Shah",
                "email": "dev.shah@enterprise-hr.com",
                "gender": "Male",
                "age": 32,
                "department": "Research & Development",
                "job_role": "Research Scientist",
                "job_level": 2,
                "salary": 90000.0,
                "hire_date": "2023-01-01",
                "status": "On Leave",
                "attrition": "No",
            }
        ]
    )

    inserted = ETLPipeline(seeded_db).load_oltp_from_dataframes(dept_df, proj_df, emp_df)

    assert inserted == 1
    assert EmployeeManager(seeded_db).get_employee("EMP-000081")["status"] == "Active"


def test_assignment_start_must_be_after_employee_hire_date(seeded_db: DatabaseConnection) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000082",
            first_name="Mira",
            last_name="Patel",
            email="mira.patel@enterprise-hr.com",
            gender="Female",
            age=29,
            department="Research & Development",
            job_role="Research Scientist",
            job_level=2,
            salary=90000.0,
            hire_date=date(2026, 6, 15),
        )
    )
    project_id = proj_mgr.create_project(
        Project(
            "PRJ-082",
            "Hire Date Guard Test",
            "Research & Development",
            "Data",
            date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
    )

    for invalid_start in (date(2026, 6, 14), date(2026, 6, 15)):
        with pytest.raises(ValueError, match="must be after Employee Hire Date"):
            proj_mgr.assign_employee(
                ProjectAssignment("EMP-000082", project_id, 50.0, invalid_start)
            )

    assignment_id = proj_mgr.assign_employee(
        ProjectAssignment("EMP-000082", project_id, 50.0, date(2026, 6, 16))
    )
    assert assignment_id > 0


def test_review_edit_updates_warehouse_and_department_rank(seeded_db: DatabaseConnection) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    rev_mgr = ReviewManager(seeded_db)

    for employee_id, first_name in [("EMP-000051", "Neha"), ("EMP-000052", "Arun")]:
        emp_mgr.create_employee(
            Employee(
                employee_id=employee_id,
                first_name=first_name,
                last_name="Verma",
                email=f"{employee_id.lower()}@enterprise-hr.com",
                gender="Female",
                age=31,
                department="Research & Development",
                job_role="Research Scientist",
                job_level=3,
                salary=110000.0,
                hire_date=date(2022, 3, 1),
            )
        )

    project_id = proj_mgr.create_project(
        Project("PRJ-103", "Gamma", "Research & Development", "ML", date(2025, 1, 1))
    )
    proj_mgr.assign_employee(ProjectAssignment("EMP-000051", project_id, 50.0, date(2025, 1, 15)))
    proj_mgr.assign_employee(ProjectAssignment("EMP-000052", project_id, 50.0, date(2025, 1, 15)))
    first_review = PerformanceReview(
        "EMP-000051", project_id, date(2025, 12, 15), "2025-H2", 4.8, 5, 90.0
    )
    rev_mgr.submit_review(first_review)
    rev_mgr.submit_review(
        PerformanceReview("EMP-000052", project_id, date(2025, 12, 15), "2025-H2", 4.0, 4, 80.0)
    )

    first_review.performance_score = 3.2
    first_review.rating = 3
    rev_mgr.update_review(first_review)

    ranked = AnalyticsManager(seeded_db).get_top_performers_by_department(
        department="Research & Development", top_n=5
    )
    rank_by_employee = {row["employee_id"]: int(row["dept_rank"]) for row in ranked}
    score_by_employee = {row["employee_id"]: float(row["avg_score"]) for row in ranked}
    assert rank_by_employee == {"EMP-000052": 1, "EMP-000051": 2}
    assert score_by_employee["EMP-000051"] == 3.2


def test_scd2_employee_update_keeps_historical_reviews_in_top_performers(
    seeded_db: DatabaseConnection,
) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    rev_mgr = ReviewManager(seeded_db)
    today = date.today()
    review_date = today - timedelta(days=10)

    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000090",
            first_name="Sana",
            last_name="Rao",
            email="sana.rao@enterprise-hr.com",
            gender="Female",
            age=30,
            department="Research & Development",
            job_role="Research Scientist",
            job_level=2,
            salary=90000.0,
            hire_date=today - timedelta(days=400),
        )
    )
    project_id = proj_mgr.create_project(
        Project(
            "PRJ-090",
            "SCD Analytics Check",
            "Research & Development",
            "Data",
            today - timedelta(days=100),
        )
    )
    proj_mgr.assign_employee(
        ProjectAssignment("EMP-000090", project_id, 50.0, today - timedelta(days=90))
    )
    rev_mgr.submit_review(
        PerformanceReview(
            "EMP-000090",
            project_id,
            review_date,
            f"{review_date.year}-H2",
            4.7,
            5,
            92.0,
        )
    )

    emp_mgr.update_employee_with_scd2(
        employee_id="EMP-000090",
        salary=95000.0,
        effective_date=review_date - timedelta(days=5),
    )

    ranked = AnalyticsManager(seeded_db).get_top_performers_by_department(top_n=5)
    assert any(row["employee_id"] == "EMP-000090" for row in ranked)


def test_dashboard_kpis_count_open_projects_and_current_allocations(
    seeded_db: DatabaseConnection,
) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    today = date.today()
    for employee_id, first_name in [
        ("EMP-000091", "Arun"),
        ("EMP-000092", "Rita"),
        ("EMP-000093", "Maya"),
    ]:
        emp_mgr.create_employee(
            Employee(
                employee_id=employee_id,
                first_name=first_name,
                last_name="Shah",
                email=f"{employee_id.lower()}@enterprise-hr.com",
                gender="Female",
                age=30,
                department="Research & Development",
                job_role="Research Scientist",
                job_level=2,
                salary=90000.0,
                hire_date=today - timedelta(days=400),
            )
        )

    projects = [
        Project("PRJ-091", "Active", "Research & Development", "Data", today - timedelta(days=30)),
        Project(
            "PRJ-092",
            "Planned",
            "Research & Development",
            "Data",
            today + timedelta(days=10),
            status="Planned",
            end_date=today + timedelta(days=40),
        ),
        Project(
            "PRJ-093",
            "Completed",
            "Research & Development",
            "Data",
            today - timedelta(days=30),
            status="Completed",
            end_date=today - timedelta(days=1),
        ),
        Project(
            "PRJ-094",
            "On Hold",
            "Research & Development",
            "Data",
            today - timedelta(days=30),
            status="On Hold",
        ),
        Project(
            "PRJ-095",
            "Cancelled",
            "Research & Development",
            "Data",
            today - timedelta(days=30),
            status="Cancelled",
        ),
    ]
    project_ids = [proj_mgr.create_project(project) for project in projects]
    proj_mgr.assign_employee(
        ProjectAssignment("EMP-000091", project_ids[0], 50.0, today - timedelta(days=10), today + timedelta(days=10))
    )
    proj_mgr.assign_employee(
        ProjectAssignment("EMP-000092", project_ids[1], 100.0, today + timedelta(days=10), today + timedelta(days=40))
    )
    proj_mgr.assign_employee(
        ProjectAssignment(
            "EMP-000093",
            project_ids[0],
            100.0,
            today - timedelta(days=30),
            today - timedelta(days=1),
        )
    )

    kpis = AnalyticsManager(seeded_db).get_executive_kpis()
    assert kpis["num_projects"] == 2
    assert kpis["avg_allocation_pct"] == 50.0


def test_removing_project_assignment_frees_employee_allocation(
    seeded_db: DatabaseConnection,
) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    today = date.today()
    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000096",
            first_name="Asha",
            last_name="Rao",
            email="asha.rao@enterprise-hr.com",
            gender="Female",
            age=30,
            department="Research & Development",
            job_role="Research Scientist",
            job_level=2,
            salary=90000.0,
            hire_date=today - timedelta(days=30),
        )
    )
    first_project_id = proj_mgr.create_project(
        Project("PRJ-096", "First Project", "Research & Development", "Data", today)
    )
    second_project_id = proj_mgr.create_project(
        Project("PRJ-097", "Second Project", "Research & Development", "Data", today)
    )
    assignment_id = proj_mgr.assign_employee(
        ProjectAssignment("EMP-000096", first_project_id, 100.0, today)
    )

    proj_mgr.deactivate_assignment(assignment_id)

    removed_assignment = next(
        row for row in proj_mgr.get_project_team(first_project_id) if row["assignment_id"] == assignment_id
    )
    assert int(removed_assignment["is_active"]) == 0
    assert removed_assignment["end_date"] == today.isoformat()

    replacement_assignment_id = proj_mgr.assign_employee(
        ProjectAssignment("EMP-000096", second_project_id, 100.0, today)
    )
    assert replacement_assignment_id > 0


def test_project_edit_date_validation_and_employee_project_filtering(seeded_db: DatabaseConnection) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    rev_mgr = ReviewManager(seeded_db)

    for eid, fname in [("EMP-000060", "Riya"), ("EMP-000061", "Kabir"), ("EMP-000062", "Meera")]:
        emp_mgr.create_employee(
            Employee(
                employee_id=eid,
                first_name=fname,
                last_name="Singh",
                email=f"{eid.lower()}@enterprise-hr.com",
                gender="Female",
                age=28,
                department="Research & Development",
                job_role="Research Scientist",
                job_level=2,
                salary=95000.0,
                hire_date=date(2023, 1, 1),
            )
        )

    p1 = proj_mgr.create_project(
        Project("PRJ-201", "Cloud DW", "Research & Development", "Data", date(2025, 1, 1), end_date=date(2025, 6, 30))
    )
    p2 = proj_mgr.create_project(
        Project("PRJ-202", "AI Engine", "Research & Development", "ML", date(2025, 2, 1), end_date=date(2025, 8, 31))
    )

    # Editing a project with invalid dates via backend manager is rejected
    invalid_edit = Project(
        project_id=p1,
        project_code="PRJ-201",
        project_name="Cloud DW",
        department="Research & Development",
        project_category="Data",
        start_date=date(2025, 1, 1),
        end_date=date(2025, 2, 1),
    )
    # Bypass __post_init__ via attribute mutation to verify backend update_project guard
    invalid_edit.end_date = date(2025, 1, 1)
    with pytest.raises(ValueError, match="cannot be the same"):
        proj_mgr.update_project(invalid_edit)

    invalid_edit.end_date = date(2024, 12, 31)
    with pytest.raises(ValueError, match="must be later"):
        proj_mgr.update_project(invalid_edit)

    valid_edit = Project(
        project_id=p1,
        project_code="PRJ-201",
        project_name="Cloud DW v2",
        department="Research & Development",
        project_category="Data",
        start_date=date(2025, 1, 1),
        end_date=date(2025, 9, 30),
    )
    proj_mgr.update_project(valid_edit)
    updated_list = {p["project_id"]: p for p in proj_mgr.list_projects()}
    assert updated_list[p1]["project_name"] == "Cloud DW v2"

    # Assign EMP-000060 -> p1, EMP-000061 -> p2, EMP-000062 -> none
    proj_mgr.assign_employee(ProjectAssignment("EMP-000060", p1, 50.0, date(2025, 1, 15)))
    proj_mgr.assign_employee(ProjectAssignment("EMP-000061", p2, 50.0, date(2025, 2, 15)))

    emp60_projects = proj_mgr.get_employee_assigned_projects("EMP-000060")
    assert [int(p["project_id"]) for p in emp60_projects] == [p1]
    assert proj_mgr.get_employee_assigned_projects("EMP-000062") == []

    # Unrelated project selected through invalid request -> Rejected by backend
    with pytest.raises(ValueError, match="not assigned"):
        rev_mgr.submit_review(
            PerformanceReview("EMP-000060", p2, date(2025, 6, 15), "2025-H1", 4.2, 4, 85.0)
        )

    # Valid employee-project combination -> Accepted
    rid = rev_mgr.submit_review(
        PerformanceReview("EMP-000060", p1, date(2025, 6, 15), "2025-H1", 4.2, 4, 85.0)
    )
    assert rid > 0


def test_future_project_start_requires_planned_or_on_hold(seeded_db: DatabaseConnection) -> None:
    proj_mgr = ProjectManager(seeded_db)
    future_start = date.today() + timedelta(days=1)
    future_end = future_start + timedelta(days=30)

    with pytest.raises(ValueError, match="future start date"):
        proj_mgr.create_project(
            Project(
                "PRJ-FUTURE-ACTIVE",
                "Future Active Project",
                "Research & Development",
                "Data",
                future_start,
                status="Active",
                end_date=future_end,
            )
        )

    project_id = proj_mgr.create_project(
        Project(
            "PRJ-FUTURE-PLANNED",
            "Future Planned Project",
            "Research & Development",
            "Data",
            future_start,
            status="Planned",
            end_date=future_end,
        )
    )
    with pytest.raises(ValueError, match="future start date"):
        proj_mgr.update_project(
            Project(
                project_id=project_id,
                project_code="PRJ-FUTURE-PLANNED",
                project_name="Future Planned Project",
                department="Research & Development",
                project_category="Data",
                start_date=future_start,
                status="Completed",
                end_date=future_end,
            )
        )
    with pytest.raises(ValueError, match="future start date"):
        proj_mgr.update_project_status(project_id, "Completed")

    proj_mgr.update_project_status(project_id, "On Hold")
    updated = {p["project_id"]: p for p in proj_mgr.list_projects()}
    assert updated[project_id]["status"] == "On Hold"


def test_assignment_and_review_project_date_bounds(seeded_db: DatabaseConnection) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    rev_mgr = ReviewManager(seeded_db)

    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000070",
            first_name="Karan",
            last_name="Malhotra",
            email="karan.malhotra@enterprise-hr.com",
            gender="Male",
            age=29,
            department="Research & Development",
            job_role="Research Scientist",
            job_level=2,
            salary=92000.0,
            hire_date=date(2023, 1, 1),
        )
    )

    pid = proj_mgr.create_project(
        Project(
            "PRJ-250",
            "Bounded Project",
            "Research & Development",
            "Data",
            date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
    )

    # Assignment before project start_date -> rejected
    with pytest.raises(ValueError, match="cannot be earlier than Project Start Date"):
        proj_mgr.assign_employee(ProjectAssignment("EMP-000070", pid, 50.0, date(2025, 12, 31)))

    # Assignment after project end_date -> rejected
    with pytest.raises(ValueError, match="cannot be later than Project End Date"):
        proj_mgr.assign_employee(ProjectAssignment("EMP-000070", pid, 50.0, date(2027, 1, 1)))

    # Assignment starting after the project start -> accepted.
    aid = proj_mgr.assign_employee(ProjectAssignment("EMP-000070", pid, 50.0, date(2026, 1, 15)))
    assert aid > 0

    # Reviews must fall within the employee's assignment dates (inclusive).
    with pytest.raises(ValueError, match="not assigned to Project#"):
        rev_mgr.submit_review(
            PerformanceReview("EMP-000070", pid, date(2026, 1, 10), "2026-H1", 4.0, 4, 85.0)
        )

    # Review before project start_date -> rejected
    with pytest.raises(ValueError, match="cannot be earlier than Project Start Date"):
        rev_mgr.submit_review(
            PerformanceReview("EMP-000070", pid, date(2025, 12, 31), "2026-H1", 4.0, 4, 85.0)
        )

    # A review on the assignment's inclusive end date is accepted.
    rev = PerformanceReview("EMP-000070", pid, date(2026, 12, 31), "2026-H2", 4.3, 4, 88.0)
    rid = rev_mgr.submit_review(rev)
    assert rid > 0

    # A review after the assignment ends is rejected, even though the employee-project link exists.
    with pytest.raises(ValueError, match="not assigned to Project#"):
        rev_mgr.submit_review(
            PerformanceReview("EMP-000070", pid, date(2027, 1, 1), "2027-H1", 4.3, 4, 88.0)
        )

    # Review period must match the review date's half-year.
    with pytest.raises(ValueError, match="does not fall within Review Period"):
        rev_mgr.submit_review(
            PerformanceReview("EMP-000070", pid, date(2026, 12, 13), "2025-H2", 4.0, 4, 85.0)
        )

    # Review edits still reject dates before the project starts.
    rev.review_date = date(2025, 12, 31)
    with pytest.raises(ValueError, match="cannot be earlier than Project Start Date"):
        rev_mgr.update_review(rev)

    # Review edits can move into another half-year within the assignment and update the warehouse key.
    rev.review_date = date(2026, 7, 5)
    rev.review_period = "2026-H2"
    assert rev_mgr.update_review(rev) == rid
    fact = seeded_db.execute_query(
        "SELECT business_review_key FROM Fact_PerformanceReviews WHERE source_review_id = %s",
        (rid,),
    )
    assert fact[0]["business_review_key"] == f"EMP-000070|{pid}|2026-H2"


def test_auto_generated_employee_id_onboarding_and_compatibility(seeded_db: DatabaseConnection) -> None:
    emp_mgr = EmployeeManager(seeded_db)
    proj_mgr = ProjectManager(seeded_db)
    rev_mgr = ReviewManager(seeded_db)

    # 1. Existing employee preserved
    emp_mgr.create_employee(
        Employee(
            employee_id="EMP-000100",
            first_name="Existing",
            last_name="Staff",
            email="existing.staff@enterprise-hr.com",
            gender="Female",
            age=35,
            department="Research & Development",
            job_role="Research Scientist",
            job_level=4,
            salary=130000.0,
            hire_date=date(2020, 1, 10),
        )
    )

    # 2. Auto-generated IDs start above max existing suffix (EMP-000101, EMP-000102)
    e1 = Employee(
        first_name="Ananya",
        last_name="Rao",
        email="ananya.rao@enterprise-hr.com",
        gender="Female",
        age=28,
        department="Research & Development",
        job_role="Research Scientist",
        job_level=2,
        salary=90000.0,
        hire_date=date(2025, 1, 15),
    )
    e2 = Employee(
        first_name="Vikram",
        last_name="Joshi",
        email="vikram.joshi@enterprise-hr.com",
        gender="Male",
        age=30,
        department="Research & Development",
        job_role="Research Scientist",
        job_level=3,
        salary=105000.0,
        hire_date=date(2025, 2, 1),
    )

    id1 = emp_mgr.create_employee(e1)
    id2 = emp_mgr.create_employee(e2)
    assert id1 == "EMP-000101"
    assert id2 == "EMP-000102"
    assert e1.employee_id == "EMP-000101"
    assert e2.employee_id == "EMP-000102"

    # Existing employee record remains untouched
    existing = emp_mgr.get_employee("EMP-000100")
    assert existing is not None
    assert existing["employee_name"] == "Existing Staff"

    # 3. Transaction rollback on duplicate email failure
    dup_emp = Employee(
        first_name="Duplicate",
        last_name="Email",
        email="ananya.rao@enterprise-hr.com",
        gender="Female",
        age=26,
        department="Research & Development",
        job_role="Research Scientist",
        job_level=1,
        salary=70000.0,
        hire_date=date(2025, 3, 1),
    )
    with pytest.raises(Exception):
        emp_mgr.create_employee(dup_emp)
    assert dup_emp.employee_id is None
    assert emp_mgr.count_employees() == 3

    # 4. Downstream compatibility: assignments, reviews, SCD2, and analytics
    pid = proj_mgr.create_project(
        Project("PRJ-301", "Auto ID Validation", "Research & Development", "Data", date(2025, 1, 1))
    )
    proj_mgr.assign_employee(ProjectAssignment(id1, pid, 50.0, date(2025, 2, 1)))
    rev_mgr.submit_review(
        PerformanceReview(id1, pid, date(2025, 12, 15), "2025-H2", 4.7, 5, 92.0)
    )
    ranked = AnalyticsManager(seeded_db).get_top_performers_by_department(
        department="Research & Development", top_n=5
    )
    assert any(r["employee_id"] == id1 for r in ranked)

    changed = emp_mgr.update_employee_with_scd2(
        employee_id=id1,
        salary=98000.0,
        effective_date=date(2025, 7, 1),
        change_reason="Mid-year Promotion",
    )
    assert changed is True
    history = emp_mgr.get_employee_history(id1)
    assert len(history) == 2
    assert [int(h["is_current"]) for h in history] == [0, 1]

    am = AnalyticsManager(seeded_db)
    assert am.get_executive_kpis()["total_employees"] >= 3
    assert len(am.get_yoy_performance_trends()) >= 1
    assert len(am.get_department_performance_comparison()) >= 1
    assert len(am.get_attrition_trends()) >= 1