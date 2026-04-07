#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""将 SQLite 数据库全量迁移到 MySQL。"""

import argparse
import sqlite3
from typing import List, Sequence, Tuple

import pymysql


LARGE_TEXT_COLUMNS = {
    "content",
    "params_json",
    "selection_rule_json",
    "recent_closes",
    "recent_dates",
}


def parse_args():
    parser = argparse.ArgumentParser(description="SQLite -> MySQL 全量迁移")
    parser.add_argument("--sqlite-path", required=True, help="源 SQLite 文件路径")
    parser.add_argument("--mysql-host", required=True, help="MySQL Host")
    parser.add_argument("--mysql-port", type=int, default=3306, help="MySQL Port")
    parser.add_argument("--mysql-user", required=True, help="MySQL 用户名")
    parser.add_argument("--mysql-password", required=True, help="MySQL 密码")
    parser.add_argument("--mysql-database", required=True, help="MySQL 数据库名")
    parser.add_argument("--batch-size", type=int, default=5000, help="每批插入行数")
    parser.add_argument(
        "--start-table",
        default=None,
        help="从指定表名开始迁移（按表名字典序匹配）",
    )
    parser.add_argument(
        "--only-table",
        action="append",
        default=None,
        help="只迁移指定表，可重复传入多次",
    )
    parser.add_argument(
        "--drop-existing",
        action="store_true",
        help="建表前先 DROP 同名表",
    )
    return parser.parse_args()


def fetch_tables(sqlite_conn: sqlite3.Connection) -> List[str]:
    rows = sqlite_conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        """
    ).fetchall()
    return [row[0] for row in rows]


def fetch_columns(sqlite_conn: sqlite3.Connection, table_name: str) -> List[Tuple]:
    return sqlite_conn.execute(f"PRAGMA table_info({table_name})").fetchall()


def fetch_indexes(sqlite_conn: sqlite3.Connection, table_name: str) -> List[Tuple[str, bool, List[str]]]:
    rows = sqlite_conn.execute(f"PRAGMA index_list({table_name})").fetchall()
    indexes = []
    for row in rows:
        # seq, name, unique, origin, partial
        index_name = row[1]
        is_unique = bool(row[2])
        origin = row[3]
        if origin == "pk":
            continue
        cols = sqlite_conn.execute(f"PRAGMA index_info({index_name})").fetchall()
        col_names = [col[2] for col in cols if col[2]]
        if not col_names:
            continue
        indexes.append((index_name, is_unique, col_names))
    return indexes


def mysql_type(column_name: str, sqlite_type: str, is_pk: bool, is_indexed: bool) -> str:
    raw = (sqlite_type or "").upper()
    name = column_name.lower()

    if "INT" in raw:
        return "BIGINT"
    if "REAL" in raw or "FLOA" in raw or "DOUB" in raw or "NUM" in raw:
        return "DOUBLE"
    if "BLOB" in raw:
        return "LONGBLOB"
    if name in LARGE_TEXT_COLUMNS or name.endswith("_json"):
        return "LONGTEXT"
    if name.endswith("_date"):
        return "VARCHAR(32)"
    if name.endswith("_time") or name.endswith("_at"):
        return "VARCHAR(32)"
    if name.endswith("_code") or name.endswith("_id"):
        return "VARCHAR(64)"
    if name.endswith("_version"):
        return "VARCHAR(64)"
    if name.endswith("_status") or name.endswith("_type"):
        return "VARCHAR(64)"
    if name == "factor_name":
        return "VARCHAR(128)"
    if is_pk or is_indexed:
        return "VARCHAR(191)"
    if name == "url":
        return "VARCHAR(255)"
    if name in {
        "source",
        "industry",
        "market",
        "exchange",
        "level",
        "name",
        "title",
        "keyword",
        "leading",
        "leading_code",
        "concept_name",
        "industry_name",
        "parent_code",
        "selection_bucket",
        "selected_reason",
        "universe_name",
        "universe_label",
    }:
        return "VARCHAR(255)"
    return "TEXT"


def normalize_default(default_value: str, mysql_col_type: str) -> str:
    if default_value is None:
        return ""
    if mysql_col_type.endswith("TEXT") or mysql_col_type.endswith("BLOB"):
        return ""
    return f" DEFAULT {default_value}"


def build_create_table_sql(sqlite_conn: sqlite3.Connection, table_name: str) -> str:
    columns = fetch_columns(sqlite_conn, table_name)
    pk_columns = [row[1] for row in sorted(columns, key=lambda row: row[5]) if row[5] > 0]
    indexed_columns = set()
    for _, _, cols in fetch_indexes(sqlite_conn, table_name):
        indexed_columns.update(cols)

    column_defs = []
    for _, column_name, column_type, not_null, default_value, pk_order in columns:
        mysql_col_type = mysql_type(
            column_name,
            column_type,
            pk_order > 0,
            column_name in indexed_columns,
        )
        parts = [f"`{column_name}` {mysql_col_type}"]
        if not_null or pk_order > 0:
            parts.append("NOT NULL")
        default_sql = normalize_default(default_value, mysql_col_type)
        if default_sql:
            parts.append(default_sql.strip())
        column_defs.append(" ".join(parts))

    if pk_columns:
        pk_sql = ", ".join(f"`{col}`" for col in pk_columns)
        column_defs.append(f"PRIMARY KEY ({pk_sql})")

    columns_sql = ",\n  ".join(column_defs)
    return (
        f"CREATE TABLE `{table_name}` (\n"
        f"  {columns_sql}\n"
        f") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
    )


def quote_columns(columns: Sequence[str]) -> str:
    return ", ".join(f"`{column}`" for column in columns)


def create_table(mysql_conn, sqlite_conn, table_name: str, drop_existing: bool):
    create_sql = build_create_table_sql(sqlite_conn, table_name).replace(
        "CREATE TABLE ",
        "CREATE TABLE IF NOT EXISTS ",
        1,
    )
    with mysql_conn.cursor() as cur:
        if drop_existing:
            cur.execute(f"DROP TABLE IF EXISTS `{table_name}`")
        cur.execute(create_sql)
    mysql_conn.commit()


def create_indexes(mysql_conn, sqlite_conn, table_name: str):
    indexes = fetch_indexes(sqlite_conn, table_name)
    with mysql_conn.cursor() as cur:
        for index_name, is_unique, columns in indexes:
            unique_sql = "UNIQUE " if is_unique else ""
            cur.execute(
                f"CREATE {unique_sql}INDEX `{index_name}` "
                f"ON `{table_name}` ({quote_columns(columns)})"
            )
    mysql_conn.commit()


def transfer_table(sqlite_conn, mysql_conn, table_name: str, batch_size: int) -> Tuple[int, int]:
    select_cur = sqlite_conn.execute(f"SELECT * FROM {table_name}")
    column_names = [desc[0] for desc in select_cur.description]
    placeholders = ", ".join(["%s"] * len(column_names))
    insert_sql = (
        f"INSERT INTO `{table_name}` ({quote_columns(column_names)}) "
        f"VALUES ({placeholders})"
    )

    total_rows = 0
    batch_count = 0
    with mysql_conn.cursor() as cur:
        while True:
            rows = select_cur.fetchmany(batch_size)
            if not rows:
                break
            cur.executemany(insert_sql, rows)
            mysql_conn.commit()
            total_rows += len(rows)
            batch_count += 1
            print(f"  inserted {table_name}: {total_rows} rows ({batch_count} batches)", flush=True)

    return total_rows, batch_count


def count_mysql_rows(mysql_conn, table_name: str) -> int:
    with mysql_conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM `{table_name}`")
        return int(cur.fetchone()[0])


def main():
    args = parse_args()

    sqlite_conn = sqlite3.connect(args.sqlite_path)
    mysql_conn = pymysql.connect(
        host=args.mysql_host,
        port=args.mysql_port,
        user=args.mysql_user,
        password=args.mysql_password,
        database=args.mysql_database,
        charset="utf8mb4",
        autocommit=False,
        read_timeout=600,
        write_timeout=600,
    )

    try:
        tables = fetch_tables(sqlite_conn)
        if args.only_table:
            allowed = set(args.only_table)
            tables = [table for table in tables if table in allowed]
        elif args.start_table:
            tables = [table for table in tables if table >= args.start_table]
        print(f"found {len(tables)} tables", flush=True)

        for table_name in tables:
            sqlite_count = sqlite_conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            print(f"\n[migrate] {table_name} source_rows={sqlite_count}", flush=True)
            create_table(mysql_conn, sqlite_conn, table_name, args.drop_existing)
            inserted_count, batch_count = transfer_table(
                sqlite_conn=sqlite_conn,
                mysql_conn=mysql_conn,
                table_name=table_name,
                batch_size=args.batch_size,
            )
            create_indexes(mysql_conn, sqlite_conn, table_name)
            mysql_count = count_mysql_rows(mysql_conn, table_name)
            print(
                f"[done] {table_name} inserted={inserted_count} batches={batch_count} mysql_rows={mysql_count}",
                flush=True,
            )

        print("\nmigration completed", flush=True)
    finally:
        sqlite_conn.close()
        mysql_conn.close()


if __name__ == "__main__":
    main()
