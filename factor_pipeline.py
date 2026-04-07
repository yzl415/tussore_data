#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""10 因子最小可运行脚手架：增量取数 + 因子计算 + 落库"""

import argparse
import uuid
import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from data_downloader import DataDownloader
from db_manager import DBManager, DB_PATH


class TenFactorCalculator:
    def __init__(self, db_path=DB_PATH):
        self.db = DBManager(db_path)

    def close(self):
        self.db.close()

    def _latest_trade_date(self):
        row = self.db.conn.execute("SELECT MAX(trade_date) FROM daily").fetchone()
        if not row or not row[0]:
            raise ValueError("daily 表无数据，请先执行取数")
        return row[0]

    def _latest_hs300_members(self, asof_date):
        row = self.db.conn.execute(
            "SELECT MAX(trade_date) FROM universe_hs300 WHERE trade_date <= ?",
            (asof_date,),
        ).fetchone()
        if not row or not row[0]:
            return pd.DataFrame(columns=["ts_code"])
        snap_date = row[0]
        return pd.read_sql_query(
            "SELECT ts_code FROM universe_hs300 WHERE trade_date = ?",
            self.db.conn,
            params=(snap_date,),
        )

    @staticmethod
    def _minus_days(date_str, days):
        dt = datetime.strptime(date_str, "%Y%m%d")
        return (dt - timedelta(days=days)).strftime("%Y%m%d")

    @staticmethod
    def _prev_year_same_period(end_date):
        # 例如 20240930 -> 20230930
        return f"{int(end_date) - 10000:08d}"

    @staticmethod
    def _latest_report(df):
        if df.empty:
            return df
        keep_cols = [c for c in df.columns]
        tmp = df[keep_cols].copy()
        tmp["ann_date"] = tmp["ann_date"].fillna("")
        tmp["end_date"] = tmp["end_date"].fillna("")
        tmp = tmp.sort_values(["ts_code", "ann_date", "end_date"])
        return tmp.groupby("ts_code", as_index=False).tail(1)

    def _calc_growth_factor(
        self,
        table_name,
        value_col,
        factor_name,
        asof_date,
        require_positive_prev=False,
        min_prev_to_current_ratio=None,
    ):
        sql = f"""
            SELECT ts_code, ann_date, end_date, report_type, {value_col}
            FROM {table_name}
            WHERE ann_date IS NOT NULL AND ann_date <> '' AND ann_date <= ?
        """
        df = pd.read_sql_query(sql, self.db.conn, params=(asof_date,))
        if df.empty:
            return pd.DataFrame(columns=["ts_code", factor_name])

        # 合并报表口径，避免同一报告期重复
        if "report_type" in df.columns:
            df = df[df["report_type"].astype(str) == "1"].copy()
            if df.empty:
                return pd.DataFrame(columns=["ts_code", factor_name])

        latest = self._latest_report(df[["ts_code", "ann_date", "end_date", value_col]])
        if latest.empty:
            return pd.DataFrame(columns=["ts_code", factor_name])

        latest = latest.rename(columns={value_col: "current_value"})
        latest["prev_end_date"] = latest["end_date"].map(self._prev_year_same_period)

        prev = df[["ts_code", "end_date", value_col]].rename(columns={value_col: "prev_value"})
        merged = latest.merge(
            prev,
            left_on=["ts_code", "prev_end_date"],
            right_on=["ts_code", "end_date"],
            how="left",
        )
        denom = merged["prev_value"]
        valid = (denom != 0) & merged["prev_value"].notna()
        if require_positive_prev:
            valid &= denom > 0
        if min_prev_to_current_ratio is not None:
            current_abs = merged["current_value"].abs()
            prev_ratio = denom.abs() / current_abs.replace(0, np.nan)
            prev_ratio = prev_ratio.where(current_abs != 0, np.inf)
            valid &= prev_ratio >= float(min_prev_to_current_ratio)
        merged[factor_name] = np.where(
            valid,
            (merged["current_value"] - merged["prev_value"]) / denom,
            np.nan,
        )
        return merged[["ts_code", factor_name]]

    def _calc_fina_indicator_factors(self, asof_date):
        sql = """
            SELECT ts_code, ann_date, end_date, roe, q_roe, q_dt_roe
            FROM fina_indicator
            WHERE ann_date IS NOT NULL AND ann_date <> '' AND ann_date <= ?
        """
        df = pd.read_sql_query(sql, self.db.conn, params=(asof_date,))
        if df.empty:
            return pd.DataFrame(columns=["ts_code", "roe_q", "roe_ytd", "roe_q_dt"])

        latest = self._latest_report(df)
        if latest.empty:
            return pd.DataFrame(columns=["ts_code", "roe_q", "roe_ytd", "roe_q_dt"])

        latest = latest.rename(
            columns={
                "q_roe": "roe_q",
                "roe": "roe_ytd",
                "q_dt_roe": "roe_q_dt",
            }
        )
        return latest[["ts_code", "roe_q", "roe_ytd", "roe_q_dt"]]

    def _calc_tech_factors(self, asof_date, lookback_days=240):
        start_date = self._minus_days(asof_date, lookback_days)
        daily_sql = """
            SELECT ts_code, trade_date, high, low, close
            FROM daily
            WHERE trade_date >= ? AND trade_date <= ?
        """
        adj_sql = """
            SELECT ts_code, trade_date, adj_factor
            FROM adj_factor
            WHERE trade_date >= ? AND trade_date <= ?
        """
        daily = pd.read_sql_query(daily_sql, self.db.conn, params=(start_date, asof_date))
        adj = pd.read_sql_query(adj_sql, self.db.conn, params=(start_date, asof_date))
        if daily.empty or adj.empty:
            return pd.DataFrame(columns=["ts_code", "bias10", "trix10", "cci10"])

        df = daily.merge(adj, on=["ts_code", "trade_date"], how="inner")
        if df.empty:
            return pd.DataFrame(columns=["ts_code", "bias10", "trix10", "cci10"])

        asof_adj = (
            df[df["trade_date"] == asof_date][["ts_code", "adj_factor"]]
            .rename(columns={"adj_factor": "asof_adj_factor"})
            .drop_duplicates(subset=["ts_code"])
        )
        if asof_adj.empty:
            return pd.DataFrame(columns=["ts_code", "bias10", "trix10", "cci10"])

        df = df.merge(asof_adj, on="ts_code", how="inner")
        df["scale"] = df["adj_factor"] / df["asof_adj_factor"]
        df["qfq_close"] = df["close"] * df["scale"]
        df["qfq_high"] = df["high"] * df["scale"]
        df["qfq_low"] = df["low"] * df["scale"]

        def _calc_one_stock(g):
            g = g.sort_values("trade_date")
            if g["trade_date"].iloc[-1] != asof_date or len(g) < 30:
                return pd.Series({"bias10": np.nan, "trix10": np.nan, "cci10": np.nan})

            close = g["qfq_close"].astype(float)
            high = g["qfq_high"].astype(float)
            low = g["qfq_low"].astype(float)

            ma10 = close.rolling(10).mean()
            bias10 = np.nan
            if pd.notna(ma10.iloc[-1]) and ma10.iloc[-1] != 0:
                bias10 = (close.iloc[-1] - ma10.iloc[-1]) / ma10.iloc[-1] * 100.0

            ema1 = close.ewm(span=10, adjust=False).mean()
            ema2 = ema1.ewm(span=10, adjust=False).mean()
            ema3 = ema2.ewm(span=10, adjust=False).mean()
            trix = ema3.pct_change() * 100.0
            trix10 = trix.iloc[-1]

            tp = (high + low + close) / 3.0
            ma_tp = tp.rolling(10).mean()
            mad = tp.rolling(10).apply(
                lambda x: np.mean(np.abs(x - np.mean(x))),
                raw=True,
            )
            denom = 0.015 * mad
            cci = (tp - ma_tp) / denom
            cci10 = cci.iloc[-1]
            return pd.Series({"bias10": bias10, "trix10": trix10, "cci10": cci10})

        tech = df.groupby("ts_code", sort=False).apply(_calc_one_stock).reset_index()
        return tech

    def compute_ten_factors(self, asof_date=None, lookback_days=240, pool="hs300", factor_version="v1"):
        if asof_date is None:
            asof_date = self._latest_trade_date()
        run_id = f"factor_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        calc_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 1-3 成长因子
        f1 = self._calc_growth_factor(
            "balancesheet",
            "total_hldr_eqy_exc_min_int",
            "net_asset_growth_rate",
            asof_date,
        )
        f2 = self._calc_growth_factor(
            "income",
            "total_profit",
            "total_profit_growth_rate",
            asof_date,
            require_positive_prev=True,
            min_prev_to_current_ratio=0.05,
        )
        f3 = self._calc_growth_factor(
            "income",
            "n_income_attr_p",
            "parent_np_growth_rate",
            asof_date,
        )

        # 4-6 ROE 因子
        f_roe = self._calc_fina_indicator_factors(asof_date)

        # 7 现金流增长因子
        f7 = self._calc_growth_factor(
            "cashflow",
            "n_cash_flows_fnc_act",
            "financing_cf_growth_rate",
            asof_date,
            min_prev_to_current_ratio=0.05,
        )

        # 8-10 技术因子
        f_tech = self._calc_tech_factors(asof_date, lookback_days=lookback_days)

        # 合并为宽表
        merged = None
        for df in [f1, f2, f3, f_roe, f7, f_tech]:
            if df is None or df.empty:
                continue
            merged = df if merged is None else merged.merge(df, on="ts_code", how="outer")

        if merged is None or merged.empty:
            print("未计算出任何因子值，请先检查数据下载是否完整。")
            return pd.DataFrame(columns=["trade_date", "ts_code", "factor_name", "factor_value"])

        # 保留当前上市股票
        stock = pd.read_sql_query(
            """
            SELECT ts_code
            FROM stock_basic
            WHERE COALESCE(list_status, '') IN ('', 'L')
              AND list_date <= ?
            """,
            self.db.conn,
            params=(asof_date,),
        )
        if not stock.empty:
            merged = merged.merge(stock, on="ts_code", how="inner")

        if pool == "hs300":
            hs300 = self._latest_hs300_members(asof_date)
            if hs300.empty:
                print("未找到 asof_date 对应的 HS300 成分，已回退为全市场。")
            else:
                merged = merged.merge(hs300, on="ts_code", how="inner")

        # 宽转长，落库
        long_df = merged.melt(
            id_vars=["ts_code"],
            var_name="factor_name",
            value_name="factor_value",
        ).dropna(subset=["factor_value"])
        long_df["trade_date"] = asof_date
        long_df["factor_version"] = factor_version
        long_df["run_id"] = run_id
        long_df["calc_time"] = calc_time
        long_df = long_df[
            ["trade_date", "ts_code", "factor_name", "factor_value",
             "factor_version", "run_id", "calc_time"]
        ]

        saved = self.db.save_df(long_df, "factor_values")
        print(f"因子计算完成: {asof_date}, 股票池={pool}, 版本={factor_version}, 保存 {saved} 条记录")

        cov = (
            long_df.groupby("factor_name")["ts_code"]
            .count()
            .sort_values(ascending=False)
            .rename("coverage")
        )
        print("\n因子覆盖数:")
        for name, cnt in cov.items():
            print(f"  {name:28s} {cnt:>6d}")
        return long_df


def prepare_data(token, db_path=DB_PATH, start_date="20230101", request_interval=0.3, scope="hs300_fast"):
    downloader = DataDownloader(token=token, db_path=db_path, request_interval=request_interval)
    try:
        if scope == "all":
            downloader.download_all(start_date)
        else:
            downloader.download_hs300_fast(start_date)
    finally:
        downloader.close()


def parse_args():
    parser = argparse.ArgumentParser(description="10 因子最小可运行取数+计算脚手架")
    parser.add_argument(
        "--mode",
        choices=["all", "prepare", "compute"],
        default="all",
        help="all: 取数+计算; prepare: 仅取数; compute: 仅读库计算",
    )
    parser.add_argument("--token", default=os.getenv("TUSHARE_TOKEN"), help="Tushare Token")
    parser.add_argument("--db-path", default=DB_PATH, help="数据库连接，默认 MySQL")
    parser.add_argument("--start-date", default="20230101", help="取数开始日期 YYYYMMDD")
    parser.add_argument("--asof-date", default=None, help="计算截面日期 YYYYMMDD，默认 daily 表最新交易日")
    parser.add_argument("--lookback-days", type=int, default=240, help="技术因子回看自然日天数")
    parser.add_argument("--request-interval", type=float, default=0.3, help="接口请求间隔（秒）")
    parser.add_argument("--pool", choices=["hs300", "all"], default="hs300", help="因子计算股票池")
    parser.add_argument("--factor-version", default="v1", help="因子版本号")
    parser.add_argument("--prepare-scope", choices=["hs300_fast", "all"], default="hs300_fast", help="prepare取数范围")
    return parser.parse_args()


def main():
    args = parse_args()

    if args.mode in ("all", "prepare"):
        if not args.token:
            raise SystemExit("mode=all/prepare 需要 --token 或环境变量 TUSHARE_TOKEN")
        prepare_data(
            token=args.token,
            db_path=args.db_path,
            start_date=args.start_date,
            request_interval=args.request_interval,
            scope=args.prepare_scope,
        )

    if args.mode in ("all", "compute"):
        calc = TenFactorCalculator(db_path=args.db_path)
        try:
            calc.compute_ten_factors(
                asof_date=args.asof_date,
                lookback_days=args.lookback_days,
                pool=args.pool,
                factor_version=args.factor_version,
            )
        except ValueError as exc:
            print(str(exc))
        finally:
            calc.close()


if __name__ == "__main__":
    main()
