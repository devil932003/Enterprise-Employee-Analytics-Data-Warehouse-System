"""Structured logging setup for ETL, database, and Streamlit operations."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from config.settings import get_settings


def get_logger(name: str, log_file: Optional[Path] = None) -> logging.Logger:
    """Return a configured logger with console and optional file handlers."""
    settings = get_settings()
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logger.setLevel(level)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    target_file = log_file or settings.log_file
    try:
        target_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(target_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError:
        # Read-only cloud filesystems (e.g. Streamlit Cloud) may restrict file writes
        pass

    logger.propagate = False
    return logger
