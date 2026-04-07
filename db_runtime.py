#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一数据库访问层，兼容 SQLite 与 MySQL。"""

from __future__ import annotations

import math
import os
import re
import sqlite3
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

import pandas as pd
import pymysql


def _load_dotenv():
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip("'").strip('"')
            os.environ.setdefault(key, value)


_load_dotenv()

DEFAULT_SQLITE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tushare_data.db")
DEFAULT_DB_PATH = os.getenv("DB_PATH", "mysql")
DEFAULT_DB_BACKEND = os.getenv("DB_BACKEND", "mysql").lower()
DEFAULT_DB_HOST = os.getenv("DB_HOST", "106.75.22.249")
DEFAULT_DB_PORT = int(os.getenv("DB_PORT", "3306"))
DEFAULT_DB_USER = os.getenv("DB_USER", "ffs")
DEFAULT_DB_PASSWORD = os.getenv("DB_PASSWORD", "Ffs@2026!")
DEFAULT_DB_DATABASE = os.getenv("DB_DATABASE", "quant_ai")
DB_PATH = DEFAULT_DB_PATH

DBOperationalError = (sqlite3.OperationalError, pymysql.err.OperationalError)


MYSQL_VARCHAR_COLUMNS = {
    "ts_code": 32,
    "trade_date": 16,
    "cal_date": 16,
    "pretrade_date": 16,
    "ann_date": 16,
    "f_ann_date": 16,
    "end_date": 16,
    "list_date": 16,
    "published_at": 32,
    "fetched_at": 32,
    "last_fetch_at": 32,
    "generated_at": 32,
    "created_at": 32,
    "updated_at": 32,
    "calc_time": 32,
    "first_limit_time": 32,
    "last_limit_time": 32,
    "snapshot_date": 16,
    "factor_version": 64,
    "factor_name": 128,
    "run_id": 64,
    "report_type": 16,
    "index_code": 32,
    "industry_code": 64,
    "parent_code": 64,
    "concept_id": 64,
    "news_id": 128,
    "snapshot_id": 64,
    "service_name": 128,
    "publish_status": 32,
    "benchmark_index_code": 32,
    "universe_name": 64,
    "universe_label": 128,
    "universe_type": 64,
    "selection_bucket": 64,
    "ths_code": 64,
    "ths_name": 255,
    "exchange": 16,
    "market": 32,
    "industry": 255,
    "industry_name": 255,
    "concept_name": 255,
    "name": 255,
    "title": 255,
    "keyword": 128,
    "level": 32,
    "idx_type": 32,
    "source": 64,
    "fetch_status": 32,
    "selected_reason": 255,
    "leading": 255,
    "leading_code": 64,
    "url": 1024,
}


def _is_sqlite_target(db_path: Optional[str]) -> bool:
    if db_path and db_path not in {"mysql", "mysql://", DEFAULT_DB_PATH}:
        if db_path.endswith(".db") or os.path.exists(db_path):
            return True
    return DEFAULT_DB_BACKEND == "sqlite"


@dataclass
class DBConfig:
    backend: str
    sqlite_path: Optional[str] = None
    host: Optional[str] = None
    port: Optional[int] = None
    user: Optional[str] = None
    password: Optional[str] = None
    database: Optional[str] = None


def resolve_db_config(db_path: Optional[str] = None) -> DBConfig:
    if _is_sqlite_target(db_path):
        sqlite_path = db_path or DEFAULT_SQLITE_PATH
        return DBConfig(backend="sqlite", sqlite_path=sqlite_path)
    return DBConfig(
        backend="mysql",
        host=DEFAULT_DB_HOST,
        port=DEFAULT_DB_PORT,
        user=DEFAULT_DB_USER,
        password=DEFAULT_DB_PASSWORD,
        database=DEFAULT_DB_DATABASE,
    )


def normalize_mysql_column_type(column_name: str, column_type: str) -> str:
    column_name = column_name.strip("`").strip()
    upper_type = column_type.upper()
    if column_name in MYSQL_VARCHAR_COLUMNS:
        return f"VARCHAR({MYSQL_VARCHAR_COLUMNS[column_name]})"
    if column_name.endswith("_version"):
        return "VARCHAR(64)"
    if column_name.endswith("_status") or column_name.endswith("_type"):
        return "VARCHAR(32)"
    if "TEXT" in upper_type and (
        column_name.endswith("_json")
        or column_name in {"content", "recent_closes", "recent_dates", "selection_rule_json", "params_json"}
    ):
        return "LONGTEXT"
    return column_type


def normalize_create_table_sql(sql: str, backend: str) -> str:
    if backend != "mysql":
        return sql

    def repl(match):
        indent, col_name, col_type = match.group(1), match.group(2), match.group(3)
        new_type = normalize_mysql_column_type(col_name, col_type)
        return f"{indent}{col_name} {new_type}"

    sql = re.sub(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s+(TEXT|REAL|INTEGER)\b", repl, sql, flags=re.MULTILINE)
    sql = re.sub(
        r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s+((?:VARCHAR\(\d+\))|LONGTEXT|TEXT|REAL|INTEGER|DOUBLE|BIGINT)(?=\s|,|$)",
        r"\1`\2` \3",
        sql,
        flags=re.MULTILINE,
    )
    return sql


def translate_qmark_sql(sql: str, backend: str) -> str:
    if backend != "mysql" or "?" not in sql:
        return sql
    out = []
    in_single = False
    in_double = False
    for ch in sql:
        if ch == "'" and not in_double:
            in_single = not in_single
            out.append(ch)
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
            continue
        if ch == "?" and not in_single and not in_double:
            out.append("%s")
        else:
            out.append(ch)
    return "".join(out)


def replace_sqlite_datetime_funcs(sql: str, backend: str) -> str:
    if backend != "mysql":
        return sql
    sql = sql.replace("datetime('now', 'localtime')", "CURRENT_TIMESTAMP")
    sql = sql.replace("date('now', 'localtime')", "CURRENT_DATE()")
    return sql


def _mysql_index_exists(raw_conn, table_name: str, index_name: str) -> bool:
    with raw_conn.cursor() as cur:
        cur.execute(f"SHOW INDEX FROM `{table_name}` WHERE Key_name = %s", (index_name,))
        return cur.fetchone() is not None


def _handle_mysql_create_index_if_not_exists(raw_conn, sql: str) -> Optional[int]:
    pattern = re.compile(
        r"^\s*CREATE\s+(UNIQUE\s+)?INDEX\s+IF\s+NOT\s+EXISTS\s+([A-Za-z0-9_]+)\s+ON\s+([A-Za-z0-9_]+)\s*\((.+)\)\s*$",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.match(" ".join(sql.strip().split()))
    if not match:
        return None
    unique_part, index_name, table_name, columns = match.groups()
    if _mysql_index_exists(raw_conn, table_name, index_name):
        return 0
    create_sql = f"CREATE {'UNIQUE ' if unique_part else ''}INDEX `{index_name}` ON `{table_name}` ({columns})"
    with raw_conn.cursor() as cur:
        cur.execute(create_sql)
        return cur.rowcount


def build_upsert_sql(table_name: str, columns: Sequence[str], backend: str) -> str:
    cols_sql = ", ".join(columns)
    if backend == "sqlite":
        placeholders = ", ".join(["?"] * len(columns))
        return f"INSERT OR REPLACE INTO {table_name} ({cols_sql}) VALUES ({placeholders})"
    placeholders = ", ".join(["%s"] * len(columns))
    update_sql = ", ".join(f"`{col}`=VALUES(`{col}`)" for col in columns)
    quoted_cols = ", ".join(f"`{col}`" for col in columns)
    return (
        f"INSERT INTO `{table_name}` ({quoted_cols}) VALUES ({placeholders}) "
        f"ON DUPLICATE KEY UPDATE {update_sql}"
    )


def _normalize_value(value):
    if pd.isna(value):
        return None
    if hasattr(value, "to_pydatetime"):
        return value.to_pydatetime()
    return value


def write_dataframe(
    conn: "CompatConnection",
    table_name: str,
    df: pd.DataFrame,
    *,
    mode: str = "append",
    chunk_size: int = 1000,
) -> int:
    if df is None or df.empty:
        return 0

    columns = list(df.columns)
    if conn.backend == "sqlite":
        if mode == "replace":
            conn.execute(f"DELETE FROM {table_name}")
        rows = [tuple(_normalize_value(v) for v in row) for row in df.itertuples(index=False, name=None)]
        if mode == "upsert":
            sql = build_upsert_sql(table_name, columns, conn.backend)
        else:
            placeholders = ", ".join(["?"] * len(columns))
            sql = f"INSERT INTO {table_name} ({', '.join(columns)}) VALUES ({placeholders})"
        conn.executemany(sql, rows)
        conn.commit()
        return len(rows)

    if mode == "replace":
        conn.execute(f"DELETE FROM `{table_name}`")

    rows = [tuple(_normalize_value(v) for v in row) for row in df.itertuples(index=False, name=None)]
    if mode == "upsert":
        sql = build_upsert_sql(table_name, columns, conn.backend)
    else:
        placeholders = ", ".join(["%s"] * len(columns))
        quoted_cols = ", ".join(f"`{col}`" for col in columns)
        sql = f"INSERT INTO `{table_name}` ({quoted_cols}) VALUES ({placeholders})"

    for i in range(0, len(rows), chunk_size):
        conn.executemany(sql, rows[i : i + chunk_size])
    conn.commit()
    return len(rows)


def get_table_columns(conn: "CompatConnection", table_name: str) -> List[str]:
    if conn.backend == "sqlite":
        rows = conn.raw.execute(f"PRAGMA table_info({table_name})").fetchall()
        return [row[1] for row in rows]
    with conn.raw.cursor() as cur:
        cur.execute(f"SHOW COLUMNS FROM `{table_name}`")
        return [row[0] for row in cur.fetchall()]


def table_exists(conn: "CompatConnection", table_name: str) -> bool:
    if conn.backend == "sqlite":
        row = conn.raw.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
        return row is not None
    with conn.raw.cursor() as cur:
        cur.execute(
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = %s AND table_name = %s
            LIMIT 1
            """,
            (conn.config.database, table_name),
        )
        return cur.fetchone() is not None


def ensure_index(conn: "CompatConnection", table_name: str, index_name: str, columns: Sequence[str], unique: bool = False):
    if conn.backend == "sqlite":
        prefix = "UNIQUE " if unique else ""
        conn.execute(f"CREATE {prefix}INDEX IF NOT EXISTS {index_name} ON {table_name}({', '.join(columns)})")
        return
    if _mysql_index_exists(conn.raw, table_name, index_name):
        return
    prefix = "UNIQUE " if unique else ""
    cols = ", ".join(f"`{col}`" for col in columns)
    with conn.raw.cursor() as cur:
        cur.execute(f"CREATE {prefix}INDEX `{index_name}` ON `{table_name}` ({cols})")
    conn.commit()


class CompatCursor:
    def __init__(self, conn: "CompatConnection", raw_cursor):
        self._conn = conn
        self._raw_cursor = raw_cursor
        self.description = None

    def execute(self, sql: str, params: Optional[Sequence] = None):
        if self._conn.backend == "mysql":
            handled = _handle_mysql_create_index_if_not_exists(self._conn.raw, sql)
            if handled is not None:
                self.description = None
                return handled
            sql = normalize_create_table_sql(sql, self._conn.backend)
            sql = translate_qmark_sql(sql, self._conn.backend)
            sql = replace_sqlite_datetime_funcs(sql, self._conn.backend)
        result = self._raw_cursor.execute(sql, params or ())
        self.description = self._raw_cursor.description
        return result

    def executemany(self, sql: str, seq_of_params: Iterable[Sequence]):
        if self._conn.backend == "mysql":
            sql = normalize_create_table_sql(sql, self._conn.backend)
            sql = translate_qmark_sql(sql, self._conn.backend)
            sql = replace_sqlite_datetime_funcs(sql, self._conn.backend)
        result = self._raw_cursor.executemany(sql, list(seq_of_params))
        self.description = self._raw_cursor.description
        return result

    def fetchone(self):
        return self._raw_cursor.fetchone()

    def fetchall(self):
        return self._raw_cursor.fetchall()

    def fetchmany(self, size=None):
        return self._raw_cursor.fetchmany(size)

    @property
    def rowcount(self):
        return self._raw_cursor.rowcount

    def close(self):
        self._raw_cursor.close()


class CompatConnection:
    def __init__(self, db_path: Optional[str] = None, dict_rows: bool = False):
        self.config = resolve_db_config(db_path)
        self.backend = self.config.backend
        self._dict_rows = dict_rows
        if self.backend == "sqlite":
            self.raw = sqlite3.connect(self.config.sqlite_path)
            if dict_rows:
                self.raw.row_factory = sqlite3.Row
        else:
            cursor_cls = pymysql.cursors.DictCursor if dict_rows else pymysql.cursors.Cursor
            self.raw = pymysql.connect(
                host=self.config.host,
                port=self.config.port,
                user=self.config.user,
                password=self.config.password,
                database=self.config.database,
                charset="utf8mb4",
                autocommit=False,
                read_timeout=600,
                write_timeout=600,
                cursorclass=cursor_cls,
            )

    @property
    def row_factory(self):
        if self.backend == "sqlite":
            return self.raw.row_factory
        return sqlite3.Row if self._dict_rows else None

    @row_factory.setter
    def row_factory(self, value):
        if self.backend == "sqlite":
            self.raw.row_factory = value
            return
        self._dict_rows = value == sqlite3.Row

    def cursor(self):
        if self.backend == "sqlite":
            return CompatCursor(self, self.raw.cursor())
        cursor_cls = pymysql.cursors.DictCursor if self._dict_rows else pymysql.cursors.Cursor
        return CompatCursor(self, self.raw.cursor(cursor=cursor_cls))

    def execute(self, sql: str, params: Optional[Sequence] = None):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def executemany(self, sql: str, seq_of_params: Iterable[Sequence]):
        cur = self.cursor()
        cur.executemany(sql, seq_of_params)
        return cur

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            try:
                self.commit()
            finally:
                self.close()
        else:
            try:
                self.rollback()
            finally:
                self.close()
        return False


def connect_db(db_path: Optional[str] = None, dict_rows: bool = False) -> CompatConnection:
    return CompatConnection(db_path=db_path, dict_rows=dict_rows)
