"""End-to-end integration tests for ETLPipeline idempotency and Star Schema integrity."""

from pathlib import Path

from config.settings import AppConfig, DatabaseConfig, get_settings
from scripts.initialize_database import initialize_database
from scripts.load_staging import load_csv_to_staging
from src.database.db_manager import DatabaseConnection
from src.etl.data_synthesizer import HRDataSynthesizer
from src.etl.etl_pipeline import ETLPipeline


def test_etl_pipeline_end_to_end_and_idempotency(tmp_path: Path) -> None:
    DatabaseConnection.reset_instance()
    base = get_settings()
    csv_dir = tmp_path / "generated"

    synth = HRDataSynthesizer(base.ibm_dataset_path, csv_dir, seed=7, chunk_size=100)
    summary = synth.generate_all(num_employees=200)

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
        sqlite_path=tmp_path / "test_etl.db",
    )
    cfg = AppConfig(
        base_dir=base.base_dir,
        ibm_dataset_path=base.ibm_dataset_path,
        generated_data_dir=csv_dir,
        processed_data_dir=tmp_path,
        default_synthetic_employees=200,
        default_random_seed=7,
        etl_batch_size=100,
        log_level="WARNING",
        log_file=tmp_path / "etl_test.log",
        db=db_cfg,
    )
    db = DatabaseConnection(cfg)
    initialize_database(db)
    load_csv_to_staging(csv_dir, batch_size=100)

    pipeline = ETLPipeline(db)
    res1 = pipeline.run_from_staging(batch_size=100)
    assert res1.employees_oltp_inserted == 200
    assert res1.dim_employee_inserted == summary.scd2_history_count
    assert res1.facts_inserted == summary.reviews_count
    assert res1.facts_rejected == 0

    # Rerun must be 100% idempotent
    res2 = pipeline.run_from_staging(batch_size=100)
    assert res2.employees_oltp_inserted == 0
    assert res2.dim_employee_inserted == 0
    assert res2.facts_inserted == 0
    assert res2.facts_skipped == summary.reviews_count

    csv_result = pipeline.run_from_csv(data_dir=csv_dir, batch_size=100)
    assert csv_result.facts_inserted == 0
    assert csv_result.facts_skipped == summary.reviews_count

    target = db.execute_query(
        """
        SELECT review_id, employee_id, project_id, review_period, performance_score
        FROM PerformanceReviews
        ORDER BY review_id
        LIMIT 1
        """
    )[0]
    changed_score = 1.0 if float(target["performance_score"]) != 1.0 else 5.0
    db.execute_non_query(
        "UPDATE PerformanceReviews SET performance_score = %s WHERE review_id = %s",
        (changed_score, target["review_id"]),
    )

    res3 = pipeline.run_from_staging(batch_size=100)
    assert res3.facts_inserted == 0
    assert res3.facts_updated == 1
    updated_fact = db.execute_query(
        """
        SELECT performance_score
        FROM Fact_PerformanceReviews
        WHERE business_review_key = %s
        """,
        (
            f"{target['employee_id']}|{int(target['project_id'])}|{target['review_period']}",
        ),
    )
    assert float(updated_fact[0]["performance_score"]) == changed_score

    # Verify zero orphan surrogate keys in Fact_PerformanceReviews
    orphans = db.execute_query(
        """
        SELECT COUNT(*) AS cnt
        FROM Fact_PerformanceReviews f
        LEFT JOIN Dim_Employee e ON f.employee_key = e.employee_key
        LEFT JOIN Dim_Project p ON f.project_key = p.project_key
        LEFT JOIN Dim_Department d ON f.department_key = d.department_key
        LEFT JOIN Dim_Date dt ON f.review_date_key = dt.date_key
        WHERE e.employee_key IS NULL
           OR p.project_key IS NULL
           OR d.department_key IS NULL
           OR dt.date_key IS NULL
        """
    )
    assert int(orphans[0]["cnt"]) == 0
    DatabaseConnection.reset_instance()
