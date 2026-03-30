#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按交易日计算市场特征并落库。"""

import argparse
import math
import os
import sqlite3
from collections import defaultdict, deque
from datetime import datetime


DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tushare_data.db")


def _safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _avg(values):
    if not values:
        return None
    return sum(values) / len(values)


class MarketFeatureCalculator:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self._create_table()

    def close(self):
        self.conn.close()

    def _create_table(self):
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS market_features (
                trade_date TEXT PRIMARY KEY,
                benchmark_index_code TEXT NOT NULL DEFAULT '399300.SZ',
                market_return_1d REAL,
                market_return_5d REAL,
                breadth_indicator REAL,
                sector_rotation_score REAL,
                vix_level REAL,
                definition_version TEXT DEFAULT 'v1',
                calc_time TEXT
            )
            """
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_market_features_benchmark "
            "ON market_features(benchmark_index_code)"
        )
        self.conn.commit()

    def _calc_index_features(self, benchmark_index_code, vix_lookback_days):
        rows = self.conn.execute(
            """
            SELECT trade_date, close, pct_chg
            FROM index_daily
            WHERE ts_code = ?
            ORDER BY trade_date
            """,
            (benchmark_index_code,),
        ).fetchall()
        if not rows:
            raise ValueError(f"index_daily 表中没有指数 {benchmark_index_code} 的数据")

        out = {}
        close_hist = []
        ret_hist = deque()
        ret_sum = 0.0
        ret_sq_sum = 0.0
        prev_close = None

        for trade_date, close_raw, pct_chg_raw in rows:
            close = _safe_float(close_raw)
            pct_chg = _safe_float(pct_chg_raw)
            ret_1d = pct_chg / 100.0 if pct_chg is not None else None
            if ret_1d is None and prev_close not in (None, 0) and close is not None:
                ret_1d = close / prev_close - 1.0

            close_hist.append(close)
            ret_5d = None
            if len(close_hist) >= 6:
                base_close = close_hist[-6]
                if base_close not in (None, 0) and close is not None:
                    ret_5d = close / base_close - 1.0

            vix_level = None
            if ret_1d is not None:
                ret_hist.append(ret_1d)
                ret_sum += ret_1d
                ret_sq_sum += ret_1d * ret_1d
                if len(ret_hist) > vix_lookback_days:
                    old = ret_hist.popleft()
                    ret_sum -= old
                    ret_sq_sum -= old * old
                if len(ret_hist) == vix_lookback_days:
                    mean = ret_sum / vix_lookback_days
                    var = max(ret_sq_sum / vix_lookback_days - mean * mean, 0.0)
                    vix_level = math.sqrt(var) * math.sqrt(252.0) * 100.0

            out[trade_date] = {
                "benchmark_index_code": benchmark_index_code,
                "market_return_1d": ret_1d,
                "market_return_5d": ret_5d,
                "vix_level": vix_level,
            }
            prev_close = close
        return out

    def _calc_breadth_indicator(self):
        rows = self.conn.execute(
            """
            SELECT
                trade_date,
                AVG(
                    CASE
                        WHEN pct_chg IS NULL THEN NULL
                        WHEN pct_chg > 0 THEN 1.0
                        ELSE 0.0
                    END
                ) AS breadth_indicator
            FROM daily
            GROUP BY trade_date
            ORDER BY trade_date
            """
        ).fetchall()
        return {trade_date: _safe_float(value) for trade_date, value in rows}

    def _calc_sector_rotation_score(self, lookback_days):
        rows = self.conn.execute(
            """
            SELECT
                s.industry,
                d.trade_date,
                AVG(d.pct_chg / 100.0) AS industry_ret_1d
            FROM daily d
            JOIN stock_basic s
              ON d.ts_code = s.ts_code
            WHERE s.industry IS NOT NULL
              AND TRIM(s.industry) <> ''
              AND d.pct_chg IS NOT NULL
            GROUP BY s.industry, d.trade_date
            ORDER BY s.industry, d.trade_date
            """
        ).fetchall()

        date_to_values = defaultdict(list)
        current_industry = None
        log_hist = deque()
        log_sum = 0.0

        for industry, trade_date, ret_raw in rows:
            if industry != current_industry:
                current_industry = industry
                log_hist.clear()
                log_sum = 0.0

            ret_1d = _safe_float(ret_raw)
            if ret_1d is None:
                continue
            ret_1d = max(ret_1d, -0.999999)
            log_ret = math.log1p(ret_1d)

            log_hist.append(log_ret)
            log_sum += log_ret
            if len(log_hist) > lookback_days:
                log_sum -= log_hist.popleft()

            if len(log_hist) == lookback_days:
                date_to_values[trade_date].append(math.exp(log_sum) - 1.0)

        out = {}
        for trade_date, values in date_to_values.items():
            vals = sorted(v for v in values if v is not None)
            if len(vals) < 5:
                out[trade_date] = None
                continue
            bucket = max(1, math.ceil(len(vals) * 0.2))
            bottom = vals[:bucket]
            top = vals[-bucket:]
            out[trade_date] = _avg(top) - _avg(bottom)
        return out

    def compute_market_features(
        self,
        benchmark_index_code="399300.SZ",
        sector_lookback_days=20,
        vix_lookback_days=20,
        definition_version="v1",
    ):
        index_features = self._calc_index_features(benchmark_index_code, vix_lookback_days)
        breadth_map = self._calc_breadth_indicator()
        sector_map = self._calc_sector_rotation_score(sector_lookback_days)

        calc_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rows = []
        for trade_date in sorted(index_features.keys()):
            base = index_features[trade_date]
            rows.append(
                (
                    trade_date,
                    base["benchmark_index_code"],
                    base["market_return_1d"],
                    base["market_return_5d"],
                    breadth_map.get(trade_date),
                    sector_map.get(trade_date),
                    base["vix_level"],
                    definition_version,
                    calc_time,
                )
            )
        return rows

    def save_market_features(self, rows):
        if not rows:
            return 0
        self.conn.executemany(
            """
            INSERT OR REPLACE INTO market_features (
                trade_date,
                benchmark_index_code,
                market_return_1d,
                market_return_5d,
                breadth_indicator,
                sector_rotation_score,
                vix_level,
                definition_version,
                calc_time
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        self.conn.commit()
        return len(rows)

    def backfill_market_features(
        self,
        benchmark_index_code="399300.SZ",
        sector_lookback_days=20,
        vix_lookback_days=20,
        definition_version="v1",
    ):
        rows = self.compute_market_features(
            benchmark_index_code=benchmark_index_code,
            sector_lookback_days=sector_lookback_days,
            vix_lookback_days=vix_lookback_days,
            definition_version=definition_version,
        )
        saved = self.save_market_features(rows)
        print(
            f"market_features 回填完成: 指数={benchmark_index_code}, "
            f"交易日={rows[0][0]}~{rows[-1][0]}, 保存 {saved} 条记录"
        )
        return rows


def parse_args():
    parser = argparse.ArgumentParser(description="计算并回填市场特征")
    parser.add_argument("--db-path", default=DB_PATH, help="SQLite 数据库路径")
    parser.add_argument("--benchmark-index-code", default="399300.SZ", help="市场基准指数代码")
    parser.add_argument("--sector-lookback-days", type=int, default=20, help="行业轮动回看交易日")
    parser.add_argument("--vix-lookback-days", type=int, default=20, help="波动率代理回看交易日")
    parser.add_argument("--definition-version", default="v1", help="特征定义版本")
    return parser.parse_args()


def main():
    args = parse_args()
    calc = MarketFeatureCalculator(db_path=args.db_path)
    try:
        calc.backfill_market_features(
            benchmark_index_code=args.benchmark_index_code,
            sector_lookback_days=args.sector_lookback_days,
            vix_lookback_days=args.vix_lookback_days,
            definition_version=args.definition_version,
        )
    finally:
        calc.close()


if __name__ == "__main__":
    main()
