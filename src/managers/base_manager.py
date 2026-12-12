"""Base manager providing shared database access, logging, and schema qualification."""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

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

    def _require_active_employee(self, cursor: Any, employee_id: str) -> date:
        """Reject non-active employees and return their hire date."""
        sql = self.db._adapt_sql(
            f"""
            SELECT s.status_name, e.hire_date
            FROM {self.oltp('Employees')} e
            JOIN {self.oltp('EmployeeStatus')} s ON e.status_id = s.status_id
            WHERE e.employee_id = %s
            """
        )
        cursor.execute(sql, (employee_id,))
        row = cursor.fetchone()
        if not row:
            raise ValueError(f"Employee '{employee_id}' does not exist.")

        status = row["status_name"] if isinstance(row, dict) else row[0]
        if status != "Active":
            raise ValueError(
                f"Only employees with status 'Active' can be assigned to projects or reviewed; "
                f"employee '{employee_id}' has status '{status}'."
            )
        raw_hire_date = row["hire_date"] if isinstance(row, dict) else row[1]
        if not raw_hire_date:
            raise ValueError(f"Employee '{employee_id}' does not have a valid hire date.")
        return (
            raw_hire_date
            if isinstance(raw_hire_date, date)
            else date.fromisoformat(str(raw_hire_date)[:10])
        )
