#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键构建 A 股 80/20 混合股票池新数据库。"""

import argparse
import json
import os

from build_quant_universe_tables import QuantUniverseBuilder
from data_downloader import DataDownloader
from db_runtime import DEFAULT_DB_PATH, connect_db
from market_feature_pipeline import MarketFeatureCalculator
from select_a_share_universe import AShareUniverseSelector


def _resolve_snapshot_date(db_path, snapshot_date=None):
    if snapshot_date:
        return snapshot_date
    conn = connect_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT MAX(cal_date)
            FROM trade_cal
            WHERE is_open = 1
            """
        ).fetchone()
        if not row or not row[0]:
            raise ValueError("trade_cal 为空，无法确定 snapshot_date")
        return row[0]
    finally:
        conn.close()


def _bootstrap_latest_daily_basic(downloader, db_path, snapshot_date):
    conn = connect_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM daily_basic
            WHERE trade_date = ?
            """,
            (snapshot_date,),
        ).fetchone()
        if row and row[0]:
            return row[0]
    finally:
        conn.close()

    df = downloader._request_with_retry(downloader.client.get_daily_basic, trade_date=snapshot_date)
    if df is None or df.empty:
        return 0
    return downloader.db.save_df(df, "daily_basic")


def parse_args():
    parser = argparse.ArgumentParser(description="构建 A 股 80/20 主题混合新数据库")
    parser.add_argument("--db-path", default=DEFAULT_DB_PATH, help="目标数据库连接，默认 MySQL")
    parser.add_argument("--token", default=os.getenv("TUSHARE_TOKEN"), help="Tushare Token")
    parser.add_argument("--start-date", default="20230101", help="历史下载起点 YYYYMMDD")
    parser.add_argument("--snapshot-date", default=None, help="选股快照日 YYYYMMDD，默认最新交易日")
    parser.add_argument("--universe-name", default="a_share_mix_500", help="股票池名称")
    parser.add_argument("--universe-label", default="A股80科技20防御500", help="股票池展示名称")
    parser.add_argument("--total-count", type=int, default=500, help="目标股票数")
    parser.add_argument("--high-risk-ratio", type=float, default=0.8, help="高风险科技占比")
    parser.add_argument("--benchmark-index-code", default="000985.CSI", help="基准指数代码")
    parser.add_argument("--min-list-days", type=int, default=180, help="上市至少多少天")
    parser.add_argument("--request-interval", type=float, default=0.3, help="请求间隔秒数")
    return parser.parse_args()


def main():
    args = parse_args()
    if not args.token:
        raise SystemExit("请先通过 --token 或环境变量 TUSHARE_TOKEN 提供 token")

    downloader = DataDownloader(
        token=args.token,
        db_path=args.db_path,
        request_interval=args.request_interval,
    )
    selector = AShareUniverseSelector(db_path=args.db_path)
    market_calc = MarketFeatureCalculator(db_path=args.db_path)
    builder = QuantUniverseBuilder(db_path=args.db_path)

    try:
        downloader.download_stock_basic()
        downloader.download_trade_cal(args.start_date)

        snapshot_date = _resolve_snapshot_date(args.db_path, args.snapshot_date)
        seeded_daily_basic = _bootstrap_latest_daily_basic(downloader, args.db_path, snapshot_date)

        selection = selector.select_universe(
            universe_name=args.universe_name,
            universe_label=args.universe_label,
            snapshot_date=snapshot_date,
            total_count=args.total_count,
            high_risk_ratio=args.high_risk_ratio,
            benchmark_index_code=args.benchmark_index_code,
            min_list_days=args.min_list_days,
            selection_rule={"seeded_latest_daily_basic_rows": seeded_daily_basic},
        )
        stock_codes = selection["members"]["ts_code"].tolist()

        downloader.download_custom_universe_fast(
            stock_codes=stock_codes,
            start_date=args.start_date,
            benchmark_index_code=args.benchmark_index_code,
            universe_name=args.universe_name,
            refresh_basics=False,
        )

        market_rows = market_calc.compute_market_features(
            benchmark_index_code=args.benchmark_index_code,
            definition_version="a500_v1",
        )
        market_saved = market_calc.save_market_features(market_rows)

        build_result = builder.build(
            universe_name=args.universe_name,
            benchmark_index_code=args.benchmark_index_code,
        )

        print(
            json.dumps(
                {
                    "db_path": args.db_path,
                    "snapshot_date": snapshot_date,
                    "universe_name": args.universe_name,
                    "selected_count": len(stock_codes),
                    "high_risk_count": selection["high_risk_count"],
                    "defensive_count": selection["defensive_count"],
                    "fallback_count": selection["fallback_count"],
                    "market_features_saved": market_saved,
                    "standard_tables": build_result["table_rows"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    finally:
        builder.close()
        market_calc.close()
        selector.close()
        downloader.close()


if __name__ == "__main__":
    main()
