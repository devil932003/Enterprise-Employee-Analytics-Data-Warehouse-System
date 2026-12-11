"""Unit tests for OOP domain entities and validators."""

from datetime import date

import pytest

from src.entities.employee import Employee
from src.entities.project import Project, ProjectAssignment
from src.entities.review import PerformanceReview


def test_employee_creation_and_methods() -> None:
    emp = Employee(
        employee_id="emp-000123",
        first_name="Priya",
        last_name="Sharma",
        email="Priya.Sharma@Enterprise.com",
        gender="Female",
        age=29,
        department="Research & Development",
        job_role="Research Scientist",
        job_level=2,
        salary=90000.0,
        hire_date=date(2023, 5, 1),
    )
    assert emp.employee_id == "EMP-000123"
    assert emp.email == "priya.sharma@enterprise.com"
    assert emp.full_name == "Priya Sharma"
    assert emp.is_active is True

    new_sal = emp.give_raise(10.0)
    assert new_sal == 99000.0
    emp.transfer_department("Sales", "Sales Executive", new_level=3)
    assert emp.department == "Sales"
    assert emp.job_level == 3


def test_employee_optional_id_for_auto_onboarding() -> None:
    emp = Employee(
        first_name="Aarav",
        last_name="Mehta",
        email="aarav.mehta@enterprise-hr.com",
        gender="Male",
        age=27,
        department="Research & Development",
        job_role="Research Scientist",
        job_level=2,
        salary=82000.0,
        hire_date=date(2025, 1, 15),
    )
    assert emp.employee_id is None
    assert "PENDING" in str(emp)


def test_employee_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        Employee(
            employee_id="BAD_ID",
            first_name="A",
            last_name="B",
            email="a@b.com",
            gender="Male",
            age=30,
            department="Sales",
            job_role="Sales Executive",
            job_level=1,
            salary=50000.0,
            hire_date=date(2024, 1, 1),
        )

    with pytest.raises(ValueError):
        Employee(
            employee_id="",
            first_name="A",
            last_name="B",
            email="a@b.com",
            gender="Male",
            age=30,
            department="Sales",
            job_role="Sales Executive",
            job_level=1,
            salary=50000.0,
            hire_date=date(2024, 1, 1),
        )

    with pytest.raises(ValueError):
        Employee(
            employee_id="EMP-000001",
            first_name="A",
            last_name="B",
            email="a@b.com",
            gender="Male",
            age=30,
            department="Sales",
            job_role="Sales Executive",
            job_level=1,
            salary=-100.0,
            hire_date=date(2024, 1, 1),
        )


def test_project_and_assignment_validation() -> None:
    proj = Project(
        project_code="prj-001",
        project_name="DW Migration",
        department="Research & Development",
        project_category="Data Engineering",
        start_date=date(2025, 1, 1),
        budget=500000.0,
    )
    assert proj.project_code == "PRJ-001"
    assert proj.is_open() is True

    with pytest.raises(ValueError):
        ProjectAssignment(
            employee_id="EMP-000001",
            project_id=1,
            allocation_pct=120.0,
            start_date=date(2025, 1, 1),
        )


def test_performance_review_validation() -> None:
    rev = PerformanceReview(
        employee_id="EMP-000001",
        project_id=1,
        review_date=date(2025, 12, 15),
        review_period="2025-H2",
        performance_score=4.5,
        rating=5,
        productivity_index=92.0,
    )
    assert rev.performance_tier == "Exceeds Expectations"

    with pytest.raises(ValueError):
        PerformanceReview(
            employee_id="EMP-000001",
            project_id=1,
            review_date=date(2025, 12, 15),
            review_period="2025-H2",
            performance_score=5.5,
            rating=5,
        )


def test_project_date_validation() -> None:
    # Start Date == End Date -> Rejected
    with pytest.raises(ValueError, match="cannot be the same"):
        Project(
            project_code="PRJ-200",
            project_name="Same Day Project",
            department="Research & Development",
            project_category="ML",
            start_date=date(2025, 5, 1),
            end_date=date(2025, 5, 1),
        )

    # Start Date > End Date -> Rejected
    with pytest.raises(ValueError, match="must be later"):
        Project(
            project_code="PRJ-201",
            project_name="Inverted Dates Project",
            department="Research & Development",
            project_category="ML",
            start_date=date(2025, 5, 10),
            end_date=date(2025, 5, 1),
        )

    # Start Date < End Date -> Accepted
    valid_proj = Project(
        project_code="PRJ-202",
        project_name="Valid Project",
        department="Research & Development",
        project_category="ML",
        start_date=date(2025, 5, 1),
        end_date=date(2025, 6, 1),
    )
    assert valid_proj.end_date > valid_proj.start_date