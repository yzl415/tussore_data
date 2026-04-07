#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""准备 A 股 500 股票池的 P0 基础数据，不做特征计算。"""

import argparse
import json
import os
import sys

from data_downloader import DataDownloader
from db_runtime import DEFAULT_DB_PATH, connect_db
from select_a_share_universe import AShareUniverseSelector


def _enable_live_stdout():
    try:
        sys.stdout.reconfigure(line_buffering=True, write_through=True)
    except Exception:
        pass
    try:
        sys.stderr.reconfigure(line_buffering=True, write_through=True)
    except Exception:
        pass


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
    parser = argparse.ArgumentParser(description="准备 A 股 500 股票池 P0 基础数据")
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
    parser.add_argument("--no-full-market-daily", action="store_true", help="不拉全市场 daily，改为仅拉 500 股票")
    parser.add_argument("--no-full-market-daily-basic", action="store_true", help="不拉全市场 daily_basic，改为仅拉 500 股票")
    parser.add_argument("--include-concept", action="store_true", help="拉取 Tushare 概念板块与成分")
    parser.add_argument("--concept-limit", type=int, default=None, help="限制概念板块数量，默认不限制")
    parser.add_argument("--include-limit-pools", action="store_true", help="拉取 AKShare 涨停池和跌停池")
    parser.add_argument("--limit-pool-max-trade-dates", type=int, default=None, help="限制涨跌停池拉取交易日数量")
    parser.add_argument("--include-news", action="store_true", help="拉取个股新闻原始表，默认关闭")
    parser.add_argument("--news-stock-limit", type=int, default=None, help="新闻拉取股票数上限，默认全股票池")
    parser.add_argument("--news-request-interval", type=float, default=5.0, help="新闻请求间隔秒数，默认 5.0")
    parser.add_argument("--news-cooldown-every", type=int, default=5, help="每请求多少只股票后冷却一次，默认 5")
    parser.add_argument("--news-cooldown-seconds", type=float, default=20.0, help="新闻冷却秒数，默认 20")
    return parser.parse_args()


def main():
    _enable_live_stdout()
    args = parse_args()
    if not args.token:
        raise SystemExit("请先通过 --token 或环境变量 TUSHARE_TOKEN 提供 token")

    print("=" * 60, flush=True)
    print("准备 A 股 500 股票池 P0 基础数据", flush=True)
    print(f"数据库: {args.db_path}", flush=True)
    print(f"起始日期: {args.start_date}", flush=True)
    print(f"选股快照日: {args.snapshot_date or '自动解析最新交易日'}", flush=True)
    print(f"目标股票数: {args.total_count}", flush=True)
    print(f"高风险占比: {args.high_risk_ratio}", flush=True)
    print(
        "额外数据: "
        f"concept={'Y' if args.include_concept else 'N'}, "
        f"limit_pools={'Y' if args.include_limit_pools else 'N'}, "
        f"news={'Y' if args.include_news else 'N'}",
        flush=True,
    )
    print("=" * 60, flush=True)

    downloader = DataDownloader(
        token=args.token,
        db_path=args.db_path,
        request_interval=args.request_interval,
    )
    selector = AShareUniverseSelector(db_path=args.db_path)

    try:
        print("[1/4] 初始化基础主数据...", flush=True)
        downloader.download_stock_basic()
        downloader.download_trade_cal(args.start_date)

        print("[2/4] 解析选股快照并补最新 daily_basic...", flush=True)
        snapshot_date = _resolve_snapshot_date(args.db_path, args.snapshot_date)
        seeded_daily_basic = _bootstrap_latest_daily_basic(downloader, args.db_path, snapshot_date)
        print(
            f"  snapshot_date={snapshot_date}, seeded_latest_daily_basic_rows={seeded_daily_basic}",
            flush=True,
        )

        print("[3/4] 生成 A 股 500 股票池...", flush=True)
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
        print(
            "  选股完成: "
            f"selected={len(stock_codes)}, "
            f"high_risk={selection['high_risk_count']}, "
            f"defensive={selection['defensive_count']}, "
            f"fallback={selection['fallback_count']}",
            flush=True,
        )

        print("[4/4] 下载 P0 原始表...", flush=True)
        downloader.download_p0_base_data_for_universe(
            stock_codes=stock_codes,
            start_date=args.start_date,
            benchmark_index_code=args.benchmark_index_code,
            universe_name=args.universe_name,
            snapshot_date=snapshot_date,
            include_full_market_daily=not args.no_full_market_daily,
            include_full_market_daily_basic=not args.no_full_market_daily_basic,
            include_index_classify=True,
            include_concept=args.include_concept,
            concept_limit=args.concept_limit,
            include_news=args.include_news,
            news_stock_limit=args.news_stock_limit,
            include_limit_pools=args.include_limit_pools,
            limit_pool_max_trade_dates=args.limit_pool_max_trade_dates,
            news_request_interval=args.news_request_interval,
            news_cooldown_every=args.news_cooldown_every,
            news_cooldown_seconds=args.news_cooldown_seconds,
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
                    "full_market_daily": not args.no_full_market_daily,
                    "full_market_daily_basic": not args.no_full_market_daily_basic,
                    "include_concept": args.include_concept,
                    "include_limit_pools": args.include_limit_pools,
                    "include_news": args.include_news,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    finally:
        selector.close()
        downloader.close()


if __name__ == "__main__":
    main()
