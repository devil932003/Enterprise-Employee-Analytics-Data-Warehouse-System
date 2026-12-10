"""Base manager providing shared database access, logging, and schema qualification."""

from __future__ import annotations

from typing import Optional

from src.database.db_manager import DatabaseConnection
from src.database.transaction_manager import TransactionManager
from src.utils.logger import get_logger


class BaseManager:
    """Base class for domain managers using composition over DatabaseConnection."""

    def __init__(self, db: Optional[DatabaseConnection] = None) -> None:
        self.db = db or DatabaseConnection()
        self.tx = TransactionManager(self.db)
        self.logger = get_logger(self.__class__.__name__)

    def oltp(self, table_name: str) -> str:
        """Return schema-qualified OLTP table name for MySQL or plain name for SQLite."""
        if self.db.backend == "mysql":
            return f"{self.db.config.db.oltp_db}.{table_name}"
        return table_name

    def stg(self, table_name: str) -> str:
        """Return schema-qualified Staging table name for MySQL or plain name for SQLite."""
        if self.db.backend == "mysql":
            return f"{self.db.config.db.staging_db}.{table_name}"
        return table_name

    def dw(self, table_name: str) -> str:
        """Return schema-qualified Data Warehouse table name for MySQL or plain name for SQLite."""
        if self.db.backend == "mysql":
            return f"{self.db.config.db.dw_db}.{table_name}"
        return table_name
