#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量下载 Tushare 历史数据"""

import hashlib
import os
import random
import time
from datetime import datetime, timedelta
from tqdm import tqdm
from connect_tushare import TushareClient
from db_manager import DBManager


class DataDownloader:
    def __init__(self, token, db_path=None, request_interval=0.3):
        self.client = TushareClient(token)
        self.db = DBManager(db_path) if db_path else DBManager()
        self.request_interval = request_interval
        self.retry_times = 3
        self.retry_delay = 2

    def _request_with_retry(self, func, *args, **kwargs):
        """带重试的请求"""
        for attempt in range(self.retry_times):
            try:
                result = func(*args, **kwargs)
                time.sleep(self.request_interval)
                return result
            except Exception as e:
                if attempt < self.retry_times - 1:
                    wait = self.retry_delay * (2 ** attempt)
                    print(f"  请求失败，{wait}秒后重试: {e}")
                    time.sleep(wait)
                else:
                    print(f"  请求失败，已达最大重试次数: {e}")
                    return None

    @staticmethod
    def _sleep_with_jitter(base_seconds, jitter_ratio=0.2):
        """在基础等待时间上加入轻微抖动，避免固定频率请求。"""
        if base_seconds <= 0:
            return
        lower = max(0.0, base_seconds * (1 - jitter_ratio))
        upper = base_seconds * (1 + jitter_ratio)
        time.sleep(random.uniform(lower, upper))

    @staticmethod
    def _minus_days(date_str, days):
        dt = datetime.strptime(date_str, "%Y%m%d")
        return (dt - timedelta(days=days)).strftime("%Y%m%d")

    @staticmethod
    def _plus_days(date_str, days):
        dt = datetime.strptime(date_str, "%Y%m%d")
        return (dt + timedelta(days=days)).strftime("%Y%m%d")

    @staticmethod
    def _normalize_numeric_columns(df, columns):
        if df is None or df.empty:
            return df
        for col in columns:
            if col in df.columns:
                df[col] = df[col].astype(str).str.replace(",", "", regex=False)
                df[col] = df[col].replace({"None": None, "nan": None, "": None})
                df[col] = df[col].astype(float)
        return df

    @staticmethod
    def _ts_code_from_symbol(symbol):
        symbol = str(symbol)
        if symbol.endswith((".SH", ".SZ", ".BJ")):
            return symbol
        if symbol.startswith(("6", "9")):
            return f"{symbol}.SH"
        if symbol.startswith(("0", "2", "3")):
            return f"{symbol}.SZ"
        if symbol.startswith(("4", "8")):
            return f"{symbol}.BJ"
        return symbol

    def download_stock_basic(self):
        """下载股票基本信息"""
        print("\n[1/16] 下载股票基本信息...")
        df = self._request_with_retry(self.client.get_stock_basic, list_status='L')
        if df is not None:
            if "exchange" not in df.columns and "ts_code" in df.columns:
                df["exchange"] = df["ts_code"].str.split(".").str[-1]
            count = self.db.save_df(df, 'stock_basic')
            print(f"  ✓ 已保存 {count} 只股票")
        return df

    def download_trade_cal(self, start_date='20230101'):
        """下载交易日历"""
        print("\n[2/16] 下载交易日历...")
        end_date = datetime.now().strftime('%Y%m%d')
        df = self._request_with_retry(
            self.client.get_trade_cal,
            exchange='SSE',
            start_date=start_date,
            end_date=end_date
        )
        if df is not None:
            count = self.db.save_df(df, 'trade_cal')
            print(f"  ✓ 已保存 {count} 条交易日历")
        return df

    def download_daily_by_date(self, start_date='20230101'):
        """按交易日下载日线行情"""
        print("\n[3/16] 下载日线行情（按交易日）...")

        # 获取交易日列表
        end_date = datetime.now().strftime('%Y%m%d')
        trade_dates = self.db.get_trade_dates(start_date, end_date)

        if not trade_dates:
            print("  ! 交易日历为空，请先下载交易日历")
            return

        # 增量更新：跳过已下载的日期
        downloaded = self.db.get_downloaded_dates('daily')
        trade_dates = [d for d in trade_dates if d not in downloaded]

        if not trade_dates:
            print("  ✓ 数据已是最新")
            return

        print(f"  需下载 {len(trade_dates)} 个交易日")
        for trade_date in tqdm(trade_dates, desc="  下载进度"):
            df = self._request_with_retry(
                self.client.get_daily,
                trade_date=trade_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, 'daily')

    def download_daily_basic_by_date(self, start_date='20230101'):
        """按交易日下载每日指标"""
        print("\n[4/16] 下载每日指标（按交易日）...")

        end_date = datetime.now().strftime('%Y%m%d')
        trade_dates = self.db.get_trade_dates(start_date, end_date)

        if not trade_dates:
            print("  ! 交易日历为空，请先下载交易日历")
            return

        downloaded = self.db.get_downloaded_dates('daily_basic')
        trade_dates = [d for d in trade_dates if d not in downloaded]

        if not trade_dates:
            print("  ✓ 数据已是最新")
            return

        print(f"  需下载 {len(trade_dates)} 个交易日")
        for trade_date in tqdm(trade_dates, desc="  下载进度"):
            df = self._request_with_retry(
                self.client.get_daily_basic,
                trade_date=trade_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, 'daily_basic')

    def download_adj_factor_by_date(self, start_date='20230101'):
        """按交易日下载复权因子"""
        print("\n[5/16] 下载复权因子（按交易日）...")

        end_date = datetime.now().strftime('%Y%m%d')
        trade_dates = self.db.get_trade_dates(start_date, end_date)

        if not trade_dates:
            print("  ! 交易日历为空，请先下载交易日历")
            return

        downloaded = self.db.get_downloaded_dates('adj_factor')
        trade_dates = [d for d in trade_dates if d not in downloaded]

        if not trade_dates:
            print("  ✓ 数据已是最新")
            return

        print(f"  需下载 {len(trade_dates)} 个交易日")
        for trade_date in tqdm(trade_dates, desc="  下载进度"):
            df = self._request_with_retry(
                self.client.pro.adj_factor,
                trade_date=trade_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, 'adj_factor')

    def _download_price_table_by_stock(self, table_name, api_method, stock_codes, start_date='20230101'):
        """按股票下载交易日维度数据（如 daily/adj_factor/suspend_d/stk_limit）"""
        if not stock_codes:
            print("  ! 股票列表为空，跳过")
            return
        end_date = datetime.now().strftime('%Y%m%d')
        print(f"  需检查 {len(stock_codes)} 只股票")

        updated = 0
        for ts_code in tqdm(stock_codes, desc="  下载进度"):
            latest_date = self.db.get_stock_max_date(table_name, ts_code, date_col='trade_date')
            req_start = self._plus_days(latest_date, 1) if latest_date else start_date
            if req_start > end_date:
                continue
            df = self._request_with_retry(
                api_method,
                ts_code=ts_code,
                start_date=req_start,
                end_date=end_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, table_name)
                updated += 1
        print(f"  ✓ 有数据更新的股票数: {updated}")

    def download_daily_by_stock(self, stock_codes, start_date='20230101'):
        """按股票下载日线（适合 HS300 快速模式）"""
        print("\n[3/16] 下载日线行情（按股票）...")
        self._download_price_table_by_stock('daily', self.client.get_daily, stock_codes, start_date)

    def download_daily_basic_by_stock(self, stock_codes, start_date='20230101'):
        """按股票下载每日指标（适合 HS300 快速模式）"""
        print("\n[4/16] 下载每日指标（按股票）...")
        self._download_price_table_by_stock('daily_basic', self.client.get_daily_basic, stock_codes, start_date)

    def download_adj_factor_by_stock(self, stock_codes, start_date='20230101'):
        """按股票下载复权因子（适合 HS300 快速模式）"""
        print("\n[5/16] 下载复权因子（按股票）...")
        self._download_price_table_by_stock('adj_factor', self.client.pro.adj_factor, stock_codes, start_date)

    def download_suspend_d_by_stock(self, stock_codes, start_date='20230101'):
        """按股票下载停牌信息（适合 HS300 快速模式）"""
        print("\n[12/14] 下载停牌信息（按股票）...")
        self._download_price_table_by_stock('suspend_d', self.client.pro.suspend_d, stock_codes, start_date)

    def download_stk_limit_by_stock(self, stock_codes, start_date='20230101'):
        """按股票下载涨跌停价格（适合 HS300 快速模式）"""
        print("\n[13/14] 下载涨跌停价格（按股票）...")
        self._download_price_table_by_stock('stk_limit', self.client.pro.stk_limit, stock_codes, start_date)

    def download_financial_by_stock(self, table_name, api_method, start_date='20230101', stock_codes=None):
        """按股票下载财务数据"""
        if stock_codes is None:
            stock_codes = self.db.get_all_stock_codes()

        if not stock_codes:
            print("  ! 股票列表为空，请先下载股票基本信息")
            return

        print(f"  需检查 {len(stock_codes)} 只股票")
        end_date = datetime.now().strftime('%Y%m%d')

        updated = 0
        for ts_code in tqdm(stock_codes, desc="  下载进度"):
            latest_end_date = self.db.get_stock_latest_end_date(table_name, ts_code)
            if latest_end_date:
                # 回刷最近约一年，覆盖财报更正并补充新披露
                stock_start_date = self._minus_days(latest_end_date, 400)
            else:
                stock_start_date = start_date
            df = self._request_with_retry(
                api_method,
                ts_code=ts_code,
                start_date=stock_start_date,
                end_date=end_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, table_name)
                updated += 1
        print(f"  ✓ 有数据更新的股票数: {updated}")

    def download_income(self, start_date='20230101', stock_codes=None):
        """下载利润表"""
        print("\n[6/16] 下载利润表（按股票）...")
        self.download_financial_by_stock('income', self.client.pro.income, start_date, stock_codes=stock_codes)

    def download_balancesheet(self, start_date='20230101', stock_codes=None):
        """下载资产负债表"""
        print("\n[7/16] 下载资产负债表（按股票）...")
        self.download_financial_by_stock(
            'balancesheet', self.client.pro.balancesheet, start_date, stock_codes=stock_codes
        )

    def download_cashflow(self, start_date='20230101', stock_codes=None):
        """下载现金流量表"""
        print("\n[8/16] 下载现金流量表（按股票）...")
        self.download_financial_by_stock('cashflow', self.client.pro.cashflow, start_date, stock_codes=stock_codes)

    def download_fina_indicator(self, start_date='20230101', stock_codes=None):
        """下载财务指标"""
        print("\n[9/16] 下载财务指标（按股票）...")
        self.download_financial_by_stock(
            'fina_indicator', self.client.pro.fina_indicator, start_date, stock_codes=stock_codes
        )

    def download_moneyflow_by_date(self, start_date='20230101'):
        """按交易日下载资金流向"""
        print("\n[10/16] 下载资金流向（moneyflow）...")

        end_date = datetime.now().strftime('%Y%m%d')
        trade_dates = self.db.get_trade_dates(start_date, end_date)
        if not trade_dates:
            print("  ! 交易日历为空，请先下载交易日历")
            return

        downloaded = self.db.get_downloaded_dates('moneyflow')
        trade_dates = [d for d in trade_dates if d not in downloaded]
        if not trade_dates:
            print("  ✓ 数据已是最新")
            return

        print(f"  需下载 {len(trade_dates)} 个交易日")
        for trade_date in tqdm(trade_dates, desc="  下载进度"):
            df = self._request_with_retry(
                self.client.pro.moneyflow,
                trade_date=trade_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, 'moneyflow')

    def download_moneyflow_hsgt(self, start_date='20230101'):
        """下载沪深港通资金流向，用于北向资金净流入"""
        print("\n[11/16] 下载沪深港通资金流向（moneyflow_hsgt）...")
        end_date = datetime.now().strftime('%Y%m%d')
        max_date = self.db.get_max_date('moneyflow_hsgt', date_col='trade_date')
        req_start = self._plus_days(max_date, 1) if max_date else start_date
        if req_start > end_date:
            print("  ✓ 数据已是最新")
            return

        df = self._request_with_retry(
            self.client.pro.moneyflow_hsgt,
            start_date=req_start,
            end_date=end_date
        )
        if df is None or df.empty:
            print("  ! 未获取到沪深港通资金流向数据")
            return
        df = self._normalize_numeric_columns(
            df,
            ["ggt_ss", "ggt_sz", "hgt", "sgt", "north_money", "south_money"],
        )
        count = self.db.save_df(df, 'moneyflow_hsgt')
        print(f"  ✓ 已保存 {count} 条沪深港通资金流向")

    def download_hs300_universe(self, start_date='20230101', index_code='399300.SZ'):
        """下载沪深300动态成分（index_weight）"""
        print("\n[12/16] 下载沪深300成分（index_weight）...")
        end_date = datetime.now().strftime('%Y%m%d')
        df = self._request_with_retry(
            self.client.pro.index_weight,
            index_code=index_code,
            start_date=start_date,
            end_date=end_date
        )
        if df is None or df.empty:
            print("  ! 未获取到沪深300成分数据")
            return

        if "con_code" in df.columns and "ts_code" not in df.columns:
            df = df.rename(columns={"con_code": "ts_code"})
        count = self.db.save_df(df, 'universe_hs300')
        print(f"  ✓ 已保存 {count} 条沪深300成分记录")

    def download_index_daily(self, start_date='20230101', index_code='399300.SZ'):
        """下载沪深300指数行情"""
        print("\n[13/16] 下载沪深300指数日线（index_daily）...")
        end_date = datetime.now().strftime('%Y%m%d')
        max_date = self.db.get_max_date('index_daily', date_col='trade_date')
        req_start = self._plus_days(max_date, 1) if max_date else start_date
        if req_start > end_date:
            print("  ✓ 数据已是最新")
            return

        df = self._request_with_retry(
            self.client.pro.index_daily,
            ts_code=index_code,
            start_date=req_start,
            end_date=end_date
        )
        if df is None or df.empty:
            print("  ! 未获取到指数日线数据")
            return
        count = self.db.save_df(df, 'index_daily')
        print(f"  ✓ 已保存 {count} 条指数日线")

    def download_suspend_d_by_date(self, start_date='20230101'):
        """按交易日下载停牌信息"""
        print("\n[14/16] 下载停牌信息（suspend_d）...")
        end_date = datetime.now().strftime('%Y%m%d')
        trade_dates = self.db.get_trade_dates(start_date, end_date)
        if not trade_dates:
            print("  ! 交易日历为空，请先下载交易日历")
            return

        downloaded = self.db.get_downloaded_dates('suspend_d')
        trade_dates = [d for d in trade_dates if d not in downloaded]
        if not trade_dates:
            print("  ✓ 数据已是最新")
            return

        print(f"  需下载 {len(trade_dates)} 个交易日")
        for trade_date in tqdm(trade_dates, desc="  下载进度"):
            df = self._request_with_retry(
                self.client.pro.suspend_d,
                trade_date=trade_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, 'suspend_d')

    def download_stk_limit_by_date(self, start_date='20230101'):
        """按交易日下载涨跌停价格"""
        print("\n[15/16] 下载涨跌停价格（stk_limit）...")
        end_date = datetime.now().strftime('%Y%m%d')
        trade_dates = self.db.get_trade_dates(start_date, end_date)
        if not trade_dates:
            print("  ! 交易日历为空，请先下载交易日历")
            return

        downloaded = self.db.get_downloaded_dates('stk_limit')
        trade_dates = [d for d in trade_dates if d not in downloaded]
        if not trade_dates:
            print("  ✓ 数据已是最新")
            return

        print(f"  需下载 {len(trade_dates)} 个交易日")
        for trade_date in tqdm(trade_dates, desc="  下载进度"):
            df = self._request_with_retry(
                self.client.pro.stk_limit,
                trade_date=trade_date
            )
            if df is not None and not df.empty:
                self.db.save_df(df, 'stk_limit')

    def download_ths_member(self):
        """下载同花顺行业分类"""
        print("\n[16/16] 下载同花顺行业分类...")
        df = self._request_with_retry(self.client.pro.ths_member)
        if df is not None:
            count = self.db.save_df(df, 'ths_member')
            print(f"  ✓ 已保存 {count} 条行业分类")

    def download_security_news_by_stock(
        self,
        stock_codes=None,
        stock_limit=5,
        request_interval=5.0,
        cooldown_every=5,
        cooldown_seconds=20.0,
        max_consecutive_failures=3,
        skip_attempted=True,
        skip_mode=None,
    ):
        """
        低频下载个股新闻。

        风险控制：
        - 不进入默认全量下载链路
        - 单只股票只拉最近一页新闻
        - 强制较大请求间隔，降低东方财富侧限频/封 IP 风险
        """
        print("\n[AKShare] 下载个股新闻（低频可选）...")
        try:
            import akshare as ak
            import pandas as pd
        except ImportError as exc:
            print(f"  ! 缺少 akshare 依赖，跳过: {exc}")
            return

        if stock_codes is None:
            stock_codes = self.db.get_hs300_stock_codes() or self.db.get_all_stock_codes()
        if skip_mode is None:
            skip_mode = "attempted" if skip_attempted else "none"

        if skip_mode == "attempted":
            skipped_codes = self.db.get_news_attempted_stock_codes()
            stock_codes = [code for code in stock_codes if code not in skipped_codes]
        elif skip_mode == "today_success":
            skipped_codes = self.db.get_news_fetched_today_stock_codes()
            stock_codes = [code for code in stock_codes if code not in skipped_codes]
        elif skip_mode != "none":
            raise ValueError(f"不支持的 skip_mode: {skip_mode}")

        stock_codes = stock_codes[:stock_limit]
        if not stock_codes:
            print("  ✓ 没有待抓取的股票，跳过")
            return

        original_interval = self.request_interval
        self.request_interval = max(self.request_interval, request_interval)
        saved = 0
        request_count = 0
        consecutive_failures = 0

        try:
            for ts_code in tqdm(stock_codes, desc="  新闻下载"):
                if request_count and cooldown_every > 0 and request_count % cooldown_every == 0:
                    print(f"  · 已请求 {request_count} 只股票，冷却 {cooldown_seconds:.0f} 秒")
                    self._sleep_with_jitter(cooldown_seconds, jitter_ratio=0.15)

                self._sleep_with_jitter(self.request_interval, jitter_ratio=0.25)
                symbol = ts_code.split(".")[0]
                df = self._request_with_retry(ak.stock_news_em, symbol=symbol)
                request_count += 1
                if df is None or df.empty:
                    status = "empty" if df is not None else "failed"
                    error = None if df is not None else "request_failed_or_timed_out"
                    self.db.upsert_news_fetch_state(
                        ts_code=ts_code,
                        fetch_status=status,
                        news_count=0,
                        last_error=error,
                    )
                    consecutive_failures += 1
                    if consecutive_failures >= max_consecutive_failures:
                        print(
                            "  ! 连续失败次数过多，提前停止，避免继续触发东方财富侧限频"
                        )
                        break
                    continue
                consecutive_failures = 0

                df = df.rename(
                    columns={
                        "关键词": "keyword",
                        "新闻标题": "title",
                        "新闻内容": "content",
                        "发布时间": "published_at",
                        "文章来源": "source",
                        "新闻链接": "url",
                    }
                )
                df["ts_code"] = ts_code
                df["fetched_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                df["news_id"] = df.apply(
                    lambda row: hashlib.md5(
                        "|".join(
                            [
                                str(row.get("ts_code", "")),
                                str(row.get("title", "")),
                                str(row.get("published_at", "")),
                                str(row.get("url", "")),
                            ]
                        ).encode("utf-8")
                    ).hexdigest(),
                    axis=1,
                )
                df = df[
                    [
                        "news_id",
                        "ts_code",
                        "keyword",
                        "title",
                        "content",
                        "published_at",
                        "source",
                        "url",
                        "fetched_at",
                    ]
                ]
                saved += self.db.save_df(df, 'security_news')
                self.db.upsert_news_fetch_state(
                    ts_code=ts_code,
                    fetch_status="success",
                    news_count=len(df),
                    last_error=None,
                )
        finally:
            self.request_interval = original_interval

        print(
            f"  ✓ 已保存 {saved} 条新闻"
            f"；本次请求股票数 {request_count}"
            f"；单只股票仅抓取 AKShare 当前接口返回的第一页结果"
        )

    def download_security_limit_event_by_date(
        self,
        start_date='20230101',
        max_trade_dates=None,
        request_interval=2.0,
    ):
        """
        低频下载涨停股池，整理成 security_limit_event。

        风险控制：
        - 不进入默认全量下载链路
        - 建议限制日期数，分批跑
        - 东方财富接口存在超时和频控风险
        """
        print("\n[AKShare] 下载涨停事件（低频可选）...")
        try:
            import akshare as ak
        except ImportError as exc:
            print(f"  ! 缺少 akshare 依赖，跳过: {exc}")
            return

        end_date = datetime.now().strftime('%Y%m%d')
        trade_dates = self.db.get_trade_dates(start_date, end_date)
        downloaded = self.db.get_downloaded_dates('security_limit_event')
        trade_dates = [d for d in trade_dates if d not in downloaded]
        if max_trade_dates is not None:
            trade_dates = trade_dates[:max_trade_dates]
        if not trade_dates:
            print("  ✓ 数据已是最新")
            return

        original_interval = self.request_interval
        self.request_interval = max(self.request_interval, request_interval)
        saved = 0
        try:
            for trade_date in tqdm(trade_dates, desc="  涨停事件下载"):
                df = self._request_with_retry(ak.stock_zt_pool_em, date=trade_date)
                if df is None or df.empty:
                    continue
                df = df.rename(
                    columns={
                        "代码": "symbol",
                        "名称": "name",
                        "最新价": "latest_price",
                        "涨跌幅": "pct_chg",
                        "成交额": "amount",
                        "流通市值": "float_mv",
                        "总市值": "total_mv",
                        "换手率": "turnover_rate",
                        "连板数": "limit_up_days",
                        "首次封板时间": "first_limit_time",
                        "最后封板时间": "last_limit_time",
                        "炸板次数": "blowup_count",
                        "所属行业": "industry",
                    }
                )
                df["ts_code"] = df["symbol"].map(self._ts_code_from_symbol)
                df["trade_date"] = trade_date
                df["limit_up_flag"] = 1
                df["limit_down_flag"] = 0
                df["source"] = "akshare_stock_zt_pool_em"
                df = df[
                    [
                        "ts_code",
                        "trade_date",
                        "name",
                        "limit_up_flag",
                        "limit_down_flag",
                        "limit_up_days",
                        "blowup_count",
                        "first_limit_time",
                        "last_limit_time",
                        "latest_price",
                        "pct_chg",
                        "turnover_rate",
                        "amount",
                        "float_mv",
                        "total_mv",
                        "industry",
                        "source",
                    ]
                ]
                saved += self.db.save_df(df, 'security_limit_event')
        finally:
            self.request_interval = original_interval

        print(f"  ✓ 已保存 {saved} 条涨停事件")

    def download_all(self, start_date='20230101'):
        """下载全部数据"""
        print("=" * 60)
        print("开始批量下载 Tushare 数据")
        print(f"时间范围: {start_date} ~ {datetime.now().strftime('%Y%m%d')}")
        print("=" * 60)

        start_time = time.time()

        # 基础数据
        self.download_stock_basic()
        self.download_trade_cal(start_date)

        # 日线数据（按交易日）
        self.download_daily_by_date(start_date)
        self.download_daily_basic_by_date(start_date)
        self.download_adj_factor_by_date(start_date)
        self.download_moneyflow_by_date(start_date)
        self.download_moneyflow_hsgt(start_date)
        self.download_hs300_universe(start_date)
        self.download_index_daily(start_date)
        self.download_suspend_d_by_date(start_date)
        self.download_stk_limit_by_date(start_date)

        # 财务数据（按股票）
        self.download_income(start_date)
        self.download_balancesheet(start_date)
        self.download_cashflow(start_date)
        self.download_fina_indicator(start_date)

        # 行业分类
        self.download_ths_member()

        elapsed = time.time() - start_time
        print("\n" + "=" * 60)
        print(f"下载完成！耗时: {elapsed/60:.1f} 分钟")
        print("=" * 60)

        self.print_summary()

    def download_hs300_fast(self, start_date='20230101'):
        """仅下载 HS300 相关数据（速度更快）"""
        print("=" * 60)
        print("开始下载 HS300 快速模式数据")
        print(f"时间范围: {start_date} ~ {datetime.now().strftime('%Y%m%d')}")
        print("=" * 60)
        start_time = time.time()

        self.download_stock_basic()
        self.download_trade_cal(start_date)
        self.download_hs300_universe(start_date)
        self.download_index_daily(start_date)

        hs300_codes = self.db.get_hs300_stock_codes()
        if not hs300_codes:
            print("  ! 未获取到 HS300 成分股代码，无法继续快速模式")
            return
        print(f"  HS300 历史并集股票数: {len(hs300_codes)}")

        self.download_daily_by_stock(hs300_codes, start_date)
        self.download_daily_basic_by_stock(hs300_codes, start_date)
        self.download_adj_factor_by_stock(hs300_codes, start_date)
        self.download_moneyflow_by_date(start_date)
        self.download_moneyflow_hsgt(start_date)
        self.download_suspend_d_by_stock(hs300_codes, start_date)
        self.download_stk_limit_by_stock(hs300_codes, start_date)

        self.download_income(start_date, stock_codes=hs300_codes)
        self.download_balancesheet(start_date, stock_codes=hs300_codes)
        self.download_cashflow(start_date, stock_codes=hs300_codes)
        self.download_fina_indicator(start_date, stock_codes=hs300_codes)

        elapsed = time.time() - start_time
        print("\n" + "=" * 60)
        print(f"HS300 快速模式下载完成！耗时: {elapsed/60:.1f} 分钟")
        print("=" * 60)
        self.print_summary()

    def download_quant_gap(self, start_date='20230101', include_news=False, news_stock_limit=20):
        """优先补 QUANT 设计里的缺口数据。"""
        print("=" * 60)
        print("开始补 QUANT 缺口数据")
        print(f"时间范围: {start_date} ~ {datetime.now().strftime('%Y%m%d')}")
        print("=" * 60)
        start_time = time.time()

        self.download_stock_basic()
        self.download_trade_cal(start_date)
        self.download_moneyflow_by_date(start_date)
        self.download_moneyflow_hsgt(start_date)

        if include_news:
            self.download_security_news_by_stock(stock_limit=news_stock_limit)

        elapsed = time.time() - start_time
        print("\n" + "=" * 60)
        print(f"QUANT 缺口数据补数完成！耗时: {elapsed/60:.1f} 分钟")
        print("=" * 60)
        self.print_summary()

    def print_summary(self):
        """打印数据统计"""
        print("\n数据统计:")
        tables = ['stock_basic', 'trade_cal', 'daily', 'daily_basic',
                  'adj_factor', 'income', 'balancesheet', 'cashflow',
                  'fina_indicator', 'universe_hs300', 'index_daily',
                  'suspend_d', 'stk_limit', 'moneyflow', 'moneyflow_hsgt',
                  'security_news', 'security_limit_event', 'ths_member',
                  'factor_values', 'panel_metrics']
        for table in tables:
            count = self.db.table_count(table)
            print(f"  {table:20s}: {count:>10,} 行")

    def close(self):
        self.db.close()


def main():
    token = os.getenv("TUSHARE_TOKEN")
    if not token:
        raise SystemExit("请先设置环境变量 TUSHARE_TOKEN")

    downloader = DataDownloader(token, request_interval=0.3)
    mode = os.getenv("DOWNLOAD_MODE", "all")

    try:
        if mode == "hs300_fast":
            downloader.download_hs300_fast(start_date='20230101')
        elif mode == "quant_gap":
            include_news = os.getenv("INCLUDE_AKSHARE_NEWS", "0") == "1"
            news_stock_limit = int(os.getenv("AKSHARE_NEWS_STOCK_LIMIT", "20"))
            downloader.download_quant_gap(
                start_date='20230101',
                include_news=include_news,
                news_stock_limit=news_stock_limit,
            )
        else:
            downloader.download_all(start_date='20230101')
    except KeyboardInterrupt:
        print("\n\n用户中断下载")
        downloader.print_summary()
    finally:
        downloader.close()


if __name__ == '__main__':
    main()
