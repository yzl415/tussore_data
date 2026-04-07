#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定时同步入口：先检查库内最新日期缺口，再按缺口补齐。"""

import argparse
import json
import os
from datetime import datetime, timedelta

from data_downloader import DataDownloader
from db_runtime import DEFAULT_DB_PATH, connect_db
from select_a_share_universe import AShareUniverseSelector


WORKFLOW_TABLES = {
    "quant-gap": [
        ("moneyflow", "trade_date"),
        ("moneyflow_hsgt", "trade_date"),
    ],
    "all": [
        ("daily", "trade_date"),
        ("daily_basic", "trade_date"),
        ("adj_factor", "trade_date"),
        ("moneyflow", "trade_date"),
        ("moneyflow_hsgt", "trade_date"),
        ("universe_hs300", "trade_date"),
        ("index_daily", "trade_date"),
        ("suspend_d", "trade_date"),
        ("stk_limit", "trade_date"),
    ],
    "hs300-fast": [
        ("universe_hs300", "trade_date"),
        ("index_daily", "trade_date"),
        ("daily", "trade_date"),
        ("daily_basic", "trade_date"),
        ("adj_factor", "trade_date"),
        ("moneyflow", "trade_date"),
        ("moneyflow_hsgt", "trade_date"),
        ("suspend_d", "trade_date"),
        ("stk_limit", "trade_date"),
    ],
}


def _minus_days(date_str, days):
    dt = datetime.strptime(date_str, "%Y%m%d")
    return (dt - timedelta(days=days)).strftime("%Y%m%d")


def _max_date(a, b):
    if not a:
        return b
    if not b:
        return a
    return max(a, b)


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


def _refresh_trade_cal(downloader, bootstrap_start_date, lookback_days):
    latest_trade_cal = downloader.db.get_max_date("trade_cal", date_col="cal_date")
    refresh_start = bootstrap_start_date
    if latest_trade_cal:
        refresh_start = _max_date(bootstrap_start_date, _minus_days(latest_trade_cal, lookback_days))
    print(
        "[Precheck] 刷新交易日历: "
        f"latest_in_db={latest_trade_cal or 'EMPTY'}, refresh_start={refresh_start}"
    )
    downloader.download_trade_cal(refresh_start)


def _get_latest_open_trade_date(db_path, asof_date):
    conn = connect_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT MAX(cal_date)
            FROM trade_cal
            WHERE is_open = 1 AND cal_date <= ?
            """,
            (asof_date,),
        ).fetchone()
        return row[0] if row and row[0] else None
    finally:
        conn.close()


def _inspect_table_gap(db_path, table_name, date_col, target_trade_date, bootstrap_start_date):
    conn = connect_db(db_path)
    try:
        try:
            row = conn.execute(f"SELECT MAX({date_col}) FROM {table_name}").fetchone()
            latest_date = row[0] if row and row[0] else None
        except Exception:
            latest_date = None

        if not target_trade_date:
            return {
                "table": table_name,
                "date_col": date_col,
                "latest_date": latest_date,
                "lag_natural_days": None,
                "lag_trade_days": 0,
                "first_missing_trade_date": None,
            }

        if latest_date:
            lag_natural_days = max(
                0,
                (datetime.strptime(target_trade_date, "%Y%m%d") - datetime.strptime(latest_date, "%Y%m%d")).days,
            )
            row = conn.execute(
                """
                SELECT COUNT(*), MIN(cal_date)
                FROM trade_cal
                WHERE is_open = 1
                  AND cal_date > ?
                  AND cal_date <= ?
                """,
                (latest_date, target_trade_date),
            ).fetchone()
        else:
            lag_natural_days = (
                datetime.strptime(target_trade_date, "%Y%m%d") - datetime.strptime(bootstrap_start_date, "%Y%m%d")
            ).days
            row = conn.execute(
                """
                SELECT COUNT(*), MIN(cal_date)
                FROM trade_cal
                WHERE is_open = 1
                  AND cal_date >= ?
                  AND cal_date <= ?
                """,
                (bootstrap_start_date, target_trade_date),
            ).fetchone()

        lag_trade_days = int(row[0] or 0) if row else 0
        first_missing_trade_date = row[1] if row and row[1] else None
        return {
            "table": table_name,
            "date_col": date_col,
            "latest_date": latest_date,
            "lag_natural_days": lag_natural_days,
            "lag_trade_days": lag_trade_days,
            "first_missing_trade_date": first_missing_trade_date,
        }
    finally:
        conn.close()


def _build_workflow_specs(args):
    specs = list(WORKFLOW_TABLES.get(args.workflow, []))
    if args.workflow == "p0-base":
        specs.extend(
            [
                ("index_daily", "trade_date"),
                ("daily", "trade_date"),
                ("daily_basic", "trade_date"),
                ("adj_factor", "trade_date"),
                ("moneyflow", "trade_date"),
                ("moneyflow_hsgt", "trade_date"),
            ]
        )
        if args.include_concept:
            specs.append(("concept_daily", "trade_date"))
        if args.include_limit_pools:
            specs.append(("limit_up_pool", "trade_date"))
            specs.append(("limit_down_pool", "trade_date"))
    seen = set()
    deduped = []
    for item in specs:
        if item in seen:
            continue
        deduped.append(item)
        seen.add(item)
    return deduped


def _inspect_workflow(db_path, workflow_specs, target_trade_date, bootstrap_start_date):
    details = [
        _inspect_table_gap(
            db_path=db_path,
            table_name=table_name,
            date_col=date_col,
            target_trade_date=target_trade_date,
            bootstrap_start_date=bootstrap_start_date,
        )
        for table_name, date_col in workflow_specs
    ]
    effective_start_date = None
    max_lag_trade_days = 0
    for item in details:
        if item["lag_trade_days"] > max_lag_trade_days:
            max_lag_trade_days = item["lag_trade_days"]
        first_missing = item["first_missing_trade_date"]
        if first_missing:
            effective_start_date = first_missing if not effective_start_date else min(effective_start_date, first_missing)
    return details, effective_start_date, max_lag_trade_days


def _run_quant_gap(downloader, start_date, args):
    downloader.download_quant_gap(
        start_date=start_date,
        include_news=args.include_news,
        news_stock_limit=args.news_stock_limit or 20,
    )


def _run_all(downloader, start_date, _args):
    downloader.download_all(start_date=start_date)


def _run_hs300_fast(downloader, start_date, _args):
    downloader.download_hs300_fast(start_date=start_date)


def _run_p0_base(downloader, start_date, args):
    selector = AShareUniverseSelector(db_path=args.db_path)
    try:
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
        print(
            "[P0] 选股完成: "
            f"snapshot_date={snapshot_date}, selected={len(stock_codes)}, "
            f"high_risk={selection['high_risk_count']}, "
            f"defensive={selection['defensive_count']}, "
            f"fallback={selection['fallback_count']}"
        )
        downloader.download_p0_base_data_for_universe(
            stock_codes=stock_codes,
            start_date=start_date,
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
            news_request_interval=args.news_request_interval,
            news_cooldown_every=args.news_cooldown_every,
            news_cooldown_seconds=args.news_cooldown_seconds,
            include_limit_pools=args.include_limit_pools,
            limit_pool_max_trade_dates=args.limit_pool_max_trade_dates,
        )
    finally:
        selector.close()


def parse_args():
    parser = argparse.ArgumentParser(description="定时同步数据：先检查最新日期缺口，再执行补齐")
    parser.add_argument(
        "--workflow",
        choices=["quant-gap", "all", "hs300-fast", "p0-base"],
        default="quant-gap",
        help="同步工作流",
    )
    parser.add_argument("--db-path", default=DEFAULT_DB_PATH, help="目标数据库连接，默认读取 DB_PATH")
    parser.add_argument("--token", default=os.getenv("TUSHARE_TOKEN"), help="Tushare Token")
    parser.add_argument("--bootstrap-start-date", default="20230101", help="首次建库起始日期 YYYYMMDD")
    parser.add_argument("--trade-cal-lookback-days", type=int, default=30, help="刷新交易日历时回看多少自然日")
    parser.add_argument("--request-interval", type=float, default=0.3, help="Tushare 请求间隔秒数")
    parser.add_argument("--dry-run", action="store_true", help="只输出缺口检查结果，不执行同步")
    parser.add_argument("--force", action="store_true", help="即使没有缺口也强制执行工作流")

    parser.add_argument("--include-news", action="store_true", help="仅对 quant-gap / p0-base 生效")
    parser.add_argument("--news-stock-limit", type=int, default=None, help="新闻拉取股票数上限")
    parser.add_argument("--news-request-interval", type=float, default=5.0, help="新闻请求间隔秒数")
    parser.add_argument("--news-cooldown-every", type=int, default=5, help="每请求多少只股票后冷却一次")
    parser.add_argument("--news-cooldown-seconds", type=float, default=20.0, help="新闻冷却秒数")

    parser.add_argument("--snapshot-date", default=None, help="仅 p0-base 生效，快照日 YYYYMMDD")
    parser.add_argument("--universe-name", default="a_share_mix_500", help="仅 p0-base 生效，股票池名称")
    parser.add_argument("--universe-label", default="A股80科技20防御500", help="仅 p0-base 生效，股票池展示名称")
    parser.add_argument("--total-count", type=int, default=500, help="仅 p0-base 生效，目标股票数")
    parser.add_argument("--high-risk-ratio", type=float, default=0.8, help="仅 p0-base 生效，高风险科技占比")
    parser.add_argument("--benchmark-index-code", default="000985.CSI", help="仅 p0-base 生效，基准指数代码")
    parser.add_argument("--min-list-days", type=int, default=180, help="仅 p0-base 生效，上市至少多少天")
    parser.add_argument("--no-full-market-daily", action="store_true", help="仅 p0-base 生效，不拉全市场 daily")
    parser.add_argument(
        "--no-full-market-daily-basic",
        action="store_true",
        help="仅 p0-base 生效，不拉全市场 daily_basic",
    )
    parser.add_argument("--include-concept", action="store_true", help="仅 p0-base 生效，拉概念板块与成分")
    parser.add_argument("--concept-limit", type=int, default=None, help="仅 p0-base 生效，限制概念板块数量")
    parser.add_argument("--include-limit-pools", action="store_true", help="仅 p0-base 生效，拉 AKShare 涨跌停池")
    parser.add_argument(
        "--limit-pool-max-trade-dates",
        type=int,
        default=None,
        help="仅 p0-base 生效，限制涨跌停池拉取交易日数量",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    if not args.token:
        raise SystemExit("请先通过 --token 或环境变量 TUSHARE_TOKEN 提供 token")

    run_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today = datetime.now().strftime("%Y%m%d")
    downloader = DataDownloader(
        token=args.token,
        db_path=args.db_path,
        request_interval=args.request_interval,
    )
    try:
        _refresh_trade_cal(
            downloader=downloader,
            bootstrap_start_date=args.bootstrap_start_date,
            lookback_days=args.trade_cal_lookback_days,
        )
        target_trade_date = _get_latest_open_trade_date(args.db_path, today)
        if not target_trade_date:
            raise SystemExit("trade_cal 中没有可用交易日，无法判断同步目标日期")

        workflow_specs = _build_workflow_specs(args)
        details, effective_start_date, max_lag_trade_days = _inspect_workflow(
            db_path=args.db_path,
            workflow_specs=workflow_specs,
            target_trade_date=target_trade_date,
            bootstrap_start_date=args.bootstrap_start_date,
        )

        print("=" * 60)
        print(f"定时同步预检查完成: workflow={args.workflow}")
        print(f"执行时间: {run_time}")
        print(f"目标交易日: {target_trade_date}")
        print(f"最大缺口交易日数: {max_lag_trade_days}")
        print(f"建议补数起点: {effective_start_date or 'NONE'}")
        print("=" * 60)
        for item in details:
            print(
                f"{item['table']:18s} "
                f"latest={item['latest_date'] or 'EMPTY':8s} "
                f"lag_trade_days={item['lag_trade_days']:3d} "
                f"lag_natural_days={str(item['lag_natural_days']):>4s} "
                f"first_missing={item['first_missing_trade_date'] or '-'}"
            )

        summary = {
            "workflow": args.workflow,
            "run_time": run_time,
            "target_trade_date": target_trade_date,
            "max_lag_trade_days": max_lag_trade_days,
            "effective_start_date": effective_start_date,
            "details": details,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))

        if args.dry_run:
            print("[DryRun] 仅检查缺口，不执行同步")
            return

        if max_lag_trade_days <= 0 and not args.force:
            print("[Skip] 库内核心表已经追到目标交易日，不执行补数")
            return

        run_start_date = effective_start_date or target_trade_date or args.bootstrap_start_date
        print(f"[Run] 开始执行同步，start_date={run_start_date}")

        if args.workflow == "quant-gap":
            _run_quant_gap(downloader, run_start_date, args)
        elif args.workflow == "all":
            _run_all(downloader, run_start_date, args)
        elif args.workflow == "hs300-fast":
            _run_hs300_fast(downloader, run_start_date, args)
        elif args.workflow == "p0-base":
            _run_p0_base(downloader, run_start_date, args)
        else:
            raise SystemExit(f"不支持的 workflow: {args.workflow}")
    finally:
        downloader.close()


if __name__ == "__main__":
    main()
