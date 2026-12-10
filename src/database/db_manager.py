"""Thread-safe Singleton DatabaseConnection supporting MySQL 8+ pooling and SQLite fallback."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Dict, Generator, Iterable, List, Optional, Sequence, Tuple

import mysql.connector
from mysql.connector import Error as MySQLError
from mysql.connector import pooling

from config.settings import AppConfig, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


class DatabaseConnection:
    """
    Singleton database manager providing pooled MySQL connections (or SQLite for offline tests).

    Note on Singleton in multi-threaded/cloud environments:
    - Uses double-checked locking to ensure one pool per process.
    - Never stores a single shared mutable connection/cursor on `self`; instead,
      each query or transaction borrows a connection from the pool and closes it cleanly.
    """

    _instance: Optional["DatabaseConnection"] = None
    _lock: threading.Lock = threading.Lock()

    def __new__(cls, config: Optional[AppConfig] = None) -> "DatabaseConnection":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instance = instance
        return cls._instance

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        if getattr(self, "_initialized", False):
            return
        self._config = config or get_settings()
        self._backend = self._config.db.backend
        self._pool: Optional[pooling.MySQLConnectionPool] = None
        self._sqlite_lock = threading.Lock()

        if self._backend == "mysql":
            self._init_mysql_pool()
        elif self._backend == "sqlite":
            self._config.db.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            logger.info("Initialized SQLite backend at %s", self._config.db.sqlite_path)
        else:
            raise ValueError(f"Unsupported DB_BACKEND '{self._backend}'. Expected 'mysql' or 'sqlite'.")

        self._initialized = True

    @classmethod
    def reset_instance(cls) -> None:
        """Reset Singleton instance (primarily for unit tests)."""
        with cls._lock:
            cls._instance = None

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def config(self) -> AppConfig:
        return self._config

    def _init_mysql_pool(self) -> None:
        db = self._config.db
        try:
            self._pool = pooling.MySQLConnectionPool(
                pool_name="enterprise_hr_pool",
                pool_size=db.pool_size,
                pool_reset_session=True,
                host=db.host,
                port=db.port,
                user=db.user,
                password=db.password,
                database=db.oltp_db,
                autocommit=False,
            )
            logger.info("Initialized MySQL connection pool (host=%s, db=%s)", db.host, db.oltp_db)
        except MySQLError as exc:
            logger.error("Failed to initialize MySQL connection pool: %s", exc)
            raise ConnectionError(f"MySQL connection pool initialization failed: {exc}") from exc

    def get_connection(self, database: Optional[str] = None) -> Any:
        """Borrow a fresh connection from the pool (or open a SQLite connection)."""
        if self._backend == "sqlite":
            conn = sqlite3.connect(
                str(self._config.db.sqlite_path),
                detect_types=sqlite3.PARSE_DECLTYPES,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            return conn

        assert self._pool is not None
        conn = self._pool.get_connection()
        if database:
            conn.database = database
        return conn

    def _adapt_sql(self, query: str) -> str:
        """Convert `%s` placeholders to `?` when running on SQLite."""
        if self._backend == "sqlite":
            return query.replace("%s", "?")
        return query

    def execute_query(
        self,
        query: str,
        params: Optional[Sequence[Any]] = None,
        database: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Execute a parameterized SELECT query and return rows as dictionaries."""
        conn = None
        cursor = None
        sql = self._adapt_sql(query)
        try:
            conn = self.get_connection(database=database)
            if self._backend == "mysql":
                cursor = conn.cursor(dictionary=True)
                cursor.execute(sql, params or ())
                return cursor.fetchall()
            else:
                cursor = conn.cursor()
                cursor.execute(sql, params or ())
                return [dict(row) for row in cursor.fetchall()]
        except Exception as exc:
            logger.error("Query execution failed: %s | SQL: %s", exc, sql)
            raise
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

    def execute_non_query(
        self,
        query: str,
        params: Optional[Sequence[Any]] = None,
        database: Optional[str] = None,
    ) -> int:
        """Execute a single INSERT/UPDATE/DELETE statement inside an atomic transaction."""
        conn = None
        cursor = None
        sql = self._adapt_sql(query)
        try:
            conn = self.get_connection(database=database)
            cursor = conn.cursor()
            cursor.execute(sql, params or ())
            conn.commit()
            return cursor.rowcount
        except Exception as exc:
            if conn is not None:
                conn.rollback()
            logger.error("Non-query execution failed: %s | SQL: %s", exc, sql)
            raise
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

    def execute_many(
        self,
        query: str,
        rows: Iterable[Tuple[Any, ...]],
        batch_size: int = 5000,
        database: Optional[str] = None,
    ) -> int:
        """Batch-insert or batch-update rows efficiently inside transactions."""
        conn = None
        cursor = None
        sql = self._adapt_sql(query)
        total_affected = 0
        batch: List[Tuple[Any, ...]] = []

        try:
            conn = self.get_connection(database=database)
            cursor = conn.cursor()
            for row in rows:
                batch.append(row)
                if len(batch) >= batch_size:
                    cursor.executemany(sql, batch)
                    total_affected += cursor.rowcount
                    batch.clear()
            if batch:
                cursor.executemany(sql, batch)
                total_affected += cursor.rowcount
            conn.commit()
            return total_affected
        except Exception as exc:
            if conn is not None:
                conn.rollback()
            logger.error("Batch execution failed: %s", exc)
            raise
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

    @contextmanager
    def transaction(self, database: Optional[str] = None) -> Generator[Tuple[Any, Any], None, None]:
        """Context manager yielding (conn, cursor) with automatic commit/rollback."""
        conn = self.get_connection(database=database)
        cursor = conn.cursor(dictionary=True) if self._backend == "mysql" else conn.cursor()
        try:
            yield conn, cursor
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()
            conn.close()
