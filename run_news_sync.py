#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动执行 HS300 新闻抓取：首次补历史或按天增量。"""

import argparse
import os
import time

from data_downloader import DataDownloader


def parse_args():
    parser = argparse.ArgumentParser(description="自动执行 HS300 新闻抓取")
    parser.add_argument(
        "mode",
        choices=["initial", "daily"],
        help="initial=首次补历史；daily=当天增量更新",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=None,
        help="每轮抓多少只股票；initial 默认 5，daily 默认 30",
    )
    parser.add_argument(
        "--request-interval",
        type=float,
        default=None,
        help="请求间隔秒数；initial 默认 8，daily 默认 3",
    )
    parser.add_argument(
        "--round-sleep",
        type=float,
        default=None,
        help="每轮之间休眠秒数；initial 默认 60，daily 默认 15",
    )
    parser.add_argument(
        "--max-rounds",
        type=int,
        default=None,
        help="最多执行多少轮；默认 initial 不限，daily 默认 20",
    )
    return parser.parse_args()


def mode_defaults(mode):
    if mode == "initial":
        return {
            "batch_size": 5,
            "request_interval": 8.0,
            "round_sleep": 60.0,
            "max_rounds": None,
            "skip_mode": "attempted",
        }
    return {
        "batch_size": 30,
        "request_interval": 3.0,
        "round_sleep": 15.0,
        "max_rounds": 20,
        "skip_mode": "today_success",
    }


def get_progress(db, mode):
    hs300_codes = set(db.get_hs300_stock_codes())
    total = len(hs300_codes)
    if mode == "initial":
        done = len(hs300_codes & db.get_news_attempted_stock_codes())
    else:
        done = len(hs300_codes & db.get_news_fetched_today_stock_codes())
    return total, done, total - done


def main():
    args = parse_args()
    token = os.getenv("TUSHARE_TOKEN")
    if not token:
        raise SystemExit("请先设置环境变量 TUSHARE_TOKEN")

    defaults = mode_defaults(args.mode)
    batch_size = args.batch_size or defaults["batch_size"]
    request_interval = args.request_interval or defaults["request_interval"]
    round_sleep = args.round_sleep if args.round_sleep is not None else defaults["round_sleep"]
    max_rounds = args.max_rounds if args.max_rounds is not None else defaults["max_rounds"]
    skip_mode = defaults["skip_mode"]

    downloader = DataDownloader(token, request_interval=0.3)
    try:
        round_no = 0
        while True:
            total, done_before, remaining_before = get_progress(downloader.db, args.mode)
            if remaining_before <= 0:
                print(f"已完成: total={total}, done={done_before}, remaining=0")
                break

            if max_rounds is not None and round_no >= max_rounds:
                print(
                    f"达到最大轮数: mode={args.mode}, rounds={round_no}, "
                    f"remaining={remaining_before}"
                )
                break

            round_no += 1
            print(
                f"[round {round_no}] mode={args.mode}, total={total}, "
                f"done={done_before}, remaining={remaining_before}, "
                f"batch_size={batch_size}, interval={request_interval}"
            )
            downloader.download_security_news_by_stock(
                stock_limit=batch_size,
                request_interval=request_interval,
                skip_mode=skip_mode,
            )

            total, done_after, remaining_after = get_progress(downloader.db, args.mode)
            print(
                f"[round {round_no}] after: total={total}, "
                f"done={done_after}, remaining={remaining_after}"
            )

            if remaining_after <= 0:
                print("本轮已收口")
                break

            if done_after <= done_before:
                print("本轮无新增进展，停止继续自动重试，避免空转")
                break

            if round_sleep > 0:
                print(f"[round {round_no}] sleep {round_sleep:.0f}s")
                time.sleep(round_sleep)
    finally:
        downloader.close()


if __name__ == "__main__":
    main()
