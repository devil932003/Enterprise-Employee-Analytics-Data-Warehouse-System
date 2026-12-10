"""CLI script to execute the full idempotent ETL pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path

from config.settings import get_settings
from scripts.initialize_database import initialize_database
from src.etl.etl_pipeline import ETLPipeline


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Run Enterprise HR ETL Pipeline.")
    parser.add_argument(
        "--source",
        choices=("staging", "csv"),
        default="staging",
        help="ETL source (default: staging; choose csv to read generated files directly)",
    )
    parser.add_argument("--data-dir", type=Path, default=settings.generated_data_dir)
    parser.add_argument("--batch-size", type=int, default=settings.etl_batch_size)
    parser.add_argument("--init-db", action="store_true", help="Initialize database schema before ETL")
    args = parser.parse_args()

    if args.init_db:
        initialize_database()

    pipeline = ETLPipeline()
    if args.source == "staging":
        res = pipeline.run_from_staging(batch_size=args.batch_size)
    else:
        res = pipeline.run_from_csv(data_dir=args.data_dir, batch_size=args.batch_size)
    print(
        f"ETL Complete in {res.duration_seconds}s | "
        f"OLTP Employees+: {res.employees_oltp_inserted:,} | "
        f"DW Dim_Employee+: {res.dim_employee_inserted:,} (Updated={res.dim_employee_updated:,}, Skipped={res.dim_employee_skipped:,}) | "
        f"DW Fact+: {res.facts_inserted:,} (Updated={res.facts_updated:,}, "
        f"Skipped={res.facts_skipped:,}, Rejected={res.facts_rejected:,})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
