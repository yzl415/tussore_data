#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""面板列指标计算：分位超额收益、分位换手、IC、IR。"""

import argparse
import json
import os
import uuid
from bisect import bisect_right
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from data_downloader import DataDownloader
from db_manager import DBManager, DB_PATH


class PanelMetricsCalculator:
    def __init__(self, db_path=DB_PATH):
        self.db = DBManager(db_path)

    def close(self):
        self.db.close()

    @staticmethod
    def _minus_days(date_str, days):
        dt = datetime.strptime(date_str, "%Y%m%d")
        return (dt - timedelta(days=days)).strftime("%Y%m%d")

    @staticmethod
    def _annual_factor(freq):
        return {"D": 250.0, "W": 50.0, "M": 12.0}.get(freq, 250.0)

    @staticmethod
    def _parse_factor_group_weight_overrides(spec):
        overrides = {}
        if not spec:
            return overrides
        for item in spec.split(","):
            token = item.strip()
            if not token:
                continue
            if "=" not in token:
                raise ValueError(
                    "factor_group_weight_overrides 格式错误，需形如 cci10=equal 或 cci10=market_cap:total_mv"
                )
            factor_name, rule = token.split("=", 1)
            factor_name = factor_name.strip()
            rule = rule.strip()
            if not factor_name or not rule:
                raise ValueError(
                    "factor_group_weight_overrides 格式错误，需形如 cci10=equal 或 cci10=market_cap:total_mv"
                )
            if ":" in rule:
                mode, field = rule.split(":", 1)
            else:
                mode, field = rule, None
            mode = mode.strip()
            field = field.strip() if field else None
            if mode not in ("equal", "market_cap"):
                raise ValueError("factor_group_weight_overrides 仅支持 equal 或 market_cap[:circ_mv|total_mv]")
            if mode == "market_cap" and field not in (None, "circ_mv", "total_mv"):
                raise ValueError("factor_group_weight_overrides 的 market_cap 字段仅支持 circ_mv 或 total_mv")
            overrides[factor_name] = {
                "group_weight_mode": mode,
                "group_weight_field": field or "circ_mv",
            }
        return overrides

    @staticmethod
    def _parse_factor_trade_filter_overrides(spec):
        overrides = {}
        if not spec:
            return overrides
        valid_modes = {
            "none", "suspend", "up", "down", "up_down",
            "suspend_up", "suspend_down", "suspend_up_down",
        }
        for item in spec.split(","):
            token = item.strip()
            if not token:
                continue
            if "=" not in token:
                raise ValueError(
                    "factor_trade_filter_overrides 格式错误，需形如 cci10=up 或 trix10=suspend_up"
                )
            factor_name, rule = token.split("=", 1)
            factor_name = factor_name.strip()
            rule = rule.strip()
            if not factor_name or not rule:
                raise ValueError(
                    "factor_trade_filter_overrides 格式错误，需形如 cci10=up 或 trix10=suspend_up"
                )
            if rule not in valid_modes:
                raise ValueError(
                    "factor_trade_filter_overrides 仅支持 none|suspend|up|down|up_down|suspend_up|suspend_down|suspend_up_down"
                )
            overrides[factor_name] = rule
        return overrides

    @staticmethod
    def _annualized_excess(group_ret_list, bench_ret_list, annual_factor, method):
        if not group_ret_list or not bench_ret_list:
            return np.nan
        g = np.asarray(group_ret_list, dtype=float)
        b = np.asarray(bench_ret_list, dtype=float)
        if len(g) == 0 or len(b) == 0 or len(g) != len(b):
            return np.nan

        if method == "simple":
            return float(np.mean(g - b) * annual_factor)

        # 平台常见口径：分组与基准分别复利年化，再做年化收益差
        n = len(g)
        g_nav = float(np.prod(1.0 + g))
        b_nav = float(np.prod(1.0 + b))
        if g_nav <= 0 or b_nav <= 0:
            return np.nan
        g_ann = g_nav ** (annual_factor / n) - 1.0
        b_ann = b_nav ** (annual_factor / n) - 1.0
        return float(g_ann - b_ann)

    @staticmethod
    def _build_rebalance_dates(factor_dates, freq):
        if not factor_dates:
            return []
        d = pd.DataFrame({"trade_date": sorted(factor_dates)})
        d["dt"] = pd.to_datetime(d["trade_date"])
        if freq == "D":
            return d["trade_date"].tolist()
        if freq == "W":
            return d.groupby(d["dt"].dt.to_period("W"))["trade_date"].max().tolist()
        if freq == "M":
            return d.groupby(d["dt"].dt.to_period("M"))["trade_date"].max().tolist()
        return d["trade_date"].tolist()

    def _load_factor_values(self, eval_start, eval_end, factor_version=None):
        sql = """
            SELECT trade_date, ts_code, factor_name, factor_value, factor_version
            FROM factor_values
            WHERE trade_date >= ? AND trade_date <= ?
        """
        params = [eval_start, eval_end]
        if factor_version:
            sql += " AND factor_version = ?"
            params.append(factor_version)
        df = pd.read_sql_query(sql, self.db.conn, params=params)
        # 去重：同一 (trade_date, ts_code, factor_name) 保留最后一条
        df = df.drop_duplicates(
            subset=["trade_date", "ts_code", "factor_name"], keep="last"
        )
        return df

    def _load_price_table(self, eval_start, eval_end, return_price_mode="raw"):
        """加载价格表，供持有期收益计算使用。"""
        start_date = self._minus_days(eval_start, 30)
        end_date = self._minus_days(eval_end, -30)
        if return_price_mode == "qfq":
            daily = pd.read_sql_query(
                """
                SELECT d.ts_code, d.trade_date, d.close, a.adj_factor
                FROM daily d
                JOIN adj_factor a
                  ON d.ts_code = a.ts_code
                 AND d.trade_date = a.trade_date
                WHERE d.trade_date >= ? AND d.trade_date <= ?
                """,
                self.db.conn,
                params=(start_date, end_date),
            )
            if daily.empty:
                return pd.DataFrame(columns=["ts_code", "trade_date", "ret_price"])
            daily = daily.dropna(subset=["close", "adj_factor"]).copy()
            daily["ret_price"] = daily["close"] * daily["adj_factor"]
        else:
            daily = pd.read_sql_query(
                """
                SELECT ts_code, trade_date, close
                FROM daily
                WHERE trade_date >= ? AND trade_date <= ?
                """,
                self.db.conn,
                params=(start_date, end_date),
            )
            if daily.empty:
                return pd.DataFrame(columns=["ts_code", "trade_date", "ret_price"])
            daily["ret_price"] = daily["close"]
        daily = daily.sort_values(["ts_code", "trade_date"])
        return daily[["ts_code", "trade_date", "ret_price"]]

    def _load_stock_returns(self, eval_start, eval_end, return_horizon, return_price_mode="raw"):
        daily = self._load_price_table(eval_start, eval_end, return_price_mode)
        if daily.empty:
            return pd.DataFrame(columns=["trade_date", "ts_code", "fwd_ret"])
        daily["next_ret_price"] = daily.groupby("ts_code")["ret_price"].shift(-return_horizon)
        daily["fwd_ret"] = daily["next_ret_price"] / daily["ret_price"] - 1.0
        return daily[["trade_date", "ts_code", "fwd_ret"]].dropna()

    @staticmethod
    def _build_holding_returns(price_pivot, rebalance_dates, ts_codes):
        """计算持有期收益：从 rebalance_dates[i] 到 rebalance_dates[i+1] 的区间收益。"""
        ret_map = {}
        for i in range(len(rebalance_dates) - 1):
            reb = rebalance_dates[i]
            nxt = rebalance_dates[i + 1]
            if reb not in price_pivot.index or nxt not in price_pivot.index:
                continue
            p0 = price_pivot.loc[reb]
            p1 = price_pivot.loc[nxt]
            fwd = (p1 / p0 - 1.0).dropna()
            fwd = fwd[fwd.index.isin(ts_codes) if ts_codes is not None else fwd.index]
            ret_map[reb] = fwd.reset_index().rename(columns={"index": "ts_code", 0: "fwd_ret"})
        return ret_map

    @staticmethod
    def _build_index_holding_returns(idx_close_map, rebalance_dates):
        """计算指数持有期收益：从 rebalance_dates[i] 到 rebalance_dates[i+1]。"""
        ret_map = {}
        for i in range(len(rebalance_dates) - 1):
            reb = rebalance_dates[i]
            nxt = rebalance_dates[i + 1]
            if reb in idx_close_map and nxt in idx_close_map:
                p0 = idx_close_map[reb]
                p1 = idx_close_map[nxt]
                if p0 > 0:
                    ret_map[reb] = p1 / p0 - 1.0
        return ret_map

    def _load_index_returns(self, index_code, eval_start, eval_end, return_horizon):
        start_date = self._minus_days(eval_start, 30)
        end_date = self._minus_days(eval_end, -30)
        idx = pd.read_sql_query(
            """
            SELECT trade_date, close
            FROM index_daily
            WHERE ts_code = ? AND trade_date >= ? AND trade_date <= ?
            ORDER BY trade_date
            """,
            self.db.conn,
            params=(index_code, start_date, end_date),
        )
        if idx.empty:
            return {}
        idx["next_close"] = idx["close"].shift(-return_horizon)
        idx["fwd_ret"] = idx["next_close"] / idx["close"] - 1.0
        idx = idx.dropna(subset=["fwd_ret"])
        return dict(zip(idx["trade_date"], idx["fwd_ret"]))

    def _load_universe_map(self, rebalance_dates):
        if not rebalance_dates:
            return {}
        min_date = self._minus_days(min(rebalance_dates), 380)
        max_date = max(rebalance_dates)
        uni = pd.read_sql_query(
            """
            SELECT trade_date, ts_code
            FROM universe_hs300
            WHERE trade_date >= ? AND trade_date <= ?
            ORDER BY trade_date
            """,
            self.db.conn,
            params=(min_date, max_date),
        )
        if uni.empty:
            return {}

        grouped = {
            d: set(g["ts_code"].tolist())
            for d, g in uni.groupby("trade_date", sort=True)
        }
        snap_dates = sorted(grouped.keys())

        out = {}
        for d in rebalance_dates:
            idx = bisect_right(snap_dates, d) - 1
            if idx < 0:
                idx = 0  # 向前填充：用最早快照覆盖更早的日期
            out[d] = grouped[snap_dates[idx]]
        return out

    def _load_suspend_map(self, eval_start, eval_end):
        df = pd.read_sql_query(
            """
            SELECT trade_date, ts_code
            FROM suspend_d
            WHERE trade_date >= ? AND trade_date <= ?
            """,
            self.db.conn,
            params=(eval_start, eval_end),
        )
        if df.empty:
            return {}
        return {d: set(g["ts_code"].tolist()) for d, g in df.groupby("trade_date")}

    def _load_limit_up_map(self, eval_start, eval_end):
        df = pd.read_sql_query(
            """
            SELECT a.trade_date, a.ts_code, a.close, b.up_limit
            FROM daily a
            JOIN stk_limit b
              ON a.ts_code = b.ts_code
             AND a.trade_date = b.trade_date
            WHERE a.trade_date >= ? AND a.trade_date <= ?
            """,
            self.db.conn,
            params=(eval_start, eval_end),
        )
        if df.empty:
            return {}
        # 收盘价触及/接近涨停，认为当日不可买
        eps = 1e-4
        df = df[(df["up_limit"].notna()) & (df["close"] >= df["up_limit"] * (1 - eps))]
        if df.empty:
            return {}
        return {d: set(g["ts_code"].tolist()) for d, g in df.groupby("trade_date")}

    def _load_limit_down_map(self, eval_start, eval_end):
        df = pd.read_sql_query(
            """
            SELECT a.trade_date, a.ts_code, a.close, b.down_limit
            FROM daily a
            JOIN stk_limit b
              ON a.ts_code = b.ts_code
             AND a.trade_date = b.trade_date
            WHERE a.trade_date >= ? AND a.trade_date <= ?
            """,
            self.db.conn,
            params=(eval_start, eval_end),
        )
        if df.empty:
            return {}
        # 收盘价触及/接近跌停，认为当日不可卖
        eps = 1e-4
        df = df[(df["down_limit"].notna()) & (df["close"] <= df["down_limit"] * (1 + eps))]
        if df.empty:
            return {}
        return {d: set(g["ts_code"].tolist()) for d, g in df.groupby("trade_date")}

    def _load_industry_map(self):
        df = pd.read_sql_query("SELECT ts_code, industry FROM stock_basic", self.db.conn)
        if df.empty:
            return {}
        df["industry"] = df["industry"].fillna("UNKNOWN").astype(str).str.strip()
        df.loc[df["industry"] == "", "industry"] = "UNKNOWN"
        return dict(zip(df["ts_code"], df["industry"]))

    def _load_log_mv_map(self, eval_start, eval_end):
        df = pd.read_sql_query(
            """
            SELECT trade_date, ts_code, total_mv
            FROM daily_basic
            WHERE trade_date >= ? AND trade_date <= ? AND total_mv IS NOT NULL AND total_mv > 0
            """,
            self.db.conn,
            params=(eval_start, eval_end),
        )
        if df.empty:
            return {}
        df["log_mv"] = np.log(df["total_mv"].astype(float))
        out = {}
        for d, g in df.groupby("trade_date"):
            out[d] = dict(zip(g["ts_code"], g["log_mv"]))
        return out

    def _load_mv_map(self, eval_start, eval_end, mv_field="circ_mv"):
        if mv_field not in ("circ_mv", "total_mv"):
            raise ValueError("group_weight_field 仅支持 circ_mv 或 total_mv")
        df = pd.read_sql_query(
            f"""
            SELECT trade_date, ts_code, {mv_field} AS mv
            FROM daily_basic
            WHERE trade_date >= ? AND trade_date <= ?
              AND {mv_field} IS NOT NULL AND {mv_field} > 0
            """,
            self.db.conn,
            params=(eval_start, eval_end),
        )
        if df.empty:
            return {}
        out = {}
        for d, g in df.groupby("trade_date"):
            out[d] = dict(zip(g["ts_code"], g["mv"].astype(float)))
        return out

    @staticmethod
    def _winsorize_mad(series, n_mad=5.0):
        med = float(series.median())
        mad = float(np.median(np.abs(series - med)))
        if not np.isfinite(mad) or mad <= 0:
            return series
        sigma = 1.4826 * mad
        lo = med - n_mad * sigma
        hi = med + n_mad * sigma
        return series.clip(lower=lo, upper=hi)

    @staticmethod
    def _neutralize_factor(factor_s, log_mv_s, industry_s):
        x_parts = []
        if log_mv_s is not None and log_mv_s.notna().sum() >= 10 and log_mv_s.nunique(dropna=True) > 1:
            x_parts.append(log_mv_s.rename("log_mv"))
        if industry_s is not None and industry_s.notna().sum() >= 10 and industry_s.nunique(dropna=True) > 1:
            dummies = pd.get_dummies(industry_s.fillna("UNKNOWN"), prefix="ind", drop_first=True, dtype=float)
            if not dummies.empty:
                x_parts.append(dummies)

        if not x_parts:
            return factor_s - factor_s.mean()

        X = pd.concat(x_parts, axis=1)
        X.insert(0, "const", 1.0)
        valid = factor_s.notna() & X.notna().all(axis=1)
        if valid.sum() < max(10, X.shape[1] + 2):
            return factor_s - factor_s.mean()

        y = factor_s.loc[valid].astype(float).values
        x = X.loc[valid].astype(float).values
        beta, *_ = np.linalg.lstsq(x, y, rcond=None)
        fitted = x.dot(beta)
        resid = pd.Series(index=factor_s.index, dtype=float)
        resid.loc[valid] = y - fitted
        resid = resid.fillna(factor_s - factor_s.loc[valid].mean())
        return resid

    @staticmethod
    def _zscore(series):
        std = float(series.std(ddof=0))
        if not np.isfinite(std) or std <= 0:
            return series - series.mean()
        return (series - series.mean()) / std

    def _preprocess_factor(self, data, trade_date, mode, industry_map, log_mv_map):
        if mode == "none":
            return data
        out = data.copy()
        fv = out["factor_value"].astype(float)
        fv = self._winsorize_mad(fv, n_mad=5.0)

        if mode == "xuntou":
            mv_day = log_mv_map.get(trade_date, {})
            log_mv = out["ts_code"].map(mv_day)
            industry = out["ts_code"].map(industry_map)
            fv = self._neutralize_factor(fv, log_mv, industry)
            fv = self._zscore(fv)

        out["factor_value"] = fv
        return out

    @staticmethod
    def _calc_turnover(prev_set, curr_set, method="replace_ratio", scale=1.0):
        if prev_set is None or not curr_set:
            return np.nan
        if method == "replace_ratio_half":
            denom = len(curr_set) + len(prev_set)
            if denom <= 0:
                return np.nan
            val = len(curr_set - prev_set) / denom
        else:
            val = len(curr_set - prev_set) / len(curr_set)
        return float(val * scale)

    @staticmethod
    def _group_ret(group_df, trade_date, group_weight_mode="equal", mv_map=None):
        if group_df.empty:
            return np.nan
        if group_weight_mode != "market_cap":
            return float(group_df["fwd_ret"].mean())
        mv_day = (mv_map or {}).get(trade_date, {})
        w = group_df["ts_code"].map(mv_day)
        tmp = group_df.assign(_w=w).dropna(subset=["_w", "fwd_ret"]).copy()
        tmp = tmp[tmp["_w"] > 0]
        if tmp.empty:
            return float(group_df["fwd_ret"].mean())
        ws = float(tmp["_w"].sum())
        if not np.isfinite(ws) or ws <= 0:
            return float(group_df["fwd_ret"].mean())
        return float(np.average(tmp["fwd_ret"].to_numpy(float), weights=tmp["_w"].to_numpy(float)))

    @staticmethod
    def _group_weights(group_df, trade_date, group_weight_mode="equal", mv_map=None):
        if group_df.empty:
            return {}
        if group_weight_mode != "market_cap":
            n = len(group_df)
            if n <= 0:
                return {}
            w = 1.0 / n
            return {ts_code: w for ts_code in group_df["ts_code"].tolist()}
        mv_day = (mv_map or {}).get(trade_date, {})
        tmp = group_df.copy()
        tmp["_w"] = tmp["ts_code"].map(mv_day)
        tmp = tmp.dropna(subset=["_w"])
        tmp = tmp[tmp["_w"] > 0]
        if tmp.empty:
            n = len(group_df)
            if n <= 0:
                return {}
            w = 1.0 / n
            return {ts_code: w for ts_code in group_df["ts_code"].tolist()}
        ws = float(tmp["_w"].sum())
        if not np.isfinite(ws) or ws <= 0:
            n = len(group_df)
            if n <= 0:
                return {}
            w = 1.0 / n
            return {ts_code: w for ts_code in group_df["ts_code"].tolist()}
        tmp["_weight"] = tmp["_w"] / ws
        return dict(zip(tmp["ts_code"], tmp["_weight"]))

    def compute_metrics(
        self,
        eval_start,
        eval_end,
        index_code="399300.SZ",
        factor_version=None,
        rebalance_freq="D",
        group_num=5,
        return_horizon=1,
        ic_method="spearman",
        return_price_mode="raw",
        annualize_method="simple",
        excess_benchmark="index",
        trade_filter_mode="suspend_up",
        factor_preprocess_mode="none",
        turnover_method="replace_ratio",
        turnover_scale=1.0,
        group_weight_mode="equal",
        group_weight_field="circ_mv",
        factor_group_weight_overrides=None,
        factor_trade_filter_overrides=None,
        debug_factor=None,
        debug_output=None,
    ):
        factor_df = self._load_factor_values(eval_start, eval_end, factor_version=factor_version)
        if factor_df.empty:
            raise ValueError("factor_values 在评估区间内为空，请先计算因子。")

        factor_dates = sorted(factor_df["trade_date"].unique().tolist())
        rebalance_dates = self._build_rebalance_dates(factor_dates, rebalance_freq)
        if not rebalance_dates:
            raise ValueError("评估区间没有可用调仓日。")

        # 周频/月频模式：用持有期收益（调仓日到下一个调仓日）
        use_holding_period = rebalance_freq in ("W", "M")

        if use_holding_period:
            price_df = self._load_price_table(eval_start, eval_end, return_price_mode)
            if price_df.empty:
                raise ValueError("daily 数据不足，无法计算持有期收益率。")
            price_pivot = price_df.pivot_table(
                index="trade_date", columns="ts_code", values="ret_price"
            )
            ret_map = self._build_holding_returns(price_pivot, rebalance_dates, None)

            # 指数持有期收益
            idx_ret_map = {}
            if excess_benchmark == "index":
                start_date = self._minus_days(eval_start, 30)
                end_date = self._minus_days(eval_end, -30)
                idx_raw = pd.read_sql_query(
                    """
                    SELECT trade_date, close
                    FROM index_daily
                    WHERE ts_code = ? AND trade_date >= ? AND trade_date <= ?
                    ORDER BY trade_date
                    """,
                    self.db.conn,
                    params=(index_code, start_date, end_date),
                )
                if idx_raw.empty:
                    raise ValueError("index_daily 数据不足，无法计算基准收益。")
                idx_close_map = dict(zip(idx_raw["trade_date"], idx_raw["close"]))
                idx_ret_map = self._build_index_holding_returns(idx_close_map, rebalance_dates)
                if not idx_ret_map:
                    raise ValueError("index_daily 数据不足，无法计算基准持有期收益。")
        else:
            ret_df = self._load_stock_returns(
                eval_start,
                eval_end,
                return_horizon=return_horizon,
                return_price_mode=return_price_mode,
            )
            if ret_df.empty:
                raise ValueError("daily 数据不足，无法计算未来收益率。")
            ret_map = {
                d: g[["ts_code", "fwd_ret"]].copy()
                for d, g in ret_df.groupby("trade_date", sort=False)
            }
            idx_ret_map = {}
            if excess_benchmark == "index":
                idx_ret_map = self._load_index_returns(index_code, eval_start, eval_end, return_horizon=return_horizon)
                if not idx_ret_map:
                    raise ValueError("index_daily 数据不足，无法计算基准收益。")

        universe_map = self._load_universe_map(rebalance_dates)
        if not universe_map:
            raise ValueError("universe_hs300 数据不足，无法构建股票池。")
        suspend_map = self._load_suspend_map(eval_start, eval_end)
        limit_up_map = self._load_limit_up_map(eval_start, eval_end)
        limit_down_map = self._load_limit_down_map(eval_start, eval_end)
        industry_map = {}
        log_mv_map = {}
        factor_weight_overrides = self._parse_factor_group_weight_overrides(
            factor_group_weight_overrides
        )
        factor_trade_filter_mode_overrides = self._parse_factor_trade_filter_overrides(
            factor_trade_filter_overrides
        )
        mv_maps = {}
        if factor_preprocess_mode == "xuntou":
            industry_map = self._load_industry_map()
            log_mv_map = self._load_log_mv_map(eval_start, eval_end)
        mv_fields_needed = set()
        if group_weight_mode == "market_cap":
            mv_fields_needed.add(group_weight_field)
        for override in factor_weight_overrides.values():
            if override["group_weight_mode"] == "market_cap":
                mv_fields_needed.add(override["group_weight_field"])
        for mv_field in sorted(mv_fields_needed):
            mv_maps[mv_field] = self._load_mv_map(eval_start, eval_end, mv_field=mv_field)

        results = []
        factor_names = sorted(factor_df["factor_name"].unique().tolist())
        annual = self._annual_factor(rebalance_freq)
        debug_rows = []

        for factor_name in factor_names:
            sub = factor_df[factor_df["factor_name"] == factor_name][
                ["trade_date", "ts_code", "factor_value"]
            ].copy()
            if sub.empty:
                continue
            factor_weight = factor_weight_overrides.get(factor_name, {})
            factor_group_weight_mode = factor_weight.get("group_weight_mode", group_weight_mode)
            factor_group_weight_field = factor_weight.get("group_weight_field", group_weight_field)
            factor_mv_map = mv_maps.get(factor_group_weight_field, {})
            factor_trade_filter_mode = factor_trade_filter_mode_overrides.get(
                factor_name,
                trade_filter_mode,
            )

            prev_min = None
            prev_max = None
            min_ret_list = []
            max_ret_list = []
            bench_ret_list = []
            min_turnover_list = []
            max_turnover_list = []
            ic_list = []

            for trade_date in rebalance_dates:
                factor_source_date = trade_date
                fac_day = sub[sub["trade_date"] == trade_date][["ts_code", "factor_value"]]
                if fac_day.empty:
                    # 财务因子可能不是每天都有，找最近的可用日期
                    avail = sub[sub["trade_date"] <= trade_date]["trade_date"].unique()
                    if len(avail) == 0:
                        continue
                    closest = max(avail)
                    factor_source_date = closest
                    fac_day = sub[sub["trade_date"] == closest][["ts_code", "factor_value"]]

                if trade_date not in ret_map:
                    continue
                if excess_benchmark == "index" and trade_date not in idx_ret_map:
                    continue

                universe = universe_map.get(trade_date, set())
                if not universe:
                    continue

                raw_data = fac_day[fac_day["ts_code"].isin(universe)].merge(
                    ret_map[trade_date], on="ts_code", how="inner"
                )
                if raw_data.empty:
                    continue

                blocked = set()
                if factor_trade_filter_mode in ("suspend", "suspend_up", "suspend_up_down"):
                    blocked.update(suspend_map.get(trade_date, set()))
                if factor_trade_filter_mode in ("up", "suspend_up", "up_down", "suspend_up_down"):
                    blocked.update(limit_up_map.get(trade_date, set()))
                if factor_trade_filter_mode in ("down", "up_down", "suspend_down", "suspend_up_down"):
                    blocked.update(limit_down_map.get(trade_date, set()))

                raw_data = raw_data.copy()
                if debug_factor == factor_name:
                    raw_data["blocked"] = raw_data["ts_code"].isin(blocked)
                    raw_data["blocked_reason"] = ""
                    if suspend_map.get(trade_date):
                        raw_data.loc[
                            raw_data["ts_code"].isin(suspend_map.get(trade_date, set())),
                            "blocked_reason",
                        ] += "suspend,"
                    if limit_up_map.get(trade_date):
                        raw_data.loc[
                            raw_data["ts_code"].isin(limit_up_map.get(trade_date, set())),
                            "blocked_reason",
                        ] += "limit_up,"
                    if limit_down_map.get(trade_date):
                        raw_data.loc[
                            raw_data["ts_code"].isin(limit_down_map.get(trade_date, set())),
                            "blocked_reason",
                        ] += "limit_down,"
                    raw_data["blocked_reason"] = raw_data["blocked_reason"].str.rstrip(",")

                data = raw_data
                if blocked:
                    data = data[~data["ts_code"].isin(blocked)]
                if len(data) < max(group_num * 2, 20):
                    continue

                data = data.dropna(subset=["factor_value", "fwd_ret"]).copy()
                if len(data) < max(group_num * 2, 20):
                    continue

                data = self._preprocess_factor(
                    data,
                    trade_date=trade_date,
                    mode=factor_preprocess_mode,
                    industry_map=industry_map,
                    log_mv_map=log_mv_map,
                )
                data = data.dropna(subset=["factor_value", "fwd_ret"]).copy()
                if len(data) < max(group_num * 2, 20):
                    continue

                data["rank"] = data["factor_value"].rank(method="first")
                data["group"] = pd.qcut(data["rank"], q=group_num, labels=False) + 1

                min_grp = data[data["group"] == 1]
                max_grp = data[data["group"] == group_num]
                if min_grp.empty or max_grp.empty:
                    continue

                min_weights = self._group_weights(
                    min_grp,
                    trade_date=trade_date,
                    group_weight_mode=factor_group_weight_mode,
                    mv_map=factor_mv_map,
                )
                max_weights = self._group_weights(
                    max_grp,
                    trade_date=trade_date,
                    group_weight_mode=factor_group_weight_mode,
                    mv_map=factor_mv_map,
                )
                min_ret = self._group_ret(
                    min_grp,
                    trade_date=trade_date,
                    group_weight_mode=factor_group_weight_mode,
                    mv_map=factor_mv_map,
                )
                max_ret = self._group_ret(
                    max_grp,
                    trade_date=trade_date,
                    group_weight_mode=factor_group_weight_mode,
                    mv_map=factor_mv_map,
                )
                if pd.isna(min_ret) or pd.isna(max_ret):
                    continue
                if excess_benchmark == "index":
                    bench_ret = float(idx_ret_map[trade_date])
                elif excess_benchmark == "universe_ew":
                    bench_ret = float(raw_data["fwd_ret"].mean())
                else:
                    bench_ret = float(data["fwd_ret"].mean())
                min_ret_list.append(min_ret)
                max_ret_list.append(max_ret)
                bench_ret_list.append(bench_ret)

                if debug_factor == factor_name:
                    debug_day = raw_data[
                        ["ts_code", "factor_value", "fwd_ret", "blocked", "blocked_reason"]
                    ].copy()
                    debug_day = debug_day.rename(columns={"factor_value": "factor_value_raw"})
                    post_cols = data[["ts_code", "factor_value", "rank", "group"]].copy()
                    post_cols = post_cols.rename(columns={"factor_value": "factor_value_post"})
                    debug_day = debug_day.merge(post_cols, on="ts_code", how="left")
                    debug_day["trade_date"] = trade_date
                    debug_day["factor_source_date"] = factor_source_date
                    debug_day["factor_name"] = factor_name
                    debug_day["in_universe"] = True
                    debug_day["in_tradeable"] = ~debug_day["blocked"]
                    debug_day["selected_min"] = debug_day["ts_code"].isin(min_weights)
                    debug_day["selected_max"] = debug_day["ts_code"].isin(max_weights)
                    debug_day["group_weight"] = np.nan
                    if min_weights:
                        debug_day.loc[debug_day["selected_min"], "group_weight"] = debug_day.loc[
                            debug_day["selected_min"], "ts_code"
                        ].map(min_weights)
                    if max_weights:
                        debug_day.loc[debug_day["selected_max"], "group_weight"] = debug_day.loc[
                            debug_day["selected_max"], "ts_code"
                        ].map(max_weights)
                    debug_day["min_group_ret"] = min_ret
                    debug_day["max_group_ret"] = max_ret
                    debug_day["bench_ret"] = bench_ret
                    debug_day["universe_size"] = len(universe)
                    debug_day["raw_size"] = len(raw_data)
                    debug_day["tradeable_size"] = len(data)
                    debug_day["min_group_size"] = len(min_grp)
                    debug_day["max_group_size"] = len(max_grp)
                    debug_rows.append(debug_day)

                curr_min = set(min_grp["ts_code"].tolist())
                curr_max = set(max_grp["ts_code"].tolist())
                if prev_min is not None and curr_min:
                    t_min = self._calc_turnover(
                        prev_min,
                        curr_min,
                        method=turnover_method,
                        scale=turnover_scale,
                    )
                    if pd.notna(t_min):
                        min_turnover_list.append(t_min)
                if prev_max is not None and curr_max:
                    t_max = self._calc_turnover(
                        prev_max,
                        curr_max,
                        method=turnover_method,
                        scale=turnover_scale,
                    )
                    if pd.notna(t_max):
                        max_turnover_list.append(t_max)
                prev_min = curr_min
                prev_max = curr_max

                ic = data["factor_value"].corr(data["fwd_ret"], method=ic_method)
                if pd.notna(ic):
                    ic_list.append(float(ic))

            if not min_ret_list and not max_ret_list and not ic_list:
                continue

            ic_mean = float(np.mean(ic_list)) if ic_list else np.nan
            ic_std = float(np.std(ic_list, ddof=1)) if len(ic_list) >= 2 else np.nan
            ir = ic_mean / ic_std if ic_list and pd.notna(ic_std) and ic_std != 0 else np.nan

            # 累计收益 = 各期 (1+r) 连乘 - 1
            min_cum = float(np.prod(1.0 + np.asarray(min_ret_list)) - 1.0) if min_ret_list else np.nan
            max_cum = float(np.prod(1.0 + np.asarray(max_ret_list)) - 1.0) if max_ret_list else np.nan

            metric_map = {
                "min_q_excess_ann": self._annualized_excess(
                    min_ret_list, bench_ret_list, annual, annualize_method
                ),
                "max_q_excess_ann": self._annualized_excess(
                    max_ret_list, bench_ret_list, annual, annualize_method
                ),
                "min_q_cum_ret": min_cum,
                "max_q_cum_ret": max_cum,
                "min_q_turnover": float(np.mean(min_turnover_list)) if min_turnover_list else np.nan,
                "max_q_turnover": float(np.mean(max_turnover_list)) if max_turnover_list else np.nan,
                "ic_mean": ic_mean,
                "ir": float(ir) if pd.notna(ir) else np.nan,
            }
            results.append((factor_name, metric_map, len(ic_list)))

        if not results:
            raise ValueError("未计算出有效面板指标，请检查因子覆盖率与行情数据完整性。")

        run_id = f"panel_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        params = {
            "index_code": index_code,
            "factor_version": factor_version,
            "rebalance_freq": rebalance_freq,
            "group_num": group_num,
            "return_horizon": return_horizon,
            "ic_method": ic_method,
            "return_price_mode": return_price_mode,
            "annualize_method": annualize_method,
            "excess_benchmark": excess_benchmark,
            "trade_filter_mode": trade_filter_mode,
            "factor_preprocess_mode": factor_preprocess_mode,
            "turnover_method": turnover_method,
            "turnover_scale": turnover_scale,
            "group_weight_mode": group_weight_mode,
            "group_weight_field": group_weight_field,
            "factor_group_weight_overrides": factor_weight_overrides,
        }
        rows = []
        for factor_name, metric_map, ic_obs in results:
            for metric_name, metric_value in metric_map.items():
                rows.append(
                    {
                        "run_id": run_id,
                        "factor_name": factor_name,
                        "metric_name": metric_name,
                        "metric_value": metric_value,
                        "eval_start": eval_start,
                        "eval_end": eval_end,
                        "pool_code": index_code,
                        "rebalance_freq": rebalance_freq,
                        "group_num": group_num,
                        "return_horizon": return_horizon,
                        "ic_method": ic_method,
                        "params_json": json.dumps({**params, "ic_obs": ic_obs}, ensure_ascii=False),
                        "created_at": created_at,
                    }
                )
        out = pd.DataFrame(rows)
        saved = self.db.save_df(out, "panel_metrics")
        print(f"面板指标计算完成: run_id={run_id}, 保存 {saved} 条记录")
        print("指标项: min_q_excess_ann, max_q_excess_ann, min_q_turnover, max_q_turnover, ic_mean, ir")
        if debug_factor:
            if debug_factor not in factor_names:
                raise ValueError(f"debug_factor={debug_factor} 不在评估区间因子列表中。")
            if not debug_output:
                raise ValueError("传入 --debug-factor 时必须同时传入 --debug-output")
            debug_df = pd.concat(debug_rows, ignore_index=True) if debug_rows else pd.DataFrame()
            debug_df.to_csv(debug_output, index=False)
            print(f"调试明细已导出: factor={debug_factor}, rows={len(debug_df)}, output={debug_output}")
        return run_id, out


def prepare_panel_data(token, db_path=DB_PATH, start_date="20230101", request_interval=0.3):
    downloader = DataDownloader(token=token, db_path=db_path, request_interval=request_interval)
    try:
        downloader.download_trade_cal(start_date=start_date)
        downloader.download_hs300_universe(start_date=start_date)
        downloader.download_index_daily(start_date=start_date)
        hs300_codes = downloader.db.get_hs300_stock_codes()
        if hs300_codes:
            downloader.download_daily_by_stock(hs300_codes, start_date=start_date)
            downloader.download_daily_basic_by_stock(hs300_codes, start_date=start_date)
            downloader.download_suspend_d_by_stock(hs300_codes, start_date=start_date)
            downloader.download_stk_limit_by_stock(hs300_codes, start_date=start_date)
        else:
            downloader.download_daily_by_date(start_date=start_date)
            downloader.download_daily_basic_by_date(start_date=start_date)
            downloader.download_suspend_d_by_date(start_date=start_date)
            downloader.download_stk_limit_by_date(start_date=start_date)
    finally:
        downloader.close()


def infer_eval_window(db_path, days=365):
    db = DBManager(db_path)
    try:
        row = db.conn.execute("SELECT MAX(trade_date) FROM factor_values").fetchone()
        if not row or not row[0]:
            raise ValueError("factor_values 为空，请先计算因子。")
        eval_end = row[0]
        eval_start = (datetime.strptime(eval_end, "%Y%m%d") - timedelta(days=days)).strftime("%Y%m%d")
        return eval_start, eval_end
    finally:
        db.close()


def parse_args():
    parser = argparse.ArgumentParser(description="计算因子面板列指标")
    parser.add_argument("--mode", choices=["all", "prepare", "compute"], default="compute")
    parser.add_argument("--token", default=os.getenv("TUSHARE_TOKEN"), help="Tushare Token")
    parser.add_argument("--db-path", default=DB_PATH, help="数据库连接，默认 MySQL")
    parser.add_argument("--start-date", default="20230101", help="prepare模式取数起始日期")
    parser.add_argument("--eval-start", default=None, help="评估起始日 YYYYMMDD，默认=最新因子日往前365天")
    parser.add_argument("--eval-end", default=None, help="评估结束日 YYYYMMDD，默认=最新因子日")
    parser.add_argument("--index-code", default="399300.SZ", help="股票池/基准指数代码，默认沪深300")
    parser.add_argument("--factor-version", default=None, help="指定因子版本，不传则汇总全部版本")
    parser.add_argument("--rebalance-freq", choices=["D", "W", "M"], default="D", help="调仓频率")
    parser.add_argument("--group-num", type=int, default=5, help="分组数量")
    parser.add_argument("--return-horizon", type=int, default=1, help="未来收益期数(交易日)")
    parser.add_argument("--ic-method", choices=["spearman", "pearson"], default="spearman", help="IC计算方法")
    parser.add_argument(
        "--return-price-mode",
        choices=["raw", "qfq"],
        default="raw",
        help="收益率价格口径：raw=原始收盘价，qfq=前复权口径(close*adj_factor)",
    )
    parser.add_argument(
        "--annualize-method",
        choices=["simple", "compound"],
        default="simple",
        help="年化方式：simple=平均收益*年化因子，compound=复利年化后做分组-基准差",
    )
    parser.add_argument(
        "--excess-benchmark",
        choices=["index", "universe_ew", "universe_ew_tradeable"],
        default="index",
        help="超额基准：index=指数，universe_ew=池内等权(过滤前)，universe_ew_tradeable=池内等权(过滤后)",
    )
    parser.add_argument(
        "--trade-filter-mode",
        choices=[
            "none", "suspend", "up", "down", "up_down",
            "suspend_up", "suspend_down", "suspend_up_down",
        ],
        default="suspend_up",
        help="交易过滤：none=不过滤，suspend=仅停牌，suspend_up=停牌+涨停（默认）",
    )
    parser.add_argument(
        "--factor-preprocess-mode",
        choices=["none", "xuntou"],
        default="none",
        help="因子预处理：none=不处理，xuntou=中位数去极值->行业+市值中性化->zscore",
    )
    parser.add_argument(
        "--turnover-method",
        choices=["replace_ratio", "replace_ratio_half"],
        default="replace_ratio",
        help="换手算法：replace_ratio=替换数/持仓数，replace_ratio_half=替换数/(前后持仓数之和)",
    )
    parser.add_argument(
        "--turnover-scale",
        type=float,
        default=1.0,
        help="换手缩放系数（默认1.0）",
    )
    parser.add_argument(
        "--group-weight-mode",
        choices=["equal", "market_cap"],
        default="equal",
        help="分组收益加权方式：equal=组内等权，market_cap=按市值加权",
    )
    parser.add_argument(
        "--group-weight-field",
        choices=["circ_mv", "total_mv"],
        default="circ_mv",
        help="市值加权字段：circ_mv=流通市值，total_mv=总市值",
    )
    parser.add_argument(
        "--factor-group-weight-overrides",
        default=None,
        help="因子级分组加权覆盖，格式如 cci10=equal 或 cci10=market_cap:total_mv，多个用逗号分隔",
    )
    parser.add_argument(
        "--factor-trade-filter-overrides",
        default=None,
        help="因子级交易过滤覆盖，格式如 cci10=up 或 trix10=suspend_up，多个用逗号分隔",
    )
    parser.add_argument("--debug-factor", default=None, help="导出指定因子的逐日分组调试明细")
    parser.add_argument("--debug-output", default=None, help="调试明细 CSV 输出路径")
    parser.add_argument("--request-interval", type=float, default=0.3, help="接口请求间隔（秒）")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.mode in ("all", "prepare"):
        if not args.token:
            raise SystemExit("mode=all/prepare 需要 --token 或环境变量 TUSHARE_TOKEN")
        prepare_panel_data(
            token=args.token,
            db_path=args.db_path,
            start_date=args.start_date,
            request_interval=args.request_interval,
        )

    if args.mode in ("all", "compute"):
        calc = PanelMetricsCalculator(db_path=args.db_path)
        try:
            eval_start = args.eval_start
            eval_end = args.eval_end
            if not eval_start or not eval_end:
                infer_start, infer_end = infer_eval_window(args.db_path, days=365)
                eval_start = eval_start or infer_start
                eval_end = eval_end or infer_end
            calc.compute_metrics(
                eval_start=eval_start,
                eval_end=eval_end,
                index_code=args.index_code,
                factor_version=args.factor_version,
                rebalance_freq=args.rebalance_freq,
                group_num=args.group_num,
                return_horizon=args.return_horizon,
                ic_method=args.ic_method,
                return_price_mode=args.return_price_mode,
                annualize_method=args.annualize_method,
                excess_benchmark=args.excess_benchmark,
                trade_filter_mode=args.trade_filter_mode,
                factor_preprocess_mode=args.factor_preprocess_mode,
                turnover_method=args.turnover_method,
                turnover_scale=args.turnover_scale,
                group_weight_mode=args.group_weight_mode,
                group_weight_field=args.group_weight_field,
                factor_group_weight_overrides=args.factor_group_weight_overrides,
                factor_trade_filter_overrides=args.factor_trade_filter_overrides,
                debug_factor=args.debug_factor,
                debug_output=args.debug_output,
            )
        except ValueError as exc:
            print(str(exc))
        finally:
            calc.close()


if __name__ == "__main__":
    main()
