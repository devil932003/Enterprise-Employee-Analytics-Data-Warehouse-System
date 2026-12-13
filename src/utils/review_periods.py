"""Helpers for mapping review dates to half-year review periods."""

from __future__ import annotations

import re
from datetime import date
from typing import Tuple


_REVIEW_PERIOD_PATTERN = re.compile(r"(\d{4})-H([12])")


def review_period_for_date(review_date: date) -> str:
    half = 1 if review_date.month <= 6 else 2
    return f"{review_date.year}-H{half}"


def review_period_bounds(review_period: str) -> Tuple[date, date]:
    match = _REVIEW_PERIOD_PATTERN.fullmatch(review_period.strip())
    if match is None:
        raise ValueError("Review Period must use the format YYYY-H1 or YYYY-H2.")

    year = int(match.group(1))
    if match.group(2) == "1":
        return date(year, 1, 1), date(year, 6, 30)
    return date(year, 7, 1), date(year, 12, 31)


def format_review_period(review_period: str) -> str:
    start, end = review_period_bounds(review_period)
    start_label = f"{start:%b} {start.day}"
    end_label = f"{end:%b} {end.day}"
    return f"{review_period} ({start_label}-{end_label}, {start.year})"
