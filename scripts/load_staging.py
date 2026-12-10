"""CLI script to load generated CSV files into the Staging schema."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from config.settings import get_settings
from src.database.db_manager import DatabaseConnection
from src.utils.logger import get_logger

logger = get_logger(__name__)


def load_csv_to_staging(data_dir: Path, batch_size: int = 5000) -> None:
    db = DatabaseConnection()
    tables = [
        ("departments.csv", "stg_departments"),
        ("projects.csv", "stg_projects"),
        ("employees_current.csv", "stg_employees"),
        ("employee_history_scd2.csv", "stg_employee_history_scd2"),
        ("employee_assignments.csv", "stg_employee_assignments"),
        ("performance_reviews.csv", "stg_performance_reviews"),
    ]

    for csv_name, table_name in tables:
        path = data_dir / csv_name
        if not path.exists():
            raise FileNotFoundError(f"Missing staging CSV: {path}")

        table = (
            f"{db.config.db.staging_db}.{table_name}"
            if db.backend == "mysql"
            else table_name
        )
        clear_sql = f"TRUNCATE TABLE {table}" if db.backend == "mysql" else f"DELETE FROM {table}"
        db.execute_non_query(clear_sql)
        for chunk in pd.read_csv(path, chunksize=batch_size):
            cols = list(chunk.columns)
            placeholders = ", ".join(["%s"] * len(cols))
            col_list = ", ".join(cols)
            sql = f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})"
            rows = [tuple(None if pd.isna(v) else v for v in r) for r in chunk.to_numpy()]
            db.execute_many(sql, rows, batch_size=batch_size)
        logger.info("Loaded %s into %s", csv_name, table)


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Load generated CSVs into Staging tables.")
    parser.add_argument("--data-dir", type=Path, default=settings.generated_data_dir)
    parser.add_argument("--batch-size", type=int, default=settings.etl_batch_size)
    args = parser.parse_args()

    load_csv_to_staging(args.data_dir, batch_size=args.batch_size)
    print("Staging load complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
