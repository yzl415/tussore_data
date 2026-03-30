#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""轻量对外特征导出 HTTP 服务。"""

import argparse
import json
import os
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from db_manager import DBManager, DB_PATH
from feature_api_config import SERVICE_CONFIG


class FeatureAPIError(Exception):
    def __init__(self, code, msg, http_status=200):
        super().__init__(msg)
        self.code = code
        self.msg = msg
        self.http_status = http_status


class FeatureExportService:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        DBManager(db_path=db_path).close()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _first_value(payload, key):
        value = payload.get(key)
        if isinstance(value, list):
            return value[0] if value else None
        return value

    def _get_service_config(self, service_id):
        config = SERVICE_CONFIG.get(service_id)
        if not config:
            raise FeatureAPIError(404, f"服务不存在: id={service_id}", http_status=404)
        return config

    def _latest_published_snapshot(self, conn, service_id):
        row = conn.execute(
            """
            SELECT
                snapshot_id,
                trade_date,
                factor_version,
                benchmark_index_code,
                record_count
            FROM feature_service_snapshot_head
            WHERE service_id = ?
              AND publish_status = 'published'
            ORDER BY published_at DESC, snapshot_id DESC
            LIMIT 1
            """,
            (service_id,),
        ).fetchone()
        if not row:
            raise FeatureAPIError(4041, "无已发布快照", http_status=404)
        return dict(row)

    def _query_snapshot_rows(self, conn, snapshot_id):
        rows = conn.execute(
            """
            SELECT
                ts_code,
                name,
                trade_date,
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
            FROM feature_service_snapshot_row
            WHERE snapshot_id = ?
            ORDER BY ts_code
            """,
            (snapshot_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _history_summary(self, conn, service_id):
        row = conn.execute(
            """
            WITH ranked AS (
                SELECT
                    snapshot_id,
                    trade_date,
                    record_count,
                    ROW_NUMBER() OVER (
                        PARTITION BY trade_date
                        ORDER BY published_at DESC, snapshot_id DESC
                    ) AS rn
                FROM feature_service_snapshot_head
                WHERE service_id = ?
                  AND publish_status = 'published'
            )
            SELECT
                COUNT(*) AS snapshot_count,
                MIN(trade_date) AS start_trade_date,
                MAX(trade_date) AS end_trade_date,
                SUM(record_count) AS record_count
            FROM ranked
            WHERE rn = 1
            """,
            (service_id,),
        ).fetchone()
        if not row or not row["snapshot_count"]:
            raise FeatureAPIError(4041, "无已发布历史快照", http_status=404)
        return dict(row)

    def _query_history_rows(self, conn, service_id):
        rows = conn.execute(
            """
            WITH latest_head AS (
                SELECT snapshot_id, trade_date
                FROM (
                    SELECT
                        snapshot_id,
                        trade_date,
                        ROW_NUMBER() OVER (
                            PARTITION BY trade_date
                            ORDER BY published_at DESC, snapshot_id DESC
                        ) AS rn
                    FROM feature_service_snapshot_head
                    WHERE service_id = ?
                      AND publish_status = 'published'
                )
                WHERE rn = 1
            )
            SELECT
                r.ts_code,
                r.name,
                r.trade_date,
                r.net_asset_growth_rate,
                r.total_profit_growth_rate,
                r.parent_np_growth_rate,
                r.roe_q,
                r.roe_ytd,
                r.roe_q_dt,
                r.financing_cf_growth_rate,
                r.bias10,
                r.trix10,
                r.cci10,
                r.market_return_1d,
                r.market_return_5d,
                r.breadth_indicator,
                r.sector_rotation_score,
                r.vix_level
            FROM feature_service_snapshot_row r
            JOIN latest_head h
              ON h.snapshot_id = r.snapshot_id
            ORDER BY r.trade_date, r.ts_code
            """,
            (service_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def build_response_data(self, service_id, payload=None):
        payload = payload or {}
        config = self._get_service_config(service_id)
        response_mode = config.get("response_mode", "latest")
        source_service_id = config.get("source_service_id", service_id)

        with self._connect() as conn:
            latest_snapshot = self._latest_published_snapshot(conn, source_service_id)
            if response_mode == "history":
                summary = self._history_summary(conn, source_service_id)
                rows = self._query_history_rows(conn, source_service_id)
                return {
                    "service_id": service_id,
                    "trade_date": latest_snapshot["trade_date"],
                    "factor_version": latest_snapshot["factor_version"],
                    "benchmark_index_code": latest_snapshot["benchmark_index_code"],
                    "record_count": summary["record_count"],
                    "start_trade_date": summary["start_trade_date"],
                    "end_trade_date": summary["end_trade_date"],
                    "snapshot_count": summary["snapshot_count"],
                    "feature_value_list": rows,
                    "feature_variable_map": config["feature_variable_map"],
                }

            rows = self._query_snapshot_rows(conn, latest_snapshot["snapshot_id"])
            return {
                "service_id": service_id,
                "trade_date": latest_snapshot["trade_date"],
                "factor_version": latest_snapshot["factor_version"],
                "benchmark_index_code": latest_snapshot["benchmark_index_code"],
                "record_count": latest_snapshot["record_count"],
                "feature_value_list": rows,
                "feature_variable_map": config["feature_variable_map"],
            }


class FeatureAPIHandler(BaseHTTPRequestHandler):
    service = FeatureExportService()

    def _write_json(self, http_status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(http_status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        content_length = int(self.headers.get("Content-Length", "0") or 0)
        if content_length <= 0:
            return {}
        body = self.rfile.read(content_length)
        if not body:
            return {}
        try:
            return json.loads(body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise FeatureAPIError(400, f"请求体不是合法 JSON: {exc}", http_status=400) from exc

    def _handle_query(self, payload):
        raw_service_id = payload.get("id")
        if raw_service_id is None or raw_service_id == "":
            raise FeatureAPIError(400, "参数错误: 缺少 id", http_status=400)
        try:
            service_id = int(raw_service_id)
        except (TypeError, ValueError) as exc:
            raise FeatureAPIError(400, "参数错误: id 必须为整数", http_status=400) from exc

        data = self.service.build_response_data(service_id=service_id, payload=payload)
        return {"code": 200, "msg": "请求成功", "data": data}

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._write_json(200, {"code": 200, "msg": "ok", "data": {"db_path": os.path.basename(DB_PATH)}})
            return

        if parsed.path != "/api/feature-service/query":
            self._write_json(404, {"code": 404, "msg": "接口不存在", "data": None})
            return

        payload = {k: v[0] if len(v) == 1 else v for k, v in parse_qs(parsed.query).items()}
        try:
            self._write_json(200, self._handle_query(payload))
        except FeatureAPIError as exc:
            self._write_json(exc.http_status, {"code": exc.code, "msg": exc.msg, "data": None})
        except Exception as exc:
            self._write_json(500, {"code": 500, "msg": f"系统异常: {exc}", "data": None})

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/feature-service/query":
            self._write_json(404, {"code": 404, "msg": "接口不存在", "data": None})
            return

        try:
            payload = self._read_json_body()
            self._write_json(200, self._handle_query(payload))
        except FeatureAPIError as exc:
            self._write_json(exc.http_status, {"code": exc.code, "msg": exc.msg, "data": None})
        except Exception as exc:
            self._write_json(500, {"code": 500, "msg": f"系统异常: {exc}", "data": None})

    def log_message(self, format, *args):
        return


def main():
    parser = argparse.ArgumentParser(description="启动对外特征导出 API 服务")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址")
    parser.add_argument("--port", type=int, default=8000, help="监听端口")
    parser.add_argument("--db-path", default=DB_PATH, help="SQLite 数据库路径")
    args = parser.parse_args()

    FeatureAPIHandler.service = FeatureExportService(db_path=args.db_path)
    server = ThreadingHTTPServer((args.host, args.port), FeatureAPIHandler)
    print(f"feature api listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
