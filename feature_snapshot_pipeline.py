#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成、发布并导出对外特征快照。"""

import argparse
import csv
import json
import math
import os
import sqlite3
import uuid
from datetime import datetime

from db_manager import DBManager
from feature_api_config import SERVICE_CONFIG

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tushare_data.db")


class SnapshotPublishError(Exception):
    pass


class FeatureSnapshotPublisher:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        DBManager(db_path=db_path).close()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _get_service_config(self, service_id):
        config = SERVICE_CONFIG.get(service_id)
        if not config:
            raise SnapshotPublishError(f"服务不存在: id={service_id}")
        return config

    def _latest_common_trade_date(self, conn):
        row = conn.execute(
            """
            SELECT MAX(f.trade_date) AS trade_date
            FROM factor_values f
            JOIN market_features m
              ON m.trade_date = f.trade_date
            """
        ).fetchone()
        if not row or not row["trade_date"]:
            raise SnapshotPublishError("找不到 factor_values 与 market_features 的共同交易日")
        return row["trade_date"]

    def _latest_factor_version(self, conn, trade_date):
        row = conn.execute(
            """
            SELECT factor_version
            FROM factor_values
            WHERE trade_date = ?
            GROUP BY factor_version
            ORDER BY MAX(COALESCE(calc_time, '')) DESC, factor_version DESC
            LIMIT 1
            """,
            (trade_date,),
        ).fetchone()
        if not row or not row["factor_version"]:
            raise SnapshotPublishError(f"trade_date={trade_date} 无可用因子版本")
        return row["factor_version"]

    def _resolve_hs300_snapshot_date(self, conn, trade_date):
        row = conn.execute(
            "SELECT MAX(trade_date) AS trade_date FROM universe_hs300 WHERE trade_date <= ?",
            (trade_date,),
        ).fetchone()
        if not row or not row["trade_date"]:
            raise SnapshotPublishError(f"trade_date={trade_date} 找不到可用 HS300 成分快照")
        return row["trade_date"]

    def _load_expected_universe(self, conn, snapshot_trade_date):
        rows = conn.execute(
            """
            SELECT u.ts_code, COALESCE(s.name, u.ts_code) AS name
            FROM universe_hs300 u
            LEFT JOIN stock_basic s
              ON s.ts_code = u.ts_code
            WHERE u.trade_date = ?
            ORDER BY u.ts_code
            """,
            (snapshot_trade_date,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _load_market_snapshot(self, conn, trade_date, market_fields):
        cols = ", ".join(["benchmark_index_code"] + market_fields)
        row = conn.execute(
            f"SELECT {cols} FROM market_features WHERE trade_date = ?",
            (trade_date,),
        ).fetchone()
        if not row:
            raise SnapshotPublishError(f"trade_date={trade_date} 无市场特征数据")
        return dict(row)

    def _build_factor_case_sql(self, factor_names):
        return ",\n                ".join(
            [
                "MAX(CASE WHEN factor_name = '{name}' THEN factor_value END) AS {name}".format(
                    name=name
                )
                for name in factor_names
            ]
        )

    def _load_factor_rows(self, conn, trade_date, factor_version, factor_names):
        sql = f"""
            SELECT
                ts_code,
                {self._build_factor_case_sql(factor_names)}
            FROM factor_values
            WHERE trade_date = ?
              AND factor_version = ?
            GROUP BY ts_code
        """
        rows = conn.execute(sql, (trade_date, factor_version)).fetchall()
        return {row["ts_code"]: dict(row) for row in rows}

    @staticmethod
    def _market_fields_complete(market_snapshot, market_fields):
        for field in market_fields:
            if market_snapshot.get(field) is None:
                return False
        return True

    def build_snapshot_payload(self, conn, service_id, trade_date=None, factor_version=None):
        config = self._get_service_config(service_id)
        if not trade_date:
            trade_date = self._latest_common_trade_date(conn)
        if not factor_version:
            factor_version = self._latest_factor_version(conn, trade_date)

        hs300_snapshot_date = self._resolve_hs300_snapshot_date(conn, trade_date)
        universe_rows = self._load_expected_universe(conn, hs300_snapshot_date)
        market_snapshot = self._load_market_snapshot(conn, trade_date, config["market_fields"])
        factor_map = self._load_factor_rows(conn, trade_date, factor_version, config["factor_names"])
        if not self._market_fields_complete(market_snapshot, config["market_fields"]):
            raise SnapshotPublishError(f"trade_date={trade_date} 市场字段不完整，禁止发布")

        rows = []
        complete_count = 0
        for stock in universe_rows:
            row = {
                "ts_code": stock["ts_code"],
                "name": stock["name"],
                "trade_date": trade_date,
            }
            factor_row = factor_map.get(stock["ts_code"], {})
            for field in config["factor_names"]:
                row[field] = factor_row.get(field)
            for field in config["market_fields"]:
                row[field] = market_snapshot.get(field)
            if stock["ts_code"] in factor_map:
                complete_count += 1
            rows.append(row)

        expected_count = len(universe_rows)
        min_count = math.ceil(expected_count * config["min_completeness_ratio"])
        completeness_ratio = float(complete_count) / expected_count if expected_count else 0.0
        if expected_count == 0:
            raise SnapshotPublishError(f"trade_date={trade_date} 对应 HS300 股票池为空")
        if complete_count < min_count:
            raise SnapshotPublishError(
                "trade_date={trade_date} 完整率不足: expected={expected}, complete={complete}, "
                "threshold={threshold:.2%}".format(
                    trade_date=trade_date,
                    expected=expected_count,
                    complete=complete_count,
                    threshold=config["min_completeness_ratio"],
                )
            )

        return {
            "service_id": service_id,
            "service_name": config["service_name"],
            "trade_date": trade_date,
            "factor_version": factor_version,
            "benchmark_index_code": market_snapshot["benchmark_index_code"],
            "universe_name": config["universe_name"],
            "universe_snapshot_date": hs300_snapshot_date,
            "expected_count": expected_count,
            "record_count": len(rows),
            "complete_count": complete_count,
            "completeness_ratio": completeness_ratio,
            "rows": rows,
            "feature_variable_map": config["feature_variable_map"],
        }

    def publish_snapshot(self, service_id, trade_date=None, factor_version=None):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        snapshot_id = uuid.uuid4().hex[:16]

        with self._connect() as conn:
            payload = self.build_snapshot_payload(
                conn,
                service_id=service_id,
                trade_date=trade_date,
                factor_version=factor_version,
            )
            conn.execute("BEGIN")
            conn.execute(
                """
                INSERT INTO feature_service_snapshot_head (
                    snapshot_id,
                    service_id,
                    service_name,
                    trade_date,
                    factor_version,
                    benchmark_index_code,
                    universe_name,
                    universe_snapshot_date,
                    expected_count,
                    record_count,
                    complete_count,
                    completeness_ratio,
                    publish_status,
                    generated_at,
                    published_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    payload["service_id"],
                    payload["service_name"],
                    payload["trade_date"],
                    payload["factor_version"],
                    payload["benchmark_index_code"],
                    payload["universe_name"],
                    payload["universe_snapshot_date"],
                    payload["expected_count"],
                    payload["record_count"],
                    payload["complete_count"],
                    payload["completeness_ratio"],
                    "published",
                    now,
                    now,
                ),
            )

            row_sql = """
                INSERT INTO feature_service_snapshot_row (
                    snapshot_id,
                    service_id,
                    trade_date,
                    factor_version,
                    ts_code,
                    name,
                    net_asset_growth_rate,
                    total_profit_growth_rate,
                    parent_np_growth_rate,
                    roe_q,
                    roe_ytd,
                    roe_q_dt,
                    financing_cf_growth_rate,
                    bias10,
                    trix10,
                    cci10,
                    market_return_1d,
                    market_return_5d,
                    breadth_indicator,
                    sector_rotation_score,
                    vix_level
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            params = [
                (
                    snapshot_id,
                    payload["service_id"],
                    payload["trade_date"],
                    payload["factor_version"],
                    row["ts_code"],
                    row["name"],
                    row["net_asset_growth_rate"],
                    row["total_profit_growth_rate"],
                    row["parent_np_growth_rate"],
                    row["roe_q"],
                    row["roe_ytd"],
                    row["roe_q_dt"],
                    row["financing_cf_growth_rate"],
                    row["bias10"],
                    row["trix10"],
                    row["cci10"],
                    row["market_return_1d"],
                    row["market_return_5d"],
                    row["breadth_indicator"],
                    row["sector_rotation_score"],
                    row["vix_level"],
                )
                for row in payload["rows"]
            ]
            conn.executemany(row_sql, params)
            conn.commit()

        payload["snapshot_id"] = snapshot_id
        return payload

    def publish_history(self, service_id, start_date, end_date):
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT f.trade_date
                FROM factor_values f
                JOIN market_features m
                  ON m.trade_date = f.trade_date
                WHERE f.trade_date >= ?
                  AND f.trade_date <= ?
                ORDER BY f.trade_date
                """,
                (start_date, end_date),
            ).fetchall()
        results = []
        for row in rows:
            results.append(self.publish_snapshot(service_id=service_id, trade_date=row["trade_date"]))
        return results

    def export_history_csv(self, service_id, output_dir, start_date=None, end_date=None):
        os.makedirs(output_dir, exist_ok=True)
        where = ["service_id = ?", "publish_status = 'published'"]
        params = [service_id]
        if start_date:
            where.append("trade_date >= ?")
            params.append(start_date)
        if end_date:
            where.append("trade_date <= ?")
            params.append(end_date)

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT snapshot_id, trade_date, published_at
                FROM feature_service_snapshot_head
                WHERE {' AND '.join(where)}
                ORDER BY trade_date, published_at DESC, snapshot_id DESC
                """,
                params,
            ).fetchall()
            latest_by_trade_date = {}
            for row in rows:
                latest_by_trade_date.setdefault(row["trade_date"], dict(row))
            exported = []
            for trade_date in sorted(latest_by_trade_date.keys()):
                head = latest_by_trade_date[trade_date]
                out_path = os.path.join(
                    output_dir,
                    f"feature_snapshot_service{service_id}_{head['trade_date']}_{head['snapshot_id']}.csv",
                )
                rows = conn.execute(
                    """
                    SELECT *
                    FROM feature_service_snapshot_row
                    WHERE snapshot_id = ?
                    ORDER BY ts_code
                    """,
                    (head["snapshot_id"],),
                ).fetchall()
                if not rows:
                    continue
                with open(out_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=rows[0].keys())
                    writer.writeheader()
                    for row in rows:
                        writer.writerow(dict(row))
                exported.append(out_path)
        return exported


def parse_args():
    parser = argparse.ArgumentParser(description="生成、发布并导出对外特征快照")
    parser.add_argument("--db-path", default=DB_PATH, help="SQLite 数据库路径")
    subparsers = parser.add_subparsers(dest="command", required=True)

    publish_latest = subparsers.add_parser("publish-latest", help="发布最新共同交易日快照")
    publish_latest.add_argument("--service-id", type=int, default=1, help="服务 ID")

    publish_range = subparsers.add_parser("publish-range", help="按交易日范围发布历史快照")
    publish_range.add_argument("--service-id", type=int, default=1, help="服务 ID")
    publish_range.add_argument("--start-date", required=True, help="开始日期 YYYYMMDD")
    publish_range.add_argument("--end-date", required=True, help="结束日期 YYYYMMDD")

    export_csv = subparsers.add_parser("export-csv", help="导出已发布历史快照 CSV")
    export_csv.add_argument("--service-id", type=int, default=1, help="服务 ID")
    export_csv.add_argument("--output-dir", required=True, help="输出目录")
    export_csv.add_argument("--start-date", default=None, help="开始日期 YYYYMMDD")
    export_csv.add_argument("--end-date", default=None, help="结束日期 YYYYMMDD")

    return parser.parse_args()


def main():
    args = parse_args()
    publisher = FeatureSnapshotPublisher(db_path=args.db_path)

    if args.command == "publish-latest":
        result = publisher.publish_snapshot(service_id=args.service_id)
        summary = {
            "snapshot_id": result["snapshot_id"],
            "service_id": result["service_id"],
            "trade_date": result["trade_date"],
            "factor_version": result["factor_version"],
            "record_count": result["record_count"],
            "expected_count": result["expected_count"],
            "complete_count": result["complete_count"],
            "completeness_ratio": result["completeness_ratio"],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "publish-range":
        results = publisher.publish_history(
            service_id=args.service_id,
            start_date=args.start_date,
            end_date=args.end_date,
        )
        print(json.dumps({"published_count": len(results)}, ensure_ascii=False, indent=2))
        return

    if args.command == "export-csv":
        exported = publisher.export_history_csv(
            service_id=args.service_id,
            output_dir=args.output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
        )
        print(json.dumps({"exported_count": len(exported), "files": exported}, ensure_ascii=False, indent=2))
        return


if __name__ == "__main__":
    main()
