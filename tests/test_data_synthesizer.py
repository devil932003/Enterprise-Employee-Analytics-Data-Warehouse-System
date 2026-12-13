"""Unit tests for HRDataSynthesizer (uniqueness, reproducibility, and SCD2 non-overlap)."""

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from config.settings import get_settings
from src.etl.data_synthesizer import HRDataSynthesizer, OPEN_ENDED_DATE


def test_synthesizer_reproducibility_and_scd2_integrity(tmp_path: Path) -> None:
    settings = get_settings()
    out1 = tmp_path / "run1"
    out2 = tmp_path / "run2"

    s1 = HRDataSynthesizer(settings.ibm_dataset_path, out1, seed=99, chunk_size=250)
    summary1 = s1.generate_all(num_employees=500)

    s2 = HRDataSynthesizer(settings.ibm_dataset_path, out2, seed=99, chunk_size=250)
    s2.generate_all(num_employees=500)

    assert summary1.employees_count == 500
    emp1 = pd.read_csv(out1 / "employees_current.csv")
    emp2 = pd.read_csv(out2 / "employees_current.csv")

    # Unique business IDs and reproducibility
    assert emp1["employee_id"].nunique() == 500
    assert emp1["employee_id"].equals(emp2["employee_id"])
    assert emp1["salary"].equals(emp2["salary"])

    # SCD Type 2 integrity: exactly 1 current row per employee and zero overlapping intervals
    scd2 = pd.read_csv(out1 / "employee_history_scd2.csv")
    curr_counts = scd2[scd2["is_current"] == True].groupby("employee_id").size()  # noqa: E712
    assert (curr_counts == 1).all()
    assert len(curr_counts) == 500

    for eid, grp in scd2.groupby("employee_id"):
        grp_sorted = grp.sort_values("effective_start_date").reset_index(drop=True)
        for i in range(len(grp_sorted) - 1):
            end_i = date.fromisoformat(str(grp_sorted.loc[i, "effective_end_date"]))
            start_next = date.fromisoformat(str(grp_sorted.loc[i + 1, "effective_start_date"]))
            assert end_i < start_next, f"Overlapping SCD2 dates for {eid}"
        # Active current employees must end at 9999-12-31
        last_row = grp_sorted.iloc[-1]
        assert bool(last_row["is_current"]) is True
        if last_row["status"] == "Active":
            assert last_row["effective_end_date"] == OPEN_ENDED_DATE


def test_synthesizer_constraints_and_input_validation(tmp_path: Path) -> None:
    settings = get_settings()
    out_dir = tmp_path / "validated"

    with pytest.raises(ValueError, match="chunk_size must be positive"):
        HRDataSynthesizer(settings.ibm_dataset_path, out_dir, seed=42, chunk_size=0)

    synth = HRDataSynthesizer(settings.ibm_dataset_path, out_dir, seed=42, chunk_size=250)
    with pytest.raises(ValueError, match="num_employees must be positive"):
        synth.generate_all(num_employees=0)

    synth.generate_all(num_employees=300)
    emp_df = pd.read_csv(out_dir / "employees_current.csv")
    assign_df = pd.read_csv(out_dir / "employee_assignments.csv")
    rev_df = pd.read_csv(out_dir / "performance_reviews.csv")

    assert emp_df["email"].nunique() == 300
    assert (emp_df["salary"] >= 24000.0).all()
    assert (emp_df["salary"] <= 350000.0).all()

    active_allocs = (
        assign_df[assign_df["is_active"] == True]  # noqa: E712
        .groupby("employee_id")["allocation_pct"]
        .sum()
    )
    assert (active_allocs <= 100.0).all()

    assigned_pairs = set(zip(assign_df["employee_id"], assign_df["project_id"]))
    review_pairs = set(zip(rev_df["employee_id"], rev_df["project_id"]))
    assert review_pairs.issubset(assigned_pairs)
