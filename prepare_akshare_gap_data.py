#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仅补缺口原始表，不重跑 Tushare 主链路。"""

import argparse
import json
import os
import sys

from data_downloader import DataDownloader
from db_runtime import DEFAULT_DB_PATH, connect_db


def _enable_live_stdout():
    try:
        sys.stdout.reconfigure(line_buffering=True, write_through=True)
    except Exception:
        pass
    try:
        sys.stderr.reconfigure(line_buffering=True, write_through=True)
    except Exception:
        pass


def _load_universe_stock_codes(db_path, universe_name):
    conn = connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT ts_code
            FROM universe_members
            WHERE universe_name = ?
            ORDER BY snapshot_date DESC, ts_code
            """,
            (universe_name,),
        ).fetchall()
        if not rows:
            return []
        seen = set()
        out = []
        for (ts_code,) in rows:
            if ts_code in seen:
                continue
            seen.add(ts_code)
            out.append(ts_code)
        return out
    finally:
        conn.close()


def parse_args():
    parser = argparse.ArgumentParser(description="仅补缺口原始表")
    parser.add_argument("--db-path", default=DEFAULT_DB_PATH, help="目标数据库连接，默认 MySQL")
    parser.add_argument("--token", default=os.getenv("TUSHARE_TOKEN", "dummy"), help="Tushare Token，占位即可")
    parser.add_argument("--start-date", default="20250401", help="开始日期 YYYYMMDD")
    parser.add_argument("--snapshot-date", default=None, help="概念成分快照日 YYYYMMDD，默认取数据库最新交易日")
    parser.add_argument("--universe-name", default="a_share_mix_500", help="股票池名称，用于新闻抓取")
    parser.add_argument("--request-interval", type=float, default=0.3, help="基础请求间隔秒数")
    parser.add_argument("--include-concept", action="store_true", help="补 Tushare 概念板块和概念成分")
    parser.add_argument("--concept-limit", type=int, default=None, help="限制概念板块数量")
    parser.add_argument("--include-limit-pools", action="store_true", help="补涨停池和跌停池")
    parser.add_argument("--limit-pool-max-trade-dates", type=int, default=None, help="限制涨跌停池交易日数量")
    parser.add_argument("--include-news", action="store_true", help="补个股新闻")
    parser.add_argument("--news-stock-limit", type=int, default=None, help="新闻股票数量上限")
    parser.add_argument("--news-request-interval", type=float, default=5.0, help="新闻请求间隔秒数，默认 5.0")
    parser.add_argument("--news-cooldown-every", type=int, default=5, help="每请求多少只股票后冷却一次，默认 5")
    parser.add_argument("--news-cooldown-seconds", type=float, default=20.0, help="新闻冷却秒数，默认 20")
    return parser.parse_args()


def main():
    _enable_live_stdout()
    args = parse_args()

    print("=" * 60, flush=True)
    print("仅补缺口原始表", flush=True)
    print(f"数据库: {args.db_path}", flush=True)
    print(f"开始日期: {args.start_date}", flush=True)
    print(
        "任务开关: "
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
    try:
        if args.include_concept:
            print("[1] 补概念板块与成分（Tushare）...", flush=True)
            snapshot_date = args.snapshot_date
            if not snapshot_date:
                conn = connect_db(args.db_path)
                try:
                    row = conn.execute(
                        """
                        SELECT MAX(cal_date)
                        FROM trade_cal
                        WHERE is_open = 1
                        """
                    ).fetchone()
                    snapshot_date = row[0] if row and row[0] else None
                finally:
                    conn.close()
            if not snapshot_date:
                raise SystemExit("无法解析 snapshot_date，请先确保 trade_cal 已入库或显式传 --snapshot-date")
            downloader.download_concept_board(
                start_date=args.start_date,
                end_date=snapshot_date,
                snapshot_date=snapshot_date,
            )
            downloader.download_concept_members(
                snapshot_date=snapshot_date,
                concept_limit=args.concept_limit,
            )

        if args.include_limit_pools:
            print("[2] 补涨停池与跌停池...", flush=True)
            downloader.download_limit_up_pool_by_date(
                start_date=args.start_date,
                max_trade_dates=args.limit_pool_max_trade_dates,
            )
            downloader.download_limit_down_pool_by_date(
                start_date=args.start_date,
                max_trade_dates=args.limit_pool_max_trade_dates,
            )

        if args.include_news:
            print("[3] 补个股新闻...", flush=True)
            stock_codes = _load_universe_stock_codes(args.db_path, args.universe_name)
            if not stock_codes:
                raise SystemExit(
                    f"数据库中未找到股票池 {args.universe_name} 的成员，请先完成选股并落库"
                )
            effective_limit = args.news_stock_limit if args.news_stock_limit is not None else len(stock_codes)
            downloader.download_security_news_by_stock(
                stock_codes=stock_codes,
                stock_limit=effective_limit,
                request_interval=args.news_request_interval,
                cooldown_every=args.news_cooldown_every,
                cooldown_seconds=args.news_cooldown_seconds,
            )

        downloader.print_summary()
        print(
            json.dumps(
                {
                    "db_path": args.db_path,
                    "include_concept": args.include_concept,
                    "include_limit_pools": args.include_limit_pools,
                    "include_news": args.include_news,
                },
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
    finally:
        downloader.close()


if __name__ == "__main__":
    main()
