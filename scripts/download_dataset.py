"""Download or validate the IBM HR Analytics Employee Attrition & Performance dataset."""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

import pandas as pd

from config.settings import get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_DATASET_URL = (
    "https://raw.githubusercontent.com/mrc03/"
    "IBM-HR-Analytics-Employee-Attrition-Performance/master/"
    "WA_Fn-UseC_-HR-Employee-Attrition.csv"
)

REQUIRED_COLUMNS = {
    "Age",
    "Attrition",
    "Department",
    "Education",
    "EducationField",
    "EmployeeNumber",
    "Gender",
    "JobLevel",
    "JobRole",
    "MonthlyIncome",
    "OverTime",
    "PerformanceRating",
    "TotalWorkingYears",
    "WorkLifeBalance",
    "YearsAtCompany",
}


def validate_ibm_dataset(csv_path: Path) -> pd.DataFrame:
    """Load and validate that the IBM HR CSV contains expected columns and rows."""
    if not csv_path.exists():
        raise FileNotFoundError(
            f"IBM HR dataset not found at {csv_path}.\n"
            "Manual download instructions:\n"
            "1. Download 'WA_Fn-UseC_-HR-Employee-Attrition.csv' from Kaggle: "
            "https://www.kaggle.com/datasets/pavansubhasht/ibm-hr-analytics-attrition-dataset\n"
            f"2. Place the file at: {csv_path}\n"
            "3. Or set IBM_HR_DATASET_PATH in your .env file."
        )
    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"Dataset at {csv_path} is missing required columns: {sorted(missing)}")
    if len(df) < 1000:
        raise ValueError(f"Expected ~1,470 rows in IBM HR dataset, found {len(df)}")
    logger.info("Validated IBM HR dataset at %s (%d rows, %d columns)", csv_path, len(df), len(df.columns))
    return df


def download_dataset(output_path: Path, url: str = DEFAULT_DATASET_URL, force: bool = False) -> Path:
    """Download the IBM HR dataset from a public mirror if not already present."""
    if output_path.exists() and not force:
        validate_ibm_dataset(output_path)
        return output_path

    output_path.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Downloading IBM HR dataset from %s to %s...", url, output_path)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; Enterprise-HR-Analytics/1.0)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read()
        output_path.write_bytes(content)
        validate_ibm_dataset(output_path)
        return output_path
    except Exception as exc:
        logger.error("Failed to download dataset: %s", exc)
        if output_path.exists():
            output_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"Could not download IBM HR dataset from {url}: {exc}\n"
            "Please download manually from Kaggle and place at "
            f"{output_path}"
        ) from exc


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Download and validate the IBM HR Analytics dataset.")
    parser.add_argument("--output", type=Path, default=settings.ibm_dataset_path, help="Target CSV path")
    parser.add_argument("--url", type=str, default=DEFAULT_DATASET_URL, help="Public CSV URL")
    parser.add_argument("--force", action="store_true", help="Re-download even if file exists")
    args = parser.parse_args()

    try:
        path = download_dataset(args.output, url=args.url, force=args.force)
        print(f"Dataset ready: {path}")
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
