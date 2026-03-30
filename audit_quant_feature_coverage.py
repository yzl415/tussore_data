#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计 QUANT HS300 标准表的特征覆盖率与日期新鲜度。"""

import argparse
import os
import sqlite3


DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tushare_data.db")


EXPECTED_FEATURES = {
    "security_master": [
        "ts_code",
        "name",
        "exchange",
        "market",
        "list_status",
        "list_date",
    ],
    "trade_calendar": [
        "exchange",
        "trade_date",
        "is_open",
        "pretrade_date",
    ],
    "security_daily_bar": [
        "ts_code",
        "trade_date",
        "open",
        "high",
        "low",
        "close",
        "pre_close",
        "change",
        "pct_chg",
        "vol",
        "amount",
        "turnover_rate",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "rsi",
        "macd",
        "macd_signal",
        "bb_upper",
        "bb_mid",
        "bb_lower",
        "volume_avg_20d",
        "volume_ratio",
        "trend",
        "high_52w",
        "low_52w",
        "recent_closes",
        "recent_dates",
    ],
    "security_adj_factor": [
        "ts_code",
        "trade_date",
        "adj_factor",
    ],
    "security_daily_basic": [
        "ts_code",
        "trade_date",
        "pe",
        "pe_ttm",
        "pb",
        "total_mv",
        "circ_mv",
        "turnover_rate",
        "turnover_rate_f",
        "ps",
        "ps_ttm",
        "dv_ratio",
        "dv_ttm",
        "volume_ratio",
        "total_share",
        "float_share",
    ],
    "security_financial_indicator": [
        "ts_code",
        "ann_date",
        "end_date",
        "report_type",
        "revenue_yoy",
        "or_yoy",
        "netprofit_yoy",
        "eps",
        "roe",
        "gross_margin",
        "netprofit_margin",
        "debt_to_assets",
    ],
    "security_moneyflow": [
        "ts_code",
        "trade_date",
        "net_mf_amount",
        "buy_lg_amount",
        "sell_lg_amount",
        "buy_elg_amount",
        "sell_elg_amount",
        "main_net_mf_amount",
        "main_net_mf_ratio",
    ],
    "security_news": [
        "news_id",
        "ts_code",
        "title",
        "source",
        "published_at",
        "content",
        "news_count_1d",
        "news_count_3d",
    ],
    "market_daily_state": [
        "trade_date",
        "benchmark_index_code",
        "market_return_1d",
        "market_return_5d",
        "northbound_net_inflow",
        "limit_up_count",
        "limit_down_count",
        "breadth_indicator",
        "sentiment_ratio",
    ],
    "security_limit_event": [
        "ts_code",
        "trade_date",
        "limit_up_flag",
        "limit_down_flag",
        "limit_up_days",
        "blowup_count",
    ],
}


DATE_COL_CANDIDATES = ("trade_date", "published_at", "ann_date")
ID_COLS = {"ts_code", "trade_date", "exchange", "news_id", "ann_date", "end_date", "source"}


def parse_args():
    parser = argparse.ArgumentParser(description="审计 QUANT HS300 标准表特征覆盖率")
    parser.add_argument("--db-path", default=DB_PATH, help="SQLite 数据库路径")
    return parser.parse_args()


def get_columns(conn, table_name):
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return [row[1] for row in rows]


def get_row_count(conn, table_name):
    return conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]


def get_date_range(conn, table_name, columns):
    for col in DATE_COL_CANDIDATES:
        if col in columns:
            return col, conn.execute(
                f"SELECT MIN({col}), MAX({col}) FROM {table_name}"
            ).fetchone()
    return None, (None, None)


def get_latest_open_trade_date(conn):
    row = conn.execute(
        "SELECT MAX(cal_date) FROM trade_cal WHERE is_open = 1"
    ).fetchone()
    return row[0] if row else None


def get_missing_trade_days(conn, table_name, date_col, latest_open_trade_date):
    if date_col != "trade_date" or not latest_open_trade_date:
        return None
    row = conn.execute(
        f"""
        SELECT COUNT(*)
        FROM trade_cal
        WHERE is_open = 1
          AND cal_date > COALESCE((SELECT MAX({date_col}) FROM {table_name}), '')
          AND cal_date <= ?
        """,
        (latest_open_trade_date,),
    ).fetchone()
    return row[0] if row else None


def get_all_null_columns(conn, table_name, expected_columns, existing_columns, row_count):
    if row_count == 0:
        return []
    data_cols = [
        col for col in expected_columns
        if col in existing_columns and col not in ID_COLS
    ]
    if not data_cols:
        return []
    sql = "SELECT " + ", ".join(
        f"SUM(CASE WHEN {col} IS NOT NULL THEN 1 ELSE 0 END) AS [{col}]"
        for col in data_cols
    ) + f" FROM {table_name}"
    row = conn.execute(sql).fetchone()
    return [col for col, nonnull in zip(data_cols, row) if nonnull == 0]


def audit_table(conn, table_name, expected_columns, latest_open_trade_date):
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    if not exists:
        return {
            "table": table_name,
            "status": "missing_table",
            "missing_columns": expected_columns,
            "all_null_columns": [],
            "row_count": 0,
            "date_col": None,
            "date_range": (None, None),
            "missing_trade_days": None,
        }

    columns = get_columns(conn, table_name)
    row_count = get_row_count(conn, table_name)
    date_col, date_range = get_date_range(conn, table_name, columns)
    missing_columns = [col for col in expected_columns if col not in columns]
    all_null_columns = get_all_null_columns(
        conn, table_name, expected_columns, columns, row_count
    )
    missing_trade_days = get_missing_trade_days(
        conn, table_name, date_col, latest_open_trade_date
    )
    return {
        "table": table_name,
        "status": "ok" if row_count > 0 else "empty_table",
        "missing_columns": missing_columns,
        "all_null_columns": all_null_columns,
        "row_count": row_count,
        "date_col": date_col,
        "date_range": date_range,
        "missing_trade_days": missing_trade_days,
    }


def print_report(reports, latest_open_trade_date):
    print("QUANT HS300 特征审计")
    print(f"最新交易日: {latest_open_trade_date or 'N/A'}")
    print()

    print("缺口摘要")
    for report in reports:
        issues = []
        if report["status"] == "missing_table":
            issues.append("缺表")
        elif report["status"] == "empty_table":
            issues.append("空表")
        if report["missing_columns"]:
            issues.append("缺列=" + ",".join(report["missing_columns"]))
        if report["all_null_columns"]:
            issues.append("全空列=" + ",".join(report["all_null_columns"]))
        if report["missing_trade_days"]:
            issues.append(f"落后交易日={report['missing_trade_days']}")
        if issues:
            print(f"- {report['table']}: " + " | ".join(issues))
    print()

    print("表覆盖率")
    for report in reports:
        start_date, end_date = report["date_range"]
        range_text = f"{start_date}~{end_date}" if start_date or end_date else "N/A"
        print(
            f"- {report['table']}: rows={report['row_count']}, "
            f"date_col={report['date_col'] or 'N/A'}, range={range_text}"
        )


def main():
    args = parse_args()
    conn = sqlite3.connect(args.db_path)
    try:
        latest_open_trade_date = get_latest_open_trade_date(conn)
        reports = [
            audit_table(conn, table_name, expected_columns, latest_open_trade_date)
            for table_name, expected_columns in EXPECTED_FEATURES.items()
        ]
        print_report(reports, latest_open_trade_date)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
