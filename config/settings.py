"""Centralized application settings loaded from environment variables or Streamlit secrets."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _get_config_value(key: str, default: Optional[str] = None) -> Optional[str]:
    """Read configuration from environment variables first, then Streamlit secrets if available."""
    val = os.getenv(key)
    if val is not None and val != "":
        return val
    import sys
    if "streamlit" in sys.modules:
        try:
            st = sys.modules["streamlit"]

            if hasattr(st, "secrets") and key in st.secrets:
                return str(st.secrets[key])
            if hasattr(st, "secrets") and "mysql" in st.secrets and key.startswith("MYSQL_"):
                sub_key = key.replace("MYSQL_", "").lower()
                if sub_key in st.secrets["mysql"]:
                    return str(st.secrets["mysql"][sub_key])
        except Exception:
            pass
    return default


@dataclass(frozen=True)
class DatabaseConfig:
    backend: str
    host: str
    port: int
    user: str
    password: str
    oltp_db: str
    staging_db: str
    dw_db: str
    pool_size: int
    sqlite_path: Path


@dataclass(frozen=True)
class AppConfig:
    base_dir: Path
    ibm_dataset_path: Path
    generated_data_dir: Path
    processed_data_dir: Path
    default_synthetic_employees: int
    default_random_seed: int
    etl_batch_size: int
    log_level: str
    log_file: Path
    db: DatabaseConfig


def get_settings() -> AppConfig:
    """Build and return the immutable application configuration."""
    db_cfg = DatabaseConfig(
        backend=(_get_config_value("DB_BACKEND", "mysql") or "mysql").lower(),
        host=_get_config_value("MYSQL_HOST", "localhost") or "localhost",
        port=int(_get_config_value("MYSQL_PORT", "3306") or "3306"),
        user=_get_config_value("MYSQL_USER", "root") or "root",
        password=_get_config_value("MYSQL_PASSWORD", "") or "",
        oltp_db=_get_config_value("MYSQL_OLTP_DB", "enterprise_hr_oltp") or "enterprise_hr_oltp",
        staging_db=_get_config_value("MYSQL_STAGING_DB", "enterprise_hr_staging") or "enterprise_hr_staging",
        dw_db=_get_config_value("MYSQL_DW_DB", "enterprise_hr_dw") or "enterprise_hr_dw",
        pool_size=int(_get_config_value("MYSQL_POOL_SIZE", "10") or "10"),
        sqlite_path=BASE_DIR / (_get_config_value("SQLITE_DB_PATH", "data/processed/enterprise_hr_local.db") or "data/processed/enterprise_hr_local.db"),
    )

    return AppConfig(
        base_dir=BASE_DIR,
        ibm_dataset_path=BASE_DIR / (_get_config_value("IBM_HR_DATASET_PATH", "data/raw/WA_Fn-UseC_-HR-Employee-Attrition.csv") or "data/raw/WA_Fn-UseC_-HR-Employee-Attrition.csv"),
        generated_data_dir=BASE_DIR / (_get_config_value("GENERATED_DATA_DIR", "data/generated") or "data/generated"),
        processed_data_dir=BASE_DIR / "data/processed",
        default_synthetic_employees=int(_get_config_value("DEFAULT_SYNTHETIC_EMPLOYEES", "100000") or "100000"),
        default_random_seed=int(_get_config_value("DEFAULT_RANDOM_SEED", "42") or "42"),
        etl_batch_size=int(_get_config_value("ETL_BATCH_SIZE", "5000") or "5000"),
        log_level=_get_config_value("LOG_LEVEL", "INFO") or "INFO",
        log_file=BASE_DIR / (_get_config_value("LOG_FILE", "logs/app.log") or "logs/app.log"),
        db=db_cfg,
    )
