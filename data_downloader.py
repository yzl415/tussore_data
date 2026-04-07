#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量下载 Tushare 历史数据"""

import hashlib
import math
import os
import random
import time
from contextlib import contextmanager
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

    def _http_get_json_with_retry(self, url, params=None, headers=None, timeout=20):
        """直接发 HTTP 请求并解析 JSON，绕过 AKShare 默认请求实现。"""
        import requests

        headers = headers or {}
        last_exception = None
        for attempt in range(self.retry_times):
            try:
                with requests.Session() as session:
                    session.trust_env = False
                    response = session.get(
                        url,
                        params=params,
                        headers=headers,
                        timeout=timeout,
                    )
                    response.raise_for_status()
                    return response.json()
            except Exception as e:
                last_exception = e
                if attempt < self.retry_times - 1:
                    wait = self.retry_delay * (2 ** attempt)
                    print(f"  请求失败，{wait}秒后重试: {e}")
                    time.sleep(wait)
                else:
                    print(f"  请求失败，已达最大重试次数: {e}")
        return None

    def _eastmoney_headers(self, referer):
        return {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/123.0.0.0 Safari/537.36"
            ),
            "Referer": referer,
            "Accept": "application/json,text/plain,*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Connection": "close",
        }

    def _fetch_eastmoney_diff_pages(self, url, base_params, referer):
        import pandas as pd

        headers = self._eastmoney_headers(referer)
        first_page = self._http_get_json_with_retry(
            url=url,
            params=base_params,
            headers=headers,
        )
        if not first_page or not first_page.get("data") or not first_page["data"].get("diff"):
            return pd.DataFrame()

        diff = first_page["data"].get("diff") or []
        total = int(first_page["data"].get("total") or len(diff) or 0)
        per_page = len(diff) or 100
        total_page = max(1, math.ceil(total / per_page))
        frames = [pd.DataFrame(diff)]

        for page in range(2, total_page + 1):
            params = dict(base_params)
            params["pn"] = str(page)
            self._sleep_with_jitter(self.request_interval, jitter_ratio=0.15)
            payload = self._http_get_json_with_retry(
                url=url,
                params=params,
                headers=headers,
            )
            if not payload or not payload.get("data") or not payload["data"].get("diff"):
                continue
            frames.append(pd.DataFrame(payload["data"]["diff"]))

        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    @contextmanager
    def _without_proxy_env(self):
        """
        临时清理常见代理环境变量。

        AKShare 依赖的东方财富接口在部分终端代理配置下会直接失败，
        这里默认对 AKShare 链路禁用代理，退出后再恢复原环境。
        额外兼容 macOS 系统代理：requests / urllib 在环境变量为空时，
        仍可能从系统网络设置读取代理。
        """
        import urllib.request
        import requests.sessions
        import requests.utils

        proxy_keys = [
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
            "http_proxy", "https_proxy", "all_proxy", "no_proxy",
        ]
        backup = {k: os.environ.get(k) for k in proxy_keys}
        original_urllib_getproxies = urllib.request.getproxies
        original_requests_utils_get_environ_proxies = requests.utils.get_environ_proxies
        original_requests_sessions_get_environ_proxies = requests.sessions.get_environ_proxies
        try:
            for key in proxy_keys:
                os.environ.pop(key, None)
            urllib.request.getproxies = lambda: {}
            requests.utils.get_environ_proxies = lambda url, no_proxy=None: {}
            requests.sessions.get_environ_proxies = lambda url, no_proxy=None: {}
            yield
        finally:
            urllib.request.getproxies = original_urllib_getproxies
            requests.utils.get_environ_proxies = original_requests_utils_get_environ_proxies
            requests.sessions.get_environ_proxies = original_requests_sessions_get_environ_proxies
            for key, value in backup.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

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
        """下载股票基本信息，默认拉取上市/暂停/退市全状态。"""
        print("\n[1/16] 下载股票基本信息...")
        frames = []
        total = 0
        for list_status in ["L", "D", "P"]:
            df = self._request_with_retry(self.client.get_stock_basic, list_status=list_status)
            if df is None or df.empty:
                continue
            if "exchange" not in df.columns and "ts_code" in df.columns:
                df["exchange"] = df["ts_code"].str.split(".").str[-1]
            total += self.db.save_df(df, 'stock_basic')
            frames.append(df)

        if not frames:
            return None

        print(f"  ✓ 已保存 {total} 条股票基本信息")
        try:
            import pandas as pd
            return pd.concat(frames, ignore_index=True).drop_duplicates(subset=["ts_code"], keep="last")
        except Exception:
            return frames[0]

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

    def download_index_classify(self, src="SW2021"):
        """下载行业分类主数据。"""
        print("\n[Tushare] 下载行业分类（index_classify）...")
        df = self._request_with_retry(self.client.pro.index_classify, src=src)
        if df is None or df.empty:
            print("  ! 未获取到行业分类数据")
            return
        count = self.db.save_df(df, "index_classify")
        print(f"  ✓ 已保存 {count} 条行业分类")

    def download_concept_board(self, start_date='20230101', end_date=None, snapshot_date=None, idx_type='概念板块'):
        """通过 Tushare dc_index 下载概念板块主数据与日度原始表。"""
        import pandas as pd

        print("\n[Tushare] 下载概念板块（dc_index）...")
        end_date = end_date or datetime.now().strftime('%Y%m%d')
        snapshot_date = snapshot_date or end_date

        trade_dates = self.db.get_trade_dates(start_date, end_date)
        if not trade_dates:
            print("  ! 交易日历为空，请先下载交易日历")
            return

        concept_daily_saved = 0
        downloaded = self.db.get_downloaded_dates("concept_daily")
        pending_trade_dates = [d for d in trade_dates if d not in downloaded]
        for trade_date in tqdm(pending_trade_dates, desc="  概念板块日度下载"):
            df = self._request_with_retry(
                self.client.pro.dc_index,
                trade_date=trade_date,
            )
            if df is None or df.empty:
                continue
            df = df.copy()
            if "idx_type" in df.columns:
                df = df[df["idx_type"] == idx_type].copy()
            if df.empty:
                continue
            rename_map = {
                "ts_code": "concept_id",
                "name": "concept_name",
                "lead": "leading",
                "lead_code": "leading_code",
                "chg_pct": "pct_change",
                "lead_pct": "leading_pct",
            }
            for src_col, dst_col in rename_map.items():
                if src_col in df.columns:
                    df = df.rename(columns={src_col: dst_col})
            df["source"] = "tushare_dc_index"
            keep_cols = [
                "concept_id",
                "trade_date",
                "concept_name",
                "leading",
                "leading_code",
                "pct_change",
                "leading_pct",
                "total_mv",
                "turnover_rate",
                "up_num",
                "down_num",
                "idx_type",
                "level",
                "source",
            ]
            payload = df[[c for c in keep_cols if c in df.columns]].copy()
            concept_daily_saved += self.db.save_df(payload, "concept_daily")

        latest_df = self._request_with_retry(
            self.client.pro.dc_index,
            trade_date=snapshot_date,
        )
        if latest_df is None or latest_df.empty:
            print("  ! 未获取到概念板块清单")
            return
        latest_df = latest_df.copy()
        if "idx_type" in latest_df.columns:
            latest_df = latest_df[latest_df["idx_type"] == idx_type].copy()
        if latest_df.empty:
            print("  ! 概念板块清单为空")
            return
        latest_df = latest_df.rename(columns={"ts_code": "concept_id", "name": "concept_name"})
        latest_df = latest_df[["concept_id", "concept_name"]].dropna().drop_duplicates().copy()
        latest_df["source"] = "tushare_dc_index"
        latest_df["fetched_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        board_saved = self.db.save_df(latest_df, "concept_board")
        print(f"  ✓ 已保存 {board_saved} 条概念板块；concept_daily 新增 {concept_daily_saved} 条")

    def backfill_concept_board_from_daily(self):
        """从 concept_daily 回填 concept_board，避免已有日度数据但主表为空。"""
        import pandas as pd

        df = pd.read_sql_query(
            """
            SELECT concept_id, concept_name
            FROM (
                SELECT
                    concept_id,
                    concept_name,
                    ROW_NUMBER() OVER (
                        PARTITION BY concept_id
                        ORDER BY trade_date DESC
                    ) AS rn
                FROM concept_daily
                WHERE concept_id IS NOT NULL
                  AND TRIM(concept_id) <> ''
                  AND concept_name IS NOT NULL
                  AND TRIM(concept_name) <> ''
            ) t
            WHERE rn = 1
            """,
            self.db.conn,
        )
        if df.empty:
            return 0
        df["source"] = "tushare_dc_index"
        df["fetched_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return self.db.save_df(df, "concept_board")

    def download_concept_members(self, snapshot_date=None, concept_limit=None, request_interval=0.3):
        """通过 Tushare dc_member 下载概念成分股快照。"""
        import pandas as pd

        print("\n[Tushare] 下载概念成分股（dc_member）...")
        snapshot_date = snapshot_date or datetime.now().strftime("%Y%m%d")
        backfilled = self.backfill_concept_board_from_daily()
        if backfilled:
            print(f"  · 已从 concept_daily 回填 {backfilled} 条概念板块主数据")
        concepts = pd.read_sql_query(
            """
            SELECT concept_id, concept_name
            FROM concept_board
            ORDER BY concept_name
            """,
            self.db.conn,
        )
        if concepts.empty:
            self.download_concept_board(start_date=snapshot_date, end_date=snapshot_date, snapshot_date=snapshot_date)
            concepts = pd.read_sql_query(
                """
                SELECT concept_id, concept_name
                FROM concept_board
                ORDER BY concept_name
                """,
                self.db.conn,
            )
        if concepts.empty:
            print("  ! 没有可用概念板块，跳过")
            return

        if concept_limit is not None:
            concepts = concepts.head(int(concept_limit)).copy()

        original_interval = self.request_interval
        self.request_interval = max(self.request_interval, request_interval)
        saved = 0
        try:
            for _, row in tqdm(concepts.iterrows(), total=len(concepts), desc="  概念成分下载"):
                concept_id = row["concept_id"]
                concept_name = row["concept_name"]
                df = self._request_with_retry(
                    self.client.pro.dc_member,
                    trade_date=snapshot_date,
                    ts_code=concept_id,
                )
                if df is None or df.empty:
                    continue
                rename_map = {
                    "ts_code": "concept_id",
                    "con_code": "ts_code",
                    "name": "name",
                }
                for src_col, dst_col in rename_map.items():
                    if src_col in df.columns:
                        df = df.rename(columns={src_col: dst_col})
                if "ts_code" not in df.columns or "name" not in df.columns:
                    continue
                df["concept_id"] = concept_id
                df["concept_name"] = concept_name
                df["snapshot_date"] = snapshot_date
                df["source"] = "tushare_dc_member"
                payload = df[["concept_id", "concept_name", "ts_code", "name", "snapshot_date", "source"]].copy()
                saved += self.db.save_df(payload, "concept_member")
        finally:
            self.request_interval = original_interval

        print(f"  ✓ 已保存 {saved} 条概念成分股")

    def download_limit_up_pool_by_date(self, start_date='20230101', max_trade_dates=None, request_interval=2.0):
        """下载全市场涨停池原始表。"""
        print("\n[AKShare] 下载涨停池（limit_up_pool）...")
        with self._without_proxy_env():
            try:
                import akshare as ak
            except ImportError as exc:
                print(f"  ! 缺少 akshare 依赖，跳过: {exc}")
                return

            end_date = datetime.now().strftime('%Y%m%d')
            trade_dates = self.db.get_trade_dates(start_date, end_date)
            downloaded = self.db.get_downloaded_dates('limit_up_pool')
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
                for trade_date in tqdm(trade_dates, desc="  涨停池下载"):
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
                            "换手率": "turnover_rate",
                            "连板数": "limit_up_days",
                            "首次封板时间": "first_limit_time",
                            "最后封板时间": "last_limit_time",
                            "所属行业": "industry",
                        }
                    )
                    df["ts_code"] = df["symbol"].map(self._ts_code_from_symbol)
                    df["trade_date"] = trade_date
                    df["source"] = "akshare_stock_zt_pool_em"
                    payload = df[
                        [
                            "trade_date",
                            "ts_code",
                            "name",
                            "latest_price",
                            "pct_chg",
                            "amount",
                            "turnover_rate",
                            "limit_up_days",
                            "first_limit_time",
                            "last_limit_time",
                            "industry",
                            "source",
                        ]
                    ].copy()
                    saved += self.db.save_df(payload, "limit_up_pool")
            finally:
                self.request_interval = original_interval

            print(f"  ✓ 已保存 {saved} 条涨停池记录")

    def download_limit_down_pool_by_date(self, start_date='20230101', max_trade_dates=None, request_interval=2.0):
        """下载全市场跌停池原始表。"""
        print("\n[AKShare] 下载跌停池（limit_down_pool）...")
        with self._without_proxy_env():
            try:
                import akshare as ak
            except ImportError as exc:
                print(f"  ! 缺少 akshare 依赖，跳过: {exc}")
                return

            end_date = datetime.now().strftime('%Y%m%d')
            trade_dates = self.db.get_trade_dates(start_date, end_date)
            if len(trade_dates) > 30:
                adjusted_start = trade_dates[-30]
                print(
                    "  · 跌停池接口仅支持最近 30 个交易日，"
                    f"已将起始日期从 {start_date} 自动调整为 {adjusted_start}"
                )
                trade_dates = trade_dates[-30:]
            downloaded = self.db.get_downloaded_dates('limit_down_pool')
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
                for trade_date in tqdm(trade_dates, desc="  跌停池下载"):
                    df = self._request_with_retry(ak.stock_zt_pool_dtgc_em, date=trade_date)
                    if df is None or df.empty:
                        continue
                    df = df.rename(
                        columns={
                            "代码": "symbol",
                            "名称": "name",
                            "最新价": "latest_price",
                            "涨跌幅": "pct_chg",
                            "成交额": "amount",
                            "换手率": "turnover_rate",
                            "所属行业": "industry",
                        }
                    )
                    df["ts_code"] = df["symbol"].map(self._ts_code_from_symbol)
                    df["trade_date"] = trade_date
                    df["source"] = "akshare_stock_zt_pool_dtgc_em"
                    payload = df[
                        [
                            "trade_date",
                            "ts_code",
                            "name",
                            "latest_price",
                            "pct_chg",
                            "amount",
                            "turnover_rate",
                            "industry",
                            "source",
                        ]
                    ].copy()
                    saved += self.db.save_df(payload, "limit_down_pool")
            finally:
                self.request_interval = original_interval

            print(f"  ✓ 已保存 {saved} 条跌停池记录")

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
        with self._without_proxy_env():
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
        with self._without_proxy_env():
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

    def download_custom_universe_fast(
        self,
        stock_codes,
        start_date='20230101',
        benchmark_index_code='000985.CSI',
        universe_name='a_share_mix_500',
        refresh_basics=True,
    ):
        """按给定股票池下载新数据库所需数据。"""
        if not stock_codes:
            print("  ! 自定义股票池为空，无法开始下载")
            return

        stock_codes = sorted(set(stock_codes))
        print("=" * 60)
        print(f"开始下载自定义股票池数据: {universe_name}")
        print(f"股票数量: {len(stock_codes)}")
        print(f"时间范围: {start_date} ~ {datetime.now().strftime('%Y%m%d')}")
        print(f"基准指数: {benchmark_index_code}")
        print("=" * 60)
        start_time = time.time()

        if refresh_basics:
            self.download_stock_basic()
            self.download_trade_cal(start_date)
        self.download_index_daily(start_date, index_code=benchmark_index_code)

        self.download_daily_by_stock(stock_codes, start_date)
        self.download_daily_basic_by_stock(stock_codes, start_date)
        self.download_adj_factor_by_stock(stock_codes, start_date)
        self.download_moneyflow_by_date(start_date)
        self.download_moneyflow_hsgt(start_date)
        self.download_suspend_d_by_stock(stock_codes, start_date)
        self.download_stk_limit_by_stock(stock_codes, start_date)

        self.download_income(start_date, stock_codes=stock_codes)
        self.download_balancesheet(start_date, stock_codes=stock_codes)
        self.download_cashflow(start_date, stock_codes=stock_codes)
        self.download_fina_indicator(start_date, stock_codes=stock_codes)

        elapsed = time.time() - start_time
        print("\n" + "=" * 60)
        print(f"自定义股票池下载完成！耗时: {elapsed/60:.1f} 分钟")
        print("=" * 60)
        self.print_summary()

    def download_p0_base_data_for_universe(
        self,
        stock_codes,
        start_date='20230101',
        benchmark_index_code='000985.CSI',
        universe_name='a_share_mix_500',
        snapshot_date=None,
        include_full_market_daily=True,
        include_full_market_daily_basic=True,
        include_index_classify=True,
        include_concept=False,
        concept_limit=None,
        include_news=False,
        news_stock_limit=None,
        news_request_interval=5.0,
        news_cooldown_every=5,
        news_cooldown_seconds=20.0,
        include_limit_pools=False,
        limit_pool_max_trade_dates=None,
    ):
        """按 P0 特征所需原始表拉取基础数据，不做特征计算。"""
        if not stock_codes:
            print("  ! 自定义股票池为空，无法开始下载")
            return

        stock_codes = sorted(set(stock_codes))
        print("=" * 60)
        print(f"开始准备 P0 基础数据: {universe_name}")
        print(f"股票数量: {len(stock_codes)}")
        print(f"时间范围: {start_date} ~ {datetime.now().strftime('%Y%m%d')}")
        print(f"基准指数: {benchmark_index_code}")
        print(
            "全市场横截面: "
            f"daily={'Y' if include_full_market_daily else 'N'}, "
            f"daily_basic={'Y' if include_full_market_daily_basic else 'N'}"
        )
        print("=" * 60)
        start_time = time.time()

        self.download_stock_basic()
        self.download_trade_cal(start_date)
        self.download_index_daily(start_date, index_code=benchmark_index_code)

        if include_index_classify:
            self.download_index_classify()

        if include_full_market_daily:
            self.download_daily_by_date(start_date)
        else:
            self.download_daily_by_stock(stock_codes, start_date)

        if include_full_market_daily_basic:
            self.download_daily_basic_by_date(start_date)
        else:
            self.download_daily_basic_by_stock(stock_codes, start_date)

        self.download_adj_factor_by_stock(stock_codes, start_date)
        self.download_moneyflow_by_date(start_date)
        self.download_moneyflow_hsgt(start_date)
        self.download_income(start_date, stock_codes=stock_codes)
        self.download_cashflow(start_date, stock_codes=stock_codes)
        self.download_fina_indicator(start_date, stock_codes=stock_codes)

        if include_concept:
            effective_snapshot = snapshot_date or datetime.now().strftime("%Y%m%d")
            self.download_concept_board(
                start_date=start_date,
                end_date=effective_snapshot,
                snapshot_date=effective_snapshot,
            )
            self.download_concept_members(
                snapshot_date=effective_snapshot,
                concept_limit=concept_limit,
            )

        if include_limit_pools:
            self.download_limit_up_pool_by_date(
                start_date=start_date,
                max_trade_dates=limit_pool_max_trade_dates,
            )
            self.download_limit_down_pool_by_date(
                start_date=start_date,
                max_trade_dates=limit_pool_max_trade_dates,
            )

        if include_news:
            effective_news_limit = news_stock_limit if news_stock_limit is not None else len(stock_codes)
            self.download_security_news_by_stock(
                stock_codes=stock_codes,
                stock_limit=effective_news_limit,
                request_interval=news_request_interval,
                cooldown_every=news_cooldown_every,
                cooldown_seconds=news_cooldown_seconds,
            )

        elapsed = time.time() - start_time
        print("\n" + "=" * 60)
        print(f"P0 基础数据准备完成！耗时: {elapsed/60:.1f} 分钟")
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
                  'fina_indicator', 'index_classify', 'concept_board',
                  'concept_member', 'concept_daily', 'limit_up_pool', 'limit_down_pool',
                  'universe_hs300', 'index_daily',
                  'suspend_d', 'stk_limit', 'moneyflow', 'moneyflow_hsgt',
                  'security_news', 'security_limit_event', 'ths_member',
                  'universe_meta', 'universe_members',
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
