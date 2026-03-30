#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QUANT 数据下载入口脚本。"""

import argparse
import os

from data_downloader import DataDownloader


def parse_args():
    parser = argparse.ArgumentParser(description="下载 QUANT 文档所需数据")
    parser.add_argument(
        "--start-date",
        default="20230101",
        help="开始日期 YYYYMMDD，默认 20230101",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "tushare-only",
        help="只下载 Tushare 稳定链路数据，推荐默认使用",
    )

    ak_news = subparsers.add_parser(
        "akshare-news",
        help="低频下载个股新闻，存在超时和限频风险",
    )
    ak_news.add_argument(
        "--stock-limit",
        type=int,
        default=5,
        help="最多下载多少只股票的新闻，默认 5",
    )
    ak_news.add_argument(
        "--request-interval",
        type=float,
        default=5.0,
        help="AKShare 请求间隔秒数，默认 5.0；新闻下载建议不要低于 5 秒",
    )

    ak_limit = subparsers.add_parser(
        "akshare-limit-event",
        help="低频下载涨停事件，存在超时和限频风险",
    )
    ak_limit.add_argument(
        "--max-trade-dates",
        type=int,
        default=20,
        help="最多下载多少个交易日，默认 20",
    )
    ak_limit.add_argument(
        "--request-interval",
        type=float,
        default=3.0,
        help="AKShare 请求间隔秒数，默认 3.0",
    )

    all_safe = subparsers.add_parser(
        "all-safe",
        help="先跑 Tushare，再按小批量尝试 AKShare",
    )
    all_safe.add_argument(
        "--news-stock-limit",
        type=int,
        default=3,
        help="新闻最多下载多少只股票，默认 3",
    )
    all_safe.add_argument(
        "--limit-event-trade-dates",
        type=int,
        default=10,
        help="涨停事件最多下载多少个交易日，默认 10",
    )
    all_safe.add_argument(
        "--request-interval",
        type=float,
        default=5.0,
        help="AKShare 请求间隔秒数，默认 5.0；用于更保守地访问 AKShare",
    )

    return parser.parse_args()


def main():
    args = parse_args()
    token = os.getenv("TUSHARE_TOKEN")
    if not token:
        raise SystemExit("请先设置环境变量 TUSHARE_TOKEN")

    downloader = DataDownloader(token, request_interval=0.3)
    try:
        if args.command == "tushare-only":
            downloader.download_quant_gap(start_date=args.start_date, include_news=False)
            return

        if args.command == "akshare-news":
            downloader.download_security_news_by_stock(
                stock_limit=args.stock_limit,
                request_interval=args.request_interval,
            )
            downloader.print_summary()
            return

        if args.command == "akshare-limit-event":
            downloader.download_security_limit_event_by_date(
                start_date=args.start_date,
                max_trade_dates=args.max_trade_dates,
                request_interval=args.request_interval,
            )
            downloader.print_summary()
            return

        if args.command == "all-safe":
            downloader.download_quant_gap(start_date=args.start_date, include_news=False)
            downloader.download_security_limit_event_by_date(
                start_date=args.start_date,
                max_trade_dates=args.limit_event_trade_dates,
                request_interval=args.request_interval,
            )
            downloader.download_security_news_by_stock(
                stock_limit=args.news_stock_limit,
                request_interval=args.request_interval,
            )
            downloader.print_summary()
            return
    finally:
        downloader.close()


if __name__ == "__main__":
    main()
