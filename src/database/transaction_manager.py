"""Explicit multi-step transaction coordinator."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Generator, Optional, Tuple

from src.database.db_manager import DatabaseConnection
from src.utils.logger import get_logger

logger = get_logger(__name__)


class TransactionManager:
    """Coordinates atomic multi-statement database transactions."""

    def __init__(self, db: Optional[DatabaseConnection] = None) -> None:
        self.db = db or DatabaseConnection()

    @contextmanager
    def atomic(self, database: Optional[str] = None) -> Generator[Tuple[Any, Any], None, None]:
        """Execute a block of database operations atomically; rollback on any error."""
        with self.db.transaction(database=database) as (conn, cursor):
            try:
                yield conn, cursor
            except Exception as exc:
                logger.warning("Rolling back atomic transaction due to error: %s", exc)
                raise
