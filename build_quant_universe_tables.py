#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""基于通用股票池生成 QUANT 标准表。"""

import argparse
import json
from datetime import datetime

import numpy as np
import pandas as pd

from db_runtime import DB_PATH, connect_db, write_dataframe


def _safe_exchange(code):
    suffix = str(code).split(".")[-1]
    return {"SH": "SSE", "SZ": "SZSE", "BJ": "BSE"}.get(suffix, suffix)


def _rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _trend_label(close, ma20, ma60):
    if pd.isna(close) or pd.isna(ma20) or pd.isna(ma60):
        return None
    if close > ma20 and ma20 > ma60:
        return "uptrend"
    if close < ma20 and ma20 < ma60:
        return "downtrend"
    return "sideways"


class QuantUniverseBuilder:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self.conn = connect_db(db_path)

    def close(self):
        self.conn.close()

    def _create_tables(self):
        ddl_list = [
            """
            CREATE TABLE IF NOT EXISTS effective_universe (
                universe_name TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                snapshot_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                selection_bucket TEXT,
                industry TEXT,
                weight REAL,
                PRIMARY KEY (universe_name, trade_date, ts_code)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS security_master (
                ts_code TEXT PRIMARY KEY,
                name TEXT,
                exchange TEXT,
                market TEXT,
                list_status TEXT,
                list_date TEXT,
                primary_industry_code TEXT,
                source TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS trade_calendar (
                exchange TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                is_open INTEGER,
                pretrade_date TEXT,
                source TEXT,
                PRIMARY KEY (exchange, trade_date)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS security_daily_bar (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                pre_close REAL,
                change REAL,
                pct_chg REAL,
                vol REAL,
                amount REAL,
                turnover_rate REAL,
                ma5 REAL,
                ma10 REAL,
                ma20 REAL,
                ma60 REAL,
                rsi REAL,
                macd REAL,
                macd_signal REAL,
                bb_upper REAL,
                bb_mid REAL,
                bb_lower REAL,
                volume_avg_20d REAL,
                volume_ratio REAL,
                trend TEXT,
                high_52w REAL,
                low_52w REAL,
                recent_closes TEXT,
                recent_dates TEXT,
                source TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS security_adj_factor (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                adj_factor REAL,
                source TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS security_daily_basic (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                pe REAL,
                pe_ttm REAL,
                pb REAL,
                total_mv REAL,
                circ_mv REAL,
                turnover_rate REAL,
                turnover_rate_f REAL,
                ps REAL,
                ps_ttm REAL,
                dv_ratio REAL,
                dv_ttm REAL,
                volume_ratio REAL,
                total_share REAL,
                float_share REAL,
                source TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS security_financial_indicator (
                ts_code TEXT NOT NULL,
                ann_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                report_type TEXT,
                revenue_yoy REAL,
                or_yoy REAL,
                netprofit_yoy REAL,
                eps REAL,
                roe REAL,
                gross_margin REAL,
                netprofit_margin REAL,
                debt_to_assets REAL,
                source TEXT,
                PRIMARY KEY (ts_code, end_date, ann_date)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS security_moneyflow (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                net_mf_amount REAL,
                buy_lg_amount REAL,
                sell_lg_amount REAL,
                buy_elg_amount REAL,
                sell_elg_amount REAL,
                main_net_mf_amount REAL,
                main_net_mf_ratio REAL,
                source TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS market_daily_state (
                trade_date TEXT PRIMARY KEY,
                benchmark_index_code TEXT,
                market_return_1d REAL,
                market_return_5d REAL,
                northbound_net_inflow REAL,
                limit_up_count INTEGER,
                limit_down_count INTEGER,
                breadth_indicator REAL,
                sentiment_ratio REAL,
                sector_rotation_score REAL,
                vix_level REAL,
                source TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS security_limit_event (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                name TEXT,
                limit_up_flag INTEGER,
                limit_down_flag INTEGER,
                limit_up_days INTEGER,
                blowup_count INTEGER,
                source TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
            """,
        ]
        for ddl in ddl_list:
            self.conn.execute(ddl)
        self.conn.commit()

    def _replace_table(self, table_name, df):
        self.conn.execute(f"DELETE FROM {table_name}")
        if df is not None and not df.empty:
            write_dataframe(self.conn, table_name, df, mode="append")
        self.conn.commit()
        return 0 if df is None else len(df)

    def _resolve_benchmark(self, universe_name, benchmark_index_code=None):
        if benchmark_index_code:
            return benchmark_index_code
        row = self.conn.execute(
            """
            SELECT benchmark_index_code
            FROM universe_meta
            WHERE universe_name = ?
            """,
            (universe_name,),
        ).fetchone()
        return row[0] if row and row[0] else "000985.CSI"

    def _load_effective_universe(self, universe_name, start_date=None, end_date=None):
        trade_cal = pd.read_sql_query(
            """
            SELECT cal_date AS trade_date
            FROM trade_cal
            WHERE is_open = 1
            ORDER BY cal_date
            """,
            self.conn,
        )
        snapshots = pd.read_sql_query(
            """
            SELECT universe_name, snapshot_date, ts_code, selection_bucket, industry, weight
            FROM universe_members
            WHERE universe_name = ?
            ORDER BY snapshot_date, ts_code
            """,
            self.conn,
            params=(universe_name,),
        )
        if trade_cal.empty or snapshots.empty:
            return pd.DataFrame(
                columns=[
                    "universe_name",
                    "trade_date",
                    "snapshot_date",
                    "ts_code",
                    "selection_bucket",
                    "industry",
                    "weight",
                ]
            )

        min_snapshot_date = snapshots["snapshot_date"].min()
        if start_date is None:
            start_date = min_snapshot_date
        if end_date is None:
            end_date = trade_cal["trade_date"].max()

        trade_cal = trade_cal[
            (trade_cal["trade_date"] >= start_date) & (trade_cal["trade_date"] <= end_date)
        ].copy()
        snapshot_dates = (
            snapshots[["snapshot_date"]].drop_duplicates().sort_values("snapshot_date").reset_index(drop=True)
        )
        trade_cal = trade_cal.sort_values("trade_date").reset_index(drop=True)
        trade_cal["trade_date_num"] = pd.to_numeric(trade_cal["trade_date"])
        snapshot_dates["snapshot_date_num"] = pd.to_numeric(snapshot_dates["snapshot_date"])
        mapped = pd.merge_asof(
            trade_cal,
            snapshot_dates,
            left_on="trade_date_num",
            right_on="snapshot_date_num",
            direction="backward",
        )
        mapped = mapped.dropna(subset=["snapshot_date"]).copy()
        effective = mapped.merge(snapshots, on="snapshot_date", how="inner")
        effective["universe_name"] = universe_name
        effective = effective[
            [
                "universe_name",
                "trade_date",
                "snapshot_date",
                "ts_code",
                "selection_bucket",
                "industry",
                "weight",
            ]
        ].copy()
        return effective.sort_values(["trade_date", "ts_code"]).reset_index(drop=True)

    def build(self, universe_name, start_date=None, end_date=None, benchmark_index_code=None):
        self._create_tables()
        benchmark_index_code = self._resolve_benchmark(universe_name, benchmark_index_code)
        effective = self._load_effective_universe(
            universe_name=universe_name,
            start_date=start_date,
            end_date=end_date,
        )
        if effective.empty:
            raise ValueError(f"universe_members[{universe_name}] 或 trade_cal 无可用数据，无法构建标准表")

        start_date = effective["trade_date"].min()
        end_date = effective["trade_date"].max()
        universe_ts_codes = sorted(effective["ts_code"].unique().tolist())

        summary = {}
        summary["effective_universe"] = self._replace_table("effective_universe", effective)

        stock_basic = pd.read_sql_query(
            """
            SELECT ts_code, name, market, list_status, list_date, industry
            FROM stock_basic
            WHERE ts_code IN ({})
            """.format(",".join(["?"] * len(universe_ts_codes))),
            self.conn,
            params=universe_ts_codes,
        )
        stock_basic["exchange"] = stock_basic["ts_code"].map(_safe_exchange)
        stock_basic["source"] = "stock_basic"
        stock_basic = stock_basic[
            [
                "ts_code",
                "name",
                "exchange",
                "market",
                "list_status",
                "list_date",
                "industry",
                "source",
            ]
        ].rename(columns={"industry": "primary_industry_code"}).sort_values("ts_code")
        summary["security_master"] = self._replace_table("security_master", stock_basic)

        exchanges = sorted(stock_basic["exchange"].dropna().unique().tolist()) or ["SSE", "SZSE"]
        trade_cal = pd.read_sql_query(
            """
            SELECT cal_date AS trade_date, is_open, pretrade_date
            FROM trade_cal
            WHERE cal_date >= ? AND cal_date <= ?
            ORDER BY cal_date
            """,
            self.conn,
            params=(start_date, end_date),
        )
        trade_calendar_frames = []
        for exchange in exchanges:
            tmp = trade_cal.copy()
            tmp["exchange"] = exchange
            tmp["source"] = "trade_cal"
            trade_calendar_frames.append(tmp)
        trade_calendar = pd.concat(trade_calendar_frames, ignore_index=True)
        trade_calendar = trade_calendar[
            ["exchange", "trade_date", "is_open", "pretrade_date", "source"]
        ]
        summary["trade_calendar"] = self._replace_table("trade_calendar", trade_calendar)

        adj_factor = pd.read_sql_query(
            """
            SELECT a.ts_code, a.trade_date, a.adj_factor
            FROM adj_factor a
            JOIN effective_universe u
              ON u.ts_code = a.ts_code AND u.trade_date = a.trade_date
            """,
            self.conn,
        )
        adj_factor["source"] = "adj_factor"
        adj_factor = adj_factor.sort_values(["ts_code", "trade_date"])
        summary["security_adj_factor"] = self._replace_table("security_adj_factor", adj_factor)

        daily_basic = pd.read_sql_query(
            """
            SELECT d.ts_code, d.trade_date, d.pe, d.pe_ttm, d.pb, d.total_mv, d.circ_mv,
                   d.turnover_rate, d.turnover_rate_f, d.ps, d.ps_ttm, d.dv_ratio, d.dv_ttm,
                   d.volume_ratio, d.total_share, d.float_share
            FROM daily_basic d
            JOIN effective_universe u
              ON u.ts_code = d.ts_code AND u.trade_date = d.trade_date
            """,
            self.conn,
        )
        daily_basic["source"] = "daily_basic"
        daily_basic = daily_basic.sort_values(["ts_code", "trade_date"])
        summary["security_daily_basic"] = self._replace_table("security_daily_basic", daily_basic)

        daily = pd.read_sql_query(
            """
            SELECT d.ts_code, d.trade_date, d.open, d.high, d.low, d.close, d.pct_chg, d.vol, d.amount
            FROM daily d
            JOIN effective_universe u
              ON u.ts_code = d.ts_code AND u.trade_date = d.trade_date
            """,
            self.conn,
        )
        bar = daily.merge(
            daily_basic[["ts_code", "trade_date", "turnover_rate"]],
            on=["ts_code", "trade_date"],
            how="left",
        ).merge(
            adj_factor[["ts_code", "trade_date", "adj_factor"]],
            on=["ts_code", "trade_date"],
            how="left",
        )
        bar = bar.sort_values(["ts_code", "trade_date"]).reset_index(drop=True)

        def _calc_bar_one_stock(ts_code, group):
            group = group.sort_values("trade_date").copy()
            group["ts_code"] = ts_code
            adj = group["adj_factor"].fillna(1.0)
            adj_close = group["close"] * adj
            adj_high = group["high"] * adj
            adj_low = group["low"] * adj

            group["pre_close"] = group["close"].shift(1)
            group["change"] = group["close"] - group["pre_close"]
            group["ma5"] = adj_close.rolling(5, min_periods=5).mean()
            group["ma10"] = adj_close.rolling(10, min_periods=10).mean()
            group["ma20"] = adj_close.rolling(20, min_periods=20).mean()
            group["ma60"] = adj_close.rolling(60, min_periods=60).mean()
            group["rsi"] = _rsi(adj_close, period=14)

            ema12 = adj_close.ewm(span=12, adjust=False, min_periods=12).mean()
            ema26 = adj_close.ewm(span=26, adjust=False, min_periods=26).mean()
            group["macd"] = ema12 - ema26
            group["macd_signal"] = group["macd"].ewm(span=9, adjust=False, min_periods=9).mean()

            group["bb_mid"] = adj_close.rolling(20, min_periods=20).mean()
            bb_std = adj_close.rolling(20, min_periods=20).std(ddof=0)
            group["bb_upper"] = group["bb_mid"] + 2 * bb_std
            group["bb_lower"] = group["bb_mid"] - 2 * bb_std

            group["volume_avg_20d"] = group["vol"].rolling(20, min_periods=20).mean()
            group["volume_ratio"] = group["vol"] / group["volume_avg_20d"].replace(0, np.nan)
            group["high_52w"] = adj_high.rolling(252, min_periods=20).max()
            group["low_52w"] = adj_low.rolling(252, min_periods=20).min()
            group["trend"] = [
                _trend_label(c, m20, m60)
                for c, m20, m60 in zip(adj_close, group["ma20"], group["ma60"])
            ]
            group["recent_closes"] = [
                json.dumps([None if pd.isna(v) else round(float(v), 4) for v in vals], ensure_ascii=False)
                for vals in group["close"].rolling(5, min_periods=1)
            ]
            group["recent_dates"] = [
                json.dumps(list(vals), ensure_ascii=False)
                for vals in group["trade_date"].rolling(5, min_periods=1)
            ]
            return group

        bar_frames = []
        for ts_code, group in bar.groupby("ts_code", sort=False):
            bar_frames.append(_calc_bar_one_stock(ts_code, group))
        bar = pd.concat(bar_frames, ignore_index=True) if bar_frames else bar.iloc[0:0].copy()
        bar["source"] = "daily+daily_basic+adj_factor"
        bar = bar[
            [
                "ts_code", "trade_date", "open", "high", "low", "close", "pre_close", "change",
                "pct_chg", "vol", "amount", "turnover_rate", "ma5", "ma10", "ma20", "ma60",
                "rsi", "macd", "macd_signal", "bb_upper", "bb_mid", "bb_lower", "volume_avg_20d",
                "volume_ratio", "trend", "high_52w", "low_52w", "recent_closes", "recent_dates", "source",
            ]
        ]
        summary["security_daily_bar"] = self._replace_table("security_daily_bar", bar)

        income = pd.read_sql_query(
            """
            SELECT ts_code, ann_date, end_date, report_type, revenue, oper_cost, n_income, n_income_attr_p
            FROM income
            WHERE ts_code IN ({})
            """.format(",".join(["?"] * len(universe_ts_codes))),
            self.conn,
            params=universe_ts_codes,
        )
        balancesheet = pd.read_sql_query(
            """
            SELECT ts_code, ann_date, end_date, report_type, total_assets, total_liab
            FROM balancesheet
            WHERE ts_code IN ({})
            """.format(",".join(["?"] * len(universe_ts_codes))),
            self.conn,
            params=universe_ts_codes,
        )
        fina = pd.read_sql_query(
            """
            SELECT ts_code, ann_date, end_date, roe
            FROM fina_indicator
            WHERE ts_code IN ({})
            """.format(",".join(["?"] * len(universe_ts_codes))),
            self.conn,
            params=universe_ts_codes,
        )

        for df in [income, balancesheet, fina]:
            if not df.empty:
                df["ann_date"] = df["ann_date"].fillna("")
                df["end_date"] = df["end_date"].fillna("")

        fin = income.merge(
            balancesheet,
            on=["ts_code", "ann_date", "end_date", "report_type"],
            how="outer",
            suffixes=("", "_bs"),
        ).merge(
            fina,
            on=["ts_code", "ann_date", "end_date"],
            how="left",
        )
        fin = fin.sort_values(["ts_code", "end_date", "ann_date", "report_type"]).copy()
        fin["prev_end_date"] = fin["end_date"].apply(
            lambda x: f"{int(x) - 10000:08d}" if x and str(x).isdigit() else None
        )
        prev_ref = fin[["ts_code", "end_date", "revenue", "n_income_attr_p"]].rename(
            columns={
                "end_date": "prev_end_date",
                "revenue": "prev_revenue",
                "n_income_attr_p": "prev_n_income_attr_p",
            }
        )
        fin = fin.merge(prev_ref, on=["ts_code", "prev_end_date"], how="left")
        fin["revenue_yoy"] = np.where(
            fin["prev_revenue"].notna() & (fin["prev_revenue"] != 0),
            (fin["revenue"] - fin["prev_revenue"]) / fin["prev_revenue"],
            np.nan,
        )
        fin["or_yoy"] = fin["revenue_yoy"]
        fin["netprofit_yoy"] = np.where(
            fin["prev_n_income_attr_p"].notna() & (fin["prev_n_income_attr_p"] != 0),
            (fin["n_income_attr_p"] - fin["prev_n_income_attr_p"]) / fin["prev_n_income_attr_p"],
            np.nan,
        )
        fin["gross_margin"] = np.where(
            fin["revenue"].notna() & (fin["revenue"] != 0) & fin["oper_cost"].notna(),
            (fin["revenue"] - fin["oper_cost"]) / fin["revenue"],
            np.nan,
        )
        fin["netprofit_margin"] = np.where(
            fin["revenue"].notna() & (fin["revenue"] != 0) & fin["n_income"].notna(),
            fin["n_income"] / fin["revenue"],
            np.nan,
        )
        fin["debt_to_assets"] = np.where(
            fin["total_assets"].notna() & (fin["total_assets"] != 0) & fin["total_liab"].notna(),
            fin["total_liab"] / fin["total_assets"],
            np.nan,
        )
        fin["eps"] = np.nan
        fin["source"] = "income+balancesheet+fina_indicator"
        fin = fin[
            [
                "ts_code", "ann_date", "end_date", "report_type", "revenue_yoy", "or_yoy",
                "netprofit_yoy", "eps", "roe", "gross_margin", "netprofit_margin",
                "debt_to_assets", "source",
            ]
        ]
        fin = fin[fin["ann_date"] != ""].copy()
        summary["security_financial_indicator"] = self._replace_table("security_financial_indicator", fin)

        moneyflow = pd.read_sql_query(
            """
            SELECT m.ts_code, m.trade_date, m.net_mf_amount, m.buy_lg_amount, m.sell_lg_amount,
                   m.buy_elg_amount, m.sell_elg_amount
            FROM moneyflow m
            JOIN effective_universe u
              ON u.ts_code = m.ts_code AND u.trade_date = m.trade_date
            """,
            self.conn,
        )
        moneyflow = moneyflow.merge(
            daily[["ts_code", "trade_date", "amount"]],
            on=["ts_code", "trade_date"],
            how="left",
        )
        moneyflow["main_net_mf_amount"] = (
            moneyflow["buy_lg_amount"].fillna(0)
            + moneyflow["buy_elg_amount"].fillna(0)
            - moneyflow["sell_lg_amount"].fillna(0)
            - moneyflow["sell_elg_amount"].fillna(0)
        )
        moneyflow["main_net_mf_ratio"] = np.where(
            moneyflow["amount"].notna() & (moneyflow["amount"] != 0),
            moneyflow["main_net_mf_amount"] / moneyflow["amount"],
            np.nan,
        )
        moneyflow["source"] = "moneyflow+daily"
        moneyflow = moneyflow[
            [
                "ts_code", "trade_date", "net_mf_amount", "buy_lg_amount", "sell_lg_amount",
                "buy_elg_amount", "sell_elg_amount", "main_net_mf_amount", "main_net_mf_ratio", "source",
            ]
        ].sort_values(["ts_code", "trade_date"])
        summary["security_moneyflow"] = self._replace_table("security_moneyflow", moneyflow)

        limit_event = pd.read_sql_query(
            """
            SELECT d.ts_code, d.trade_date, sb.name, d.close, s.up_limit, s.down_limit
            FROM daily d
            JOIN stk_limit s
              ON s.ts_code = d.ts_code AND s.trade_date = d.trade_date
            JOIN effective_universe u
              ON u.ts_code = d.ts_code AND u.trade_date = d.trade_date
            LEFT JOIN stock_basic sb
              ON sb.ts_code = d.ts_code
            """,
            self.conn,
        )
        limit_event["limit_up_flag"] = np.where(
            limit_event["up_limit"].notna() & limit_event["close"].notna()
            & (limit_event["close"] >= limit_event["up_limit"] * 0.999),
            1,
            0,
        )
        limit_event["limit_down_flag"] = np.where(
            limit_event["down_limit"].notna() & limit_event["close"].notna()
            & (limit_event["close"] <= limit_event["down_limit"] * 1.001),
            1,
            0,
        )

        def _streak(ts_code, group):
            group = group.copy()
            group["ts_code"] = ts_code
            streak = 0
            out = []
            for flag in group["limit_up_flag"].tolist():
                if flag == 1:
                    streak += 1
                else:
                    streak = 0
                out.append(streak if streak > 0 else None)
            group["limit_up_days"] = out
            return group

        limit_event = limit_event.sort_values(["ts_code", "trade_date"])
        limit_frames = []
        for ts_code, group in limit_event.groupby("ts_code", sort=False):
            limit_frames.append(_streak(ts_code, group))
        limit_event = (
            pd.concat(limit_frames, ignore_index=True) if limit_frames else limit_event.iloc[0:0].copy()
        )
        limit_event["blowup_count"] = np.nan
        limit_event["source"] = "daily+stk_limit"
        limit_event = limit_event[
            [
                "ts_code", "trade_date", "name", "limit_up_flag", "limit_down_flag",
                "limit_up_days", "blowup_count", "source",
            ]
        ]
        summary["security_limit_event"] = self._replace_table("security_limit_event", limit_event)

        market = pd.read_sql_query(
            """
            SELECT trade_date, benchmark_index_code, market_return_1d, market_return_5d,
                   breadth_indicator, sector_rotation_score, vix_level
            FROM market_features
            WHERE trade_date >= ? AND trade_date <= ?
              AND benchmark_index_code = ?
            """,
            self.conn,
            params=(start_date, end_date, benchmark_index_code),
        )
        hsgt = pd.read_sql_query(
            """
            SELECT trade_date, north_money AS northbound_net_inflow
            FROM moneyflow_hsgt
            WHERE trade_date >= ? AND trade_date <= ?
            """,
            self.conn,
            params=(start_date, end_date),
        )
        counts = (
            limit_event.groupby("trade_date", as_index=False)
            .agg(
                limit_up_count=("limit_up_flag", "sum"),
                limit_down_count=("limit_down_flag", "sum"),
            )
        )
        trade_dates = pd.read_sql_query(
            """
            SELECT cal_date AS trade_date
            FROM trade_cal
            WHERE is_open = 1 AND cal_date >= ? AND cal_date <= ?
            ORDER BY cal_date
            """,
            self.conn,
            params=(start_date, end_date),
        )
        market = trade_dates.merge(market, on="trade_date", how="left")
        if "benchmark_index_code" not in market.columns:
            market["benchmark_index_code"] = benchmark_index_code
        market["benchmark_index_code"] = market["benchmark_index_code"].fillna(benchmark_index_code)
        market = market.merge(hsgt, on="trade_date", how="left").merge(counts, on="trade_date", how="left")
        market["limit_up_count"] = market["limit_up_count"].fillna(0).astype(int)
        market["limit_down_count"] = market["limit_down_count"].fillna(0).astype(int)
        market["sentiment_ratio"] = (market["limit_up_count"] + 1) / (market["limit_down_count"] + 1)
        market["source"] = "market_features+moneyflow_hsgt+daily+stk_limit"
        summary["market_daily_state"] = self._replace_table("market_daily_state", market)

        return {
            "universe_name": universe_name,
            "benchmark_index_code": benchmark_index_code,
            "start_date": start_date,
            "end_date": end_date,
            "universe_stock_count": len(universe_ts_codes),
            "table_rows": summary,
        }


def parse_args():
    parser = argparse.ArgumentParser(description="生成通用股票池版 QUANT 标准表")
    parser.add_argument("--db-path", default=DB_PATH, help="数据库连接，默认 MySQL")
    parser.add_argument("--universe-name", default="a_share_mix_500", help="股票池名称")
    parser.add_argument("--start-date", default=None, help="开始日期 YYYYMMDD，默认取快照最早日")
    parser.add_argument("--end-date", default=None, help="结束日期 YYYYMMDD，默认取交易日历最大日期")
    parser.add_argument("--benchmark-index-code", default=None, help="基准指数代码，默认取 universe_meta")
    return parser.parse_args()


def main():
    args = parse_args()
    builder = QuantUniverseBuilder(db_path=args.db_path)
    try:
        result = builder.build(
            universe_name=args.universe_name,
            start_date=args.start_date,
            end_date=args.end_date,
            benchmark_index_code=args.benchmark_index_code,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        builder.close()


if __name__ == "__main__":
    main()
