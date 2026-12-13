"""CLI script to generate synthetic enterprise HR datasets (100,000+ employees)."""

from __future__ import annotations

import argparse
from pathlib import Path

from config.settings import get_settings
from src.etl.data_synthesizer import HRDataSynthesizer


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Generate synthetic HR, project, review, and SCD2 datasets.")
    parser.add_argument(
        "--employees",
        type=int,
        default=settings.default_synthetic_employees,
        help="Number of unique employees to generate (default: 100000)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=settings.default_random_seed,
        help="Random seed for reproducibility (default: 42)",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=25000,
        help="Chunk size for memory-bounded generation (default: 25000)",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=settings.ibm_dataset_path,
        help="Path to IBM HR Analytics CSV",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=settings.generated_data_dir,
        help="Directory to write generated CSV files",
    )
    args = parser.parse_args()

    if args.employees <= 0:
        parser.error("--employees must be a positive integer.")
    if args.chunk_size <= 0:
        parser.error("--chunk-size must be a positive integer.")

    synthesizer = HRDataSynthesizer(
        ibm_csv_path=args.input,
        output_dir=args.output_dir,
        seed=args.seed,
        chunk_size=args.chunk_size,
    )
    summary = synthesizer.generate_all(num_employees=args.employees)
    print(
        f"Generated {summary.employees_count:,} employees, "
        f"{summary.scd2_history_count:,} SCD2 history versions, "
        f"{summary.projects_count:,} projects, "
        f"{summary.assignments_count:,} assignments, "
        f"{summary.reviews_count:,} reviews in {summary.output_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
