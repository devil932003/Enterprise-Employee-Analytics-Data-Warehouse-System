"""Scalable, vectorized HR data synthesizer built on the IBM HR Analytics dataset."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from faker import Faker

from scripts.download_dataset import validate_ibm_dataset
from src.utils.logger import get_logger

logger = get_logger(__name__)

OPEN_ENDED_DATE = "9999-12-31"

DEPARTMENT_METADATA: List[Dict[str, str]] = [
    {"department_code": "RND", "department_name": "Research & Development", "cost_center": "CC-100", "location": "Bengaluru"},
    {"department_code": "SLS", "department_name": "Sales", "cost_center": "CC-200", "location": "Mumbai"},
    {"department_code": "HRS", "department_name": "Human Resources", "cost_center": "CC-300", "location": "Delhi NCR"},
]

PROJECT_TEMPLATES: List[Tuple[str, str, str, str]] = [
    ("Cloud Data Warehouse Modernization", "Research & Development", "Data Engineering", "Active"),
    ("AI Attrition Prediction Engine", "Research & Development", "Machine Learning", "Active"),
    ("Next-Gen Core Platform", "Research & Development", "Platform", "Active"),
    ("Automated QA & CI/CD Pipeline", "Research & Development", "DevOps", "Completed"),
    ("Customer 360 Telemetry Hub", "Research & Development", "Data Engineering", "Active"),
    ("Zero-Trust Security Hardening", "Research & Development", "Security", "Active"),
    ("Enterprise CRM Expansion", "Sales", "Revenue Ops", "Active"),
    ("APAC Strategic Accounts Drive", "Sales", "Enterprise Sales", "Active"),
    ("Partner Channel Enablement", "Sales", "Channel", "Active"),
    ("Global Pricing Optimization", "Sales", "Sales Analytics", "Completed"),
    ("Digital Lead Scoring Rollout", "Sales", "Growth", "Active"),
    ("Workforce Analytics Portal", "Human Resources", "People Analytics", "Active"),
    ("Global Onboarding Automation", "Human Resources", "Talent Ops", "Active"),
    ("Compensation Benchmarking 2026", "Human Resources", "Total Rewards", "Active"),
    ("Leadership Development Academy", "Human Resources", "Learning & Dev", "Planned"),
]


@dataclass
class SynthesisSummary:
    employees_count: int
    scd2_history_count: int
    departments_count: int
    projects_count: int
    assignments_count: int
    reviews_count: int
    output_dir: Path


class HRDataSynthesizer:
    """Synthesizes 100,000+ realistic HR, project, review, and SCD Type 2 history records."""

    def __init__(
        self,
        ibm_csv_path: Path,
        output_dir: Path,
        seed: int = 42,
        chunk_size: int = 25000,
        reference_date: date = date(2026, 12, 1),
    ) -> None:
        self.ibm_csv_path = Path(ibm_csv_path)
        self.output_dir = Path(output_dir)
        self.seed = seed
        if chunk_size <= 0:
            raise ValueError(f"chunk_size must be positive, got {chunk_size}.")
        self.chunk_size = chunk_size
        self.reference_date = reference_date
        self.rng = np.random.default_rng(seed)
        self.fake = Faker()
        self.fake.seed_instance(seed)

        self.ibm_df = validate_ibm_dataset(self.ibm_csv_path)
        self._prepare_pools()

    def _prepare_pools(self) -> None:
        """Pre-generate Faker name pools for fast vectorized sampling."""
        self.first_names_male = np.array([self.fake.first_name_male() for _ in range(1500)])
        self.first_names_female = np.array([self.fake.first_name_female() for _ in range(1500)])
        self.last_names = np.array([self.fake.last_name() for _ in range(2500)])

        # Build role progression per department for realistic SCD2 promotions
        self.dept_roles: Dict[str, List[str]] = (
            self.ibm_df.groupby("Department")["JobRole"]
            .apply(lambda s: sorted(s.unique().tolist()))
            .to_dict()
        )
        self.all_departments = sorted(self.ibm_df["Department"].unique().tolist())

    def _generate_departments(self) -> pd.DataFrame:
        rows = []
        for idx, meta in enumerate(DEPARTMENT_METADATA, start=1):
            rows.append(
                {
                    "department_id": idx,
                    "department_code": meta["department_code"],
                    "department_name": meta["department_name"],
                    "cost_center": meta["cost_center"],
                    "location": meta["location"],
                }
            )
        return pd.DataFrame(rows)

    def _generate_projects(self, dept_df: pd.DataFrame) -> pd.DataFrame:
        dept_map = dict(zip(dept_df["department_name"], dept_df["department_id"]))
        rows = []
        # Expand templates to 30 realistic enterprise projects
        for i in range(30):
            tpl = PROJECT_TEMPLATES[i % len(PROJECT_TEMPLATES)]
            suffix = "" if i < len(PROJECT_TEMPLATES) else f" Phase {(i // len(PROJECT_TEMPLATES)) + 1}"
            pname = f"{tpl[0]}{suffix}"
            dept_name = tpl[1]
            category = tpl[2]
            status = tpl[3]
            start_offset = int(self.rng.integers(180, 1400))
            start_dt = self.reference_date - timedelta(days=start_offset)
            end_dt = start_dt + timedelta(days=int(self.rng.integers(180, 720)))
            if status == "Completed" and end_dt > self.reference_date:
                end_dt = self.reference_date - timedelta(days=int(self.rng.integers(10, 90)))
            budget = float(np.round(self.rng.uniform(150_000, 2_500_000), 2))
            rows.append(
                {
                    "project_id": i + 1,
                    "project_code": f"PRJ-{i + 1:04d}",
                    "project_name": pname,
                    "department_id": dept_map[dept_name],
                    "department_name": dept_name,
                    "project_category": category,
                    "status": status,
                    "start_date": start_dt.isoformat(),
                    "end_date": end_dt.isoformat(),
                    "budget": budget,
                }
            )
        return pd.DataFrame(rows)

    def _synthesize_employee_chunk(
        self,
        start_idx: int,
        count: int,
        dept_map: Dict[str, int],
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """Vectorized generation of a chunk of current employees and their SCD2 history."""
        sample_indices = self.rng.integers(0, len(self.ibm_df), size=count)
        sampled = self.ibm_df.iloc[sample_indices].reset_index(drop=True)

        emp_nums = np.arange(start_idx, start_idx + count)
        emp_ids = np.array([f"EMP-{n:06d}" for n in emp_nums])

        genders = sampled["Gender"].to_numpy()
        male_mask = genders == "Male"
        first_names = np.where(
            male_mask,
            self.rng.choice(self.first_names_male, size=count),
            self.rng.choice(self.first_names_female, size=count),
        )
        last_names = self.rng.choice(self.last_names, size=count)
        full_names = np.char.add(np.char.add(first_names, " "), last_names)

        # Clean unique enterprise email
        clean_first = pd.Series(first_names).str.lower().str.replace(r"[^a-z]", "", regex=True).to_numpy()
        clean_last = pd.Series(last_names).str.lower().str.replace(r"[^a-z]", "", regex=True).to_numpy()
        emails = np.array([f"{f}.{l}.{n}@enterprise-hr.com" for f, l, n in zip(clean_first, clean_last, emp_nums)])

        # Preserve salary relationship with MonthlyIncome * 12 + +-6% realistic jitter
        base_annual = sampled["MonthlyIncome"].to_numpy(dtype=np.float64) * 12.0
        jitter = self.rng.normal(loc=1.0, scale=0.05, size=count)
        salaries = np.round(np.clip(base_annual * jitter, 24000.0, 350000.0), 2)

        years_at_company = np.clip(sampled["YearsAtCompany"].to_numpy(dtype=np.int32), 0, 35)
        extra_days = self.rng.integers(0, 365, size=count)
        ref_ordinal = self.reference_date.toordinal()
        hire_ordinals = ref_ordinal - (years_at_company * 365 + extra_days)
        hire_dates = np.array([date.fromordinal(int(o)).isoformat() for o in hire_ordinals])

        attrition = sampled["Attrition"].to_numpy()
        # Status aligned with Attrition
        status_choices = np.where(
            attrition == "Yes",
            self.rng.choice(["Resigned", "Terminated"], size=count, p=[0.82, 0.18]),
            np.full(count, "Active"),
        )

        # Termination dates only for exited employees, strictly >= hire_date + 30 days
        term_dates: List[Optional[str]] = []
        for idx in range(count):
            if attrition[idx] == "Yes":
                h_ord = int(hire_ordinals[idx])
                max_span = max(31, ref_ordinal - h_ord)
                t_ord = h_ord + int(self.rng.integers(30, max_span + 1))
                t_ord = min(t_ord, ref_ordinal)
                term_dates.append(date.fromordinal(t_ord).isoformat())
            else:
                term_dates.append(None)

        departments = sampled["Department"].to_numpy()
        department_ids = np.array([dept_map[d] for d in departments])
        job_roles = sampled["JobRole"].to_numpy()
        job_levels = sampled["JobLevel"].to_numpy(dtype=np.int32)
        ages = np.clip(sampled["Age"].to_numpy(dtype=np.int32) + self.rng.integers(-2, 3, size=count), 21, 65)

        current_df = pd.DataFrame(
            {
                "employee_id": emp_ids,
                "first_name": first_names,
                "last_name": last_names,
                "employee_name": full_names,
                "email": emails,
                "gender": genders,
                "age": ages,
                "department_id": department_ids,
                "department": departments,
                "job_role": job_roles,
                "job_level": job_levels,
                "salary": salaries,
                "hire_date": hire_dates,
                "termination_date": term_dates,
                "status": status_choices,
                "attrition": attrition,
                "education_level": sampled["Education"].to_numpy(dtype=np.int32),
                "education_field": sampled["EducationField"].to_numpy(),
                "total_working_years": sampled["TotalWorkingYears"].to_numpy(dtype=np.int32),
                "years_at_company": years_at_company,
                "work_life_balance": sampled["WorkLifeBalance"].to_numpy(dtype=np.int32),
                "job_satisfaction": sampled["JobSatisfaction"].to_numpy(dtype=np.int32),
                "over_time": sampled["OverTime"].to_numpy(),
                "base_performance_rating": sampled["PerformanceRating"].to_numpy(dtype=np.int32),
            }
        )

        # Build SCD Type 2 history for ~25% of employees with tenure >= 2 years
        history_rows: List[Dict[str, object]] = []
        eligible_mask = (years_at_company >= 2) & (self.rng.random(count) < 0.28)
        eligible_indices = np.where(eligible_mask)[0]

        for idx in range(count):
            emp_id = str(emp_ids[idx])
            emp_name = str(full_names[idx])
            curr_dept = str(departments[idx])
            curr_role = str(job_roles[idx])
            curr_level = int(job_levels[idx])
            curr_salary = float(salaries[idx])
            h_ord = int(hire_ordinals[idx])
            t_str = term_dates[idx]
            curr_status = str(status_choices[idx])

            if idx not in eligible_indices:
                history_rows.append(
                    {
                        "employee_id": emp_id,
                        "employee_name": emp_name,
                        "department": curr_dept,
                        "job_role": curr_role,
                        "job_level": curr_level,
                        "salary": curr_salary,
                        "status": curr_status,
                        "effective_start_date": date.fromordinal(h_ord).isoformat(),
                        "effective_end_date": t_str if t_str else OPEN_ENDED_DATE,
                        "is_current": True,
                        "change_reason": "Initial Hire",
                    }
                )
                continue

            # Create 1 or 2 prior historical versions before the current version
            end_limit = date.fromisoformat(t_str).toordinal() if t_str else ref_ordinal
            span = end_limit - h_ord
            if span < 120:
                history_rows.append(
                    {
                        "employee_id": emp_id,
                        "employee_name": emp_name,
                        "department": curr_dept,
                        "job_role": curr_role,
                        "job_level": curr_level,
                        "salary": curr_salary,
                        "status": curr_status,
                        "effective_start_date": date.fromordinal(h_ord).isoformat(),
                        "effective_end_date": t_str if t_str else OPEN_ENDED_DATE,
                        "is_current": True,
                        "change_reason": "Initial Hire",
                    }
                )
                continue

            num_changes = 2 if (span > 700 and self.rng.random() < 0.35) else 1
            split_points = sorted(self.rng.integers(h_ord + 45, end_limit - 30, size=num_changes).tolist())

            # Ensure strictly increasing split points
            valid_splits = []
            prev = h_ord
            for sp in split_points:
                if sp - prev >= 30:
                    valid_splits.append(int(sp))
                    prev = int(sp)

            if not valid_splits:
                history_rows.append(
                    {
                        "employee_id": emp_id,
                        "employee_name": emp_name,
                        "department": curr_dept,
                        "job_role": curr_role,
                        "job_level": curr_level,
                        "salary": curr_salary,
                        "status": curr_status,
                        "effective_start_date": date.fromordinal(h_ord).isoformat(),
                        "effective_end_date": t_str if t_str else OPEN_ENDED_DATE,
                        "is_current": True,
                        "change_reason": "Initial Hire",
                    }
                )
                continue

            # Build backward from current version so current matches OLTP exactly
            versions = []
            prev_dept = curr_dept
            prev_role = curr_role
            prev_level = curr_level
            prev_sal = curr_salary

            # Current version starts at last split + 1 day
            last_split = valid_splits[-1]
            versions.append(
                {
                    "employee_id": emp_id,
                    "employee_name": emp_name,
                    "department": curr_dept,
                    "job_role": curr_role,
                    "job_level": curr_level,
                    "salary": curr_salary,
                    "status": curr_status,
                    "effective_start_date": date.fromordinal(last_split + 1).isoformat(),
                    "effective_end_date": t_str if t_str else OPEN_ENDED_DATE,
                    "is_current": True,
                    "change_reason": "Promotion / Salary Revision",
                }
            )

            # Prior versions
            for v_idx in range(len(valid_splits) - 1, -1, -1):
                v_end = valid_splits[v_idx]
                v_start = h_ord if v_idx == 0 else valid_splits[v_idx - 1] + 1
                prev_sal = round(max(20000.0, prev_sal * float(self.rng.uniform(0.84, 0.93))), 2)
                prev_level = max(1, prev_level - 1)
                if self.rng.random() < 0.30 and len(self.all_departments) > 1:
                    other_depts = [d for d in self.all_departments if d != prev_dept]
                    prev_dept = str(self.rng.choice(other_depts))
                    prev_role = str(self.rng.choice(self.dept_roles[prev_dept]))
                    reason = "Department Transfer"
                else:
                    roles_in_dept = self.dept_roles.get(prev_dept, [prev_role])
                    prev_role = str(self.rng.choice(roles_in_dept))
                    reason = "Initial Hire" if v_idx == 0 else "Role & Compensation Update"

                versions.append(
                    {
                        "employee_id": emp_id,
                        "employee_name": emp_name,
                        "department": prev_dept,
                        "job_role": prev_role,
                        "job_level": prev_level,
                        "salary": prev_sal,
                        "status": "Active",
                        "effective_start_date": date.fromordinal(v_start).isoformat(),
                        "effective_end_date": date.fromordinal(v_end).isoformat(),
                        "is_current": False,
                        "change_reason": reason,
                    }
                )

            versions.reverse()
            history_rows.extend(versions)

        scd2_df = pd.DataFrame(history_rows)
        return current_df, scd2_df

    def _synthesize_assignments_and_reviews(
        self,
        emp_df: pd.DataFrame,
        projects_df: pd.DataFrame,
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """Generate valid many-to-many project assignments and performance reviews for a chunk."""
        n = len(emp_df)
        dept_to_projects: Dict[int, np.ndarray] = (
            projects_df.groupby("department_id")["project_id"].apply(lambda s: s.to_numpy()).to_dict()
        )
        all_proj_ids = projects_df["project_id"].to_numpy()

        emp_ids = emp_df["employee_id"].to_numpy()
        dept_ids = emp_df["department_id"].to_numpy()
        hire_dates = emp_df["hire_date"].to_numpy()
        base_ratings = emp_df["base_performance_rating"].to_numpy()
        statuses = emp_df["status"].to_numpy()

        assign_rows: List[Dict[str, object]] = []
        review_rows: List[Dict[str, object]] = []

        review_periods = [
            ("2024-H1", date(2024, 6, 15)),
            ("2024-H2", date(2024, 12, 15)),
            ("2025-H1", date(2025, 6, 15)),
            ("2025-H2", date(2025, 12, 15)),
            ("2026-H1", date(2026, 6, 15)),
        ]

        for i in range(n):
            eid = str(emp_ids[i])
            did = int(dept_ids[i])
            h_date = date.fromisoformat(str(hire_dates[i]))
            proj_pool = dept_to_projects.get(did, all_proj_ids)

            # Assign 1 or 2 projects with total allocation <= 100%
            num_proj = 2 if (len(proj_pool) >= 2 and self.rng.random() < 0.45) else 1
            chosen_projs = self.rng.choice(proj_pool, size=num_proj, replace=False)

            if num_proj == 1:
                allocs = [int(self.rng.choice([50, 75, 100]))]
            else:
                first_alloc = int(self.rng.choice([40, 50, 60]))
                allocs = [first_alloc, 100 - first_alloc]

            primary_proj = int(chosen_projs[0])
            for p_id, alloc in zip(chosen_projs, allocs):
                a_start = max(h_date, date(2023, 1, 1))
                if a_start > self.reference_date:
                    a_start = self.reference_date - timedelta(days=30)
                a_end = None if statuses[i] == "Active" else self.reference_date.isoformat()
                assign_rows.append(
                    {
                        "employee_id": eid,
                        "project_id": int(p_id),
                        "allocation_pct": float(alloc),
                        "start_date": a_start.isoformat(),
                        "end_date": a_end,
                        "role_on_project": "Contributor" if alloc <= 50 else "Lead Engineer",
                        "is_active": statuses[i] == "Active",
                    }
                )

            # Generate 1-3 historical performance reviews per employee after hire_date
            base_r = int(base_ratings[i])  # IBM dataset has 3 or 4
            for period_label, rev_dt in review_periods:
                if rev_dt <= h_date + timedelta(days=60):
                    continue
                if self.rng.random() > 0.65:
                    continue
                score = float(np.clip(base_r + self.rng.normal(0.15, 0.55), 1.5, 5.0))
                score = round(score, 2)
                rating = int(np.clip(round(score), 1, 5))
                prod_idx = round(float(np.clip(score * 18.5 + self.rng.normal(0, 4.0), 40.0, 100.0)), 2)
                review_rows.append(
                    {
                        "employee_id": eid,
                        "project_id": primary_proj,
                        "review_date": rev_dt.isoformat(),
                        "review_period": period_label,
                        "performance_score": score,
                        "rating": rating,
                        "productivity_index": prod_idx,
                        "reviewer_comments": f"Review for {period_label}: rating {rating}/5.",
                    }
                )

        return pd.DataFrame(assign_rows), pd.DataFrame(review_rows)

    def generate_all(self, num_employees: int = 100_000) -> SynthesisSummary:
        """Generate all staging CSVs in memory-bounded chunks."""
        if num_employees <= 0:
            raise ValueError(f"num_employees must be positive, got {num_employees}.")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Starting data synthesis for %d employees (seed=%d)...", num_employees, self.seed)

        dept_df = self._generate_departments()
        dept_path = self.output_dir / "departments.csv"
        dept_df.to_csv(dept_path, index=False)

        projects_df = self._generate_projects(dept_df)
        projects_path = self.output_dir / "projects.csv"
        projects_df.to_csv(projects_path, index=False)

        dept_map = dict(zip(dept_df["department_name"], dept_df["department_id"]))

        emp_path = self.output_dir / "employees_current.csv"
        scd2_path = self.output_dir / "employee_history_scd2.csv"
        assign_path = self.output_dir / "employee_assignments.csv"
        review_path = self.output_dir / "performance_reviews.csv"

        for p in (emp_path, scd2_path, assign_path, review_path):
            if p.exists():
                p.unlink()

        total_emp = 0
        total_scd2 = 0
        total_assign = 0
        total_reviews = 0

        first_chunk = True
        for offset in range(0, num_employees, self.chunk_size):
            batch_n = min(self.chunk_size, num_employees - offset)
            emp_chunk, scd2_chunk = self._synthesize_employee_chunk(offset + 1, batch_n, dept_map)
            assign_chunk, review_chunk = self._synthesize_assignments_and_reviews(emp_chunk, projects_df)

            mode = "w" if first_chunk else "a"
            header = first_chunk

            emp_chunk.to_csv(emp_path, mode=mode, header=header, index=False)
            scd2_chunk.to_csv(scd2_path, mode=mode, header=header, index=False)
            assign_chunk.to_csv(assign_path, mode=mode, header=header, index=False)
            review_chunk.to_csv(review_path, mode=mode, header=header, index=False)

            total_emp += len(emp_chunk)
            total_scd2 += len(scd2_chunk)
            total_assign += len(assign_chunk)
            total_reviews += len(review_chunk)
            first_chunk = False
            logger.info("Synthesized chunk: %d / %d employees", total_emp, num_employees)

        summary = SynthesisSummary(
            employees_count=total_emp,
            scd2_history_count=total_scd2,
            departments_count=len(dept_df),
            projects_count=len(projects_df),
            assignments_count=total_assign,
            reviews_count=total_reviews,
            output_dir=self.output_dir,
        )
        logger.info("Synthesis complete: %s", summary)
        return summary
