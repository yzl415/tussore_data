#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按行业规则构建 A 股混合股票池，并写入通用股票池表。"""

import argparse
import json
import math
from datetime import datetime, timedelta

import pandas as pd

from db_runtime import DB_PATH, connect_db, write_dataframe

HIGH_RISK_TECH_INDUSTRIES = [
    "半导体",
    "软件服务",
    "互联网",
    "通信设备",
    "IT设备",
    "元器件",
]

DEFENSIVE_ENERGY_INDUSTRIES = [
    "石油开采",
    "石油加工",
    "石油贸易",
    "供气供热",
    "煤炭开采",
]


def _safe_float(value, default=0.0):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


class AShareUniverseSelector:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self.conn = connect_db(db_path)
        self._create_tables()

    def close(self):
        self.conn.close()

    def _create_tables(self):
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS universe_meta (
                universe_name TEXT PRIMARY KEY,
                universe_label TEXT,
                universe_type TEXT,
                benchmark_index_code TEXT,
                stock_count_target INTEGER,
                selected_count INTEGER,
                latest_snapshot_date TEXT,
                selection_rule_json TEXT,
                created_at TEXT,
                updated_at TEXT
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS universe_members (
                universe_name TEXT NOT NULL,
                snapshot_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                selection_bucket TEXT,
                industry TEXT,
                score REAL,
                weight REAL,
                rank_in_bucket INTEGER,
                selected_reason TEXT,
                PRIMARY KEY (universe_name, snapshot_date, ts_code)
            )
            """
        )
        self.conn.commit()

    def _resolve_snapshot_date(self, snapshot_date=None):
        if snapshot_date:
            return snapshot_date

        row = self.conn.execute(
            """
            SELECT MAX(trade_date)
            FROM daily_basic
            """
        ).fetchone()
        if row and row[0]:
            return row[0]

        row = self.conn.execute(
            """
            SELECT MAX(cal_date)
            FROM trade_cal
            WHERE is_open = 1
            """
        ).fetchone()
        if row and row[0]:
            return row[0]

        raise ValueError("无法确定 snapshot_date，请先下载 trade_cal 或 daily_basic")

    def _load_candidates(self, snapshot_date, min_list_days):
        stock_basic = pd.read_sql_query(
            """
            SELECT
                ts_code,
                name,
                exchange,
                industry,
                market,
                list_status,
                list_date
            FROM stock_basic
            """,
            self.conn,
        )
        if stock_basic.empty:
            raise ValueError("stock_basic 无数据，请先下载股票基础信息")

        stock_basic["list_status"] = stock_basic["list_status"].fillna("")
        stock_basic = stock_basic[stock_basic["list_status"].isin(["", "L"])].copy()

        latest_basic = pd.read_sql_query(
            """
            WITH latest AS (
                SELECT ts_code, MAX(trade_date) AS trade_date
                FROM daily_basic
                WHERE trade_date <= ?
                GROUP BY ts_code
            )
            SELECT
                d.ts_code,
                d.trade_date,
                d.circ_mv,
                d.total_mv,
                d.turnover_rate,
                d.volume_ratio
            FROM latest l
            JOIN daily_basic d
              ON d.ts_code = l.ts_code AND d.trade_date = l.trade_date
            """,
            self.conn,
            params=(snapshot_date,),
        )

        df = stock_basic.merge(latest_basic, on="ts_code", how="left")
        df["exchange"] = df["exchange"].fillna(df["ts_code"].str.split(".").str[-1])
        df["name"] = df["name"].fillna("")
        df["industry"] = df["industry"].fillna("")
        df["list_date"] = df["list_date"].fillna("")
        df = df[df["ts_code"].str.endswith((".SH", ".SZ"))].copy()
        df = df[~df["name"].str.contains("ST|退", regex=True, na=False)].copy()

        if min_list_days > 0:
            min_list_date = (
                datetime.strptime(snapshot_date, "%Y%m%d") - timedelta(days=min_list_days)
            ).strftime("%Y%m%d")
            df = df[df["list_date"].ne("") & (df["list_date"] <= min_list_date)].copy()

        if df.empty:
            raise ValueError("过滤后没有候选股票，请放宽条件或先补充基础数据")

        list_dt = pd.to_datetime(df["list_date"], format="%Y%m%d", errors="coerce")
        snapshot_dt = datetime.strptime(snapshot_date, "%Y%m%d")
        df["list_age_days"] = (snapshot_dt - list_dt).dt.days.fillna(0).clip(lower=0)
        df["circ_mv"] = df["circ_mv"].map(_safe_float)
        df["total_mv"] = df["total_mv"].map(_safe_float)
        df["turnover_rate"] = df["turnover_rate"].map(_safe_float)
        df["volume_ratio"] = df["volume_ratio"].map(_safe_float)
        df["score"] = (
            df["circ_mv"].clip(lower=0).map(lambda x: math.log1p(x))
            + df["total_mv"].clip(lower=0).map(lambda x: math.log1p(x)) * 0.35
            + df["list_age_days"] / 3650.0
            + df["turnover_rate"].clip(lower=0) * 0.02
            + df["volume_ratio"].clip(lower=0) * 0.01
        )
        return df

    @staticmethod
    def _round_robin_pick(df, target_count):
        if df.empty or target_count <= 0:
            return df.iloc[0:0].copy()

        groups = {}
        for industry, group in df.groupby("industry", sort=True):
            ordered = group.sort_values(
                ["score", "circ_mv", "total_mv", "list_age_days", "ts_code"],
                ascending=[False, False, False, False, True],
            ).reset_index(drop=True)
            groups[industry] = ordered

        picks = []
        round_no = 0
        while len(picks) < target_count:
            made_progress = False
            for industry in sorted(groups.keys()):
                group = groups[industry]
                if round_no < len(group):
                    picks.append(group.iloc[round_no].to_dict())
                    made_progress = True
                    if len(picks) >= target_count:
                        break
            if not made_progress:
                break
            round_no += 1

        return pd.DataFrame(picks)

    def select_universe(
        self,
        universe_name="a_share_mix_500",
        universe_label="A股80科技20防御500",
        snapshot_date=None,
        total_count=500,
        high_risk_ratio=0.8,
        benchmark_index_code="000985.CSI",
        min_list_days=180,
        selection_rule=None,
    ):
        snapshot_date = self._resolve_snapshot_date(snapshot_date)
        selection_rule = selection_rule or {}
        high_risk_target = int(round(total_count * high_risk_ratio))
        defensive_target = max(0, total_count - high_risk_target)

        candidates = self._load_candidates(snapshot_date=snapshot_date, min_list_days=min_list_days)

        high_risk = candidates[candidates["industry"].isin(HIGH_RISK_TECH_INDUSTRIES)].copy()
        defensive = candidates[candidates["industry"].isin(DEFENSIVE_ENERGY_INDUSTRIES)].copy()

        picked_high_risk = self._round_robin_pick(high_risk, high_risk_target)
        picked_defensive = self._round_robin_pick(defensive, defensive_target)

        shortage = total_count - len(picked_high_risk) - len(picked_defensive)
        if shortage > 0:
            taken = set(picked_high_risk.get("ts_code", pd.Series(dtype=str)).tolist())
            taken.update(picked_defensive.get("ts_code", pd.Series(dtype=str)).tolist())
            fallback = candidates[~candidates["ts_code"].isin(taken)].copy()
            fallback = fallback.sort_values(
                ["score", "circ_mv", "total_mv", "list_age_days", "ts_code"],
                ascending=[False, False, False, False, True],
            ).head(shortage)
        else:
            fallback = candidates.iloc[0:0].copy()

        picked_high_risk["selection_bucket"] = "high_risk_tech"
        picked_defensive["selection_bucket"] = "defensive_energy"
        fallback["selection_bucket"] = "fallback"

        selected = pd.concat(
            [picked_high_risk, picked_defensive, fallback],
            ignore_index=True,
        )
        if selected.empty:
            raise ValueError("未选出任何股票，请检查行业映射和过滤条件")

        selected = selected.drop_duplicates(subset=["ts_code"]).copy()
        selected = selected.sort_values(
            ["selection_bucket", "industry", "score", "circ_mv", "ts_code"],
            ascending=[True, True, False, False, True],
        ).reset_index(drop=True)

        selected["snapshot_date"] = snapshot_date
        selected["rank_in_bucket"] = selected.groupby("selection_bucket").cumcount() + 1
        total_selected = len(selected)
        if total_selected == 0:
            raise ValueError("股票池为空")

        target_weights = {
            "high_risk_tech": high_risk_ratio,
            "defensive_energy": max(0.0, 1.0 - high_risk_ratio),
        }
        actual_counts = selected["selection_bucket"].value_counts().to_dict()
        assigned_weight_sum = 0.0
        bucket_total_weights = {}
        for bucket_name, target_weight in target_weights.items():
            if actual_counts.get(bucket_name, 0) > 0:
                bucket_total_weights[bucket_name] = target_weight
                assigned_weight_sum += target_weight
        fallback_count = actual_counts.get("fallback", 0)
        if fallback_count > 0:
            bucket_total_weights["fallback"] = max(0.0, 1.0 - assigned_weight_sum)

        selected["bucket_total_weight"] = selected["selection_bucket"].map(bucket_total_weights).fillna(0.0)
        bucket_counts = selected.groupby("selection_bucket")["ts_code"].transform("count").replace(0, pd.NA)
        selected["weight"] = (selected["bucket_total_weight"] / bucket_counts).fillna(1.0 / total_selected)
        selected["selected_reason"] = selected.apply(
            lambda row: (
                f"industry={row['industry']};"
                f"bucket={row['selection_bucket']};"
                f"score={row['score']:.4f};"
                f"circ_mv={row['circ_mv']:.2f}"
            ),
            axis=1,
        )

        meta = {
            "universe_name": universe_name,
            "universe_label": universe_label,
            "universe_type": "a_share_theme_mix",
            "benchmark_index_code": benchmark_index_code,
            "stock_count_target": int(total_count),
            "selected_count": int(total_selected),
            "latest_snapshot_date": snapshot_date,
            "selection_rule_json": json.dumps(
                {
                    "high_risk_ratio": high_risk_ratio,
                    "defensive_ratio": 1 - high_risk_ratio,
                    "high_risk_industries": HIGH_RISK_TECH_INDUSTRIES,
                    "defensive_industries": DEFENSIVE_ENERGY_INDUSTRIES,
                    "min_list_days": min_list_days,
                    **selection_rule,
                },
                ensure_ascii=False,
            ),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._save_universe(meta, selected)

        industry_summary = (
            selected.groupby(["selection_bucket", "industry"], as_index=False)
            .agg(stock_count=("ts_code", "count"))
            .sort_values(["selection_bucket", "stock_count", "industry"], ascending=[True, False, True])
        )

        return {
            "snapshot_date": snapshot_date,
            "total_count": total_selected,
            "high_risk_count": int((selected["selection_bucket"] == "high_risk_tech").sum()),
            "defensive_count": int((selected["selection_bucket"] == "defensive_energy").sum()),
            "fallback_count": int((selected["selection_bucket"] == "fallback").sum()),
            "industry_summary": industry_summary,
            "members": selected[
                [
                    "ts_code",
                    "name",
                    "industry",
                    "selection_bucket",
                    "score",
                    "weight",
                    "rank_in_bucket",
                    "selected_reason",
                ]
            ].copy(),
        }

    def _save_universe(self, meta, members):
        self.conn.execute("DELETE FROM universe_meta WHERE universe_name = ?", (meta["universe_name"],))
        self.conn.execute(
            """
            INSERT INTO universe_meta (
                universe_name,
                universe_label,
                universe_type,
                benchmark_index_code,
                stock_count_target,
                selected_count,
                latest_snapshot_date,
                selection_rule_json,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                meta["universe_name"],
                meta["universe_label"],
                meta["universe_type"],
                meta["benchmark_index_code"],
                meta["stock_count_target"],
                meta["selected_count"],
                meta["latest_snapshot_date"],
                meta["selection_rule_json"],
                meta["created_at"],
                meta["updated_at"],
            ),
        )
        self.conn.execute(
            "DELETE FROM universe_members WHERE universe_name = ? AND snapshot_date = ?",
            (meta["universe_name"], meta["latest_snapshot_date"]),
        )
        payload = members[
            [
                "snapshot_date",
                "ts_code",
                "selection_bucket",
                "industry",
                "score",
                "weight",
                "rank_in_bucket",
                "selected_reason",
            ]
        ].copy()
        payload.insert(0, "universe_name", meta["universe_name"])
        write_dataframe(self.conn, "universe_members", payload, mode="append")
        self.conn.commit()


def parse_args():
    parser = argparse.ArgumentParser(description="构建 A 股 80/20 主题混合股票池")
    parser.add_argument("--db-path", default=DB_PATH, help="数据库连接，默认 MySQL")
    parser.add_argument("--universe-name", default="a_share_mix_500", help="股票池名称")
    parser.add_argument("--universe-label", default="A股80科技20防御500", help="股票池展示名称")
    parser.add_argument("--snapshot-date", default=None, help="快照日期 YYYYMMDD，默认自动解析")
    parser.add_argument("--total-count", type=int, default=500, help="目标股票数，默认 500")
    parser.add_argument("--high-risk-ratio", type=float, default=0.8, help="高风险科技占比，默认 0.8")
    parser.add_argument("--benchmark-index-code", default="000985.CSI", help="默认市场基准代码")
    parser.add_argument("--min-list-days", type=int, default=180, help="上市至少多少天，默认 180")
    return parser.parse_args()


def main():
    args = parse_args()
    selector = AShareUniverseSelector(db_path=args.db_path)
    try:
        result = selector.select_universe(
            universe_name=args.universe_name,
            universe_label=args.universe_label,
            snapshot_date=args.snapshot_date,
            total_count=args.total_count,
            high_risk_ratio=args.high_risk_ratio,
            benchmark_index_code=args.benchmark_index_code,
            min_list_days=args.min_list_days,
        )
        print(
            json.dumps(
                {
                    "snapshot_date": result["snapshot_date"],
                    "total_count": result["total_count"],
                    "high_risk_count": result["high_risk_count"],
                    "defensive_count": result["defensive_count"],
                    "fallback_count": result["fallback_count"],
                    "industry_summary": result["industry_summary"].to_dict(orient="records"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    finally:
        selector.close()


if __name__ == "__main__":
    main()
