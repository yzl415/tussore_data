#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出因子结果到 Excel，便于查看与分享。"""

import argparse
import os
from datetime import datetime

import pandas as pd

from db_manager import DB_PATH
from db_runtime import connect_db

FACTOR_CN = {
    "net_asset_growth_rate": "净资产增长率",
    "total_profit_growth_rate": "利润总额增长率",
    "parent_np_growth_rate": "归母净利润增长率",
    "roe_q": "当季净资产收益率ROE",
    "roe_ytd": "当年净资产收益率ROE",
    "roe_q_dt": "扣非当季净资产收益率ROE",
    "financing_cf_growth_rate": "筹资活动现金流净额增长率",
    "bias10": "10日乖离率(BIAS)",
    "trix10": "10日终极指标(TRIX)",
    "cci10": "10日顺势指标(CCI)",
}

METRIC_CN = {
    "min_q_excess_ann": "最小分位数超额年化收益率",
    "max_q_excess_ann": "最大分位数超额年化收益率",
    "min_q_cum_ret": "最小分位数累计收益率",
    "max_q_cum_ret": "最大分位数累计收益率",
    "min_q_turnover": "最小分位数换手率",
    "max_q_turnover": "最大分位数换手率",
    "ic_mean": "IC均值",
    "ir": "IR值",
}

SAMPLE_TYPE_CN = {
    "top": "高值样本",
    "bottom": "低值样本",
}

POOL_CN = {
    "399300.SZ": "沪深300",
    "000300.SH": "沪深300",
    "000905.SH": "中证500",
    "000852.SH": "中证1000",
    "000016.SH": "上证50",
}

PANEL_WINDOWS = {
    "1m": {
        "sheet_name": "panel_1m",
        "eval_days_min": 20,
        "eval_days_max": 45,
        "horizon_candidates": [20, 21, 22],
    },
    "6m": {
        "sheet_name": "panel_6m",
        "eval_days_min": 120,
        "eval_days_max": 240,
        "horizon_candidates": [120, 126, 132],
    },
    "1y": {
        "sheet_name": "panel_1y",
        "eval_days_min": 300,
        "eval_days_max": 420,
        "horizon_candidates": [240, 242, 250, 252, 260],
    },
}

SHEET_TITLES = {
    "factor_wide": "因子宽表数据 - 最新交易日",
    "panel_1m": "因子看板指标数据 - 1个月",
    "panel_6m": "因子看板指标数据 - 6个月",
    "panel_1y": "因子看板指标数据 - 1年",
}

PERCENT_METRIC_KEYS = {
    "min_q_excess_ann",
    "max_q_excess_ann",
    "min_q_cum_ret",
    "max_q_cum_ret",
    "min_q_turnover",
    "max_q_turnover",
}

THREE_DECIMAL_METRIC_KEYS = {"ic_mean", "ir"}


def _metric_key_from_col(col_name):
    if "|" not in col_name:
        return None
    return col_name.rsplit("|", 1)[-1]


def _write_sheet_with_title(writer, df, sheet_name, title):
    # 第一行留给标题，表头从第二行开始
    df.to_excel(writer, sheet_name=sheet_name, index=False, startrow=1)

    ncols = max(1, len(df.columns))
    if writer.engine == "openpyxl":
        from openpyxl.styles import Alignment, Font

        ws = writer.book[sheet_name]
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
        title_cell = ws.cell(row=1, column=1)
        title_cell.value = title
        title_cell.font = Font(bold=True)
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        return

    if writer.engine == "xlsxwriter":
        ws = writer.sheets[sheet_name]
        title_fmt = writer.book.add_format({"bold": True, "align": "center", "valign": "vcenter"})
        ws.merge_range(0, 0, 0, ncols - 1, title, title_fmt)
        return


def _apply_panel_number_format(writer, df, sheet_name):
    if df.empty:
        return

    metric_col_idx = {}
    for i, col in enumerate(df.columns):
        metric_key = _metric_key_from_col(col)
        if metric_key:
            metric_col_idx[i] = metric_key

    if not metric_col_idx:
        return

    if writer.engine == "openpyxl":
        ws = writer.book[sheet_name]
        data_start_row = 3
        data_end_row = data_start_row + len(df) - 1
        for col_idx0, metric_key in metric_col_idx.items():
            excel_col = col_idx0 + 1
            if metric_key in PERCENT_METRIC_KEYS:
                fmt = "0.00%"
            elif metric_key in THREE_DECIMAL_METRIC_KEYS:
                fmt = "0.000"
            else:
                continue
            for row in range(data_start_row, data_end_row + 1):
                ws.cell(row=row, column=excel_col).number_format = fmt
        return

    if writer.engine == "xlsxwriter":
        ws = writer.sheets[sheet_name]
        percent_fmt = writer.book.add_format({"num_format": "0.00%"})
        decimal_fmt = writer.book.add_format({"num_format": "0.000"})
        for col_idx0, metric_key in metric_col_idx.items():
            if metric_key in PERCENT_METRIC_KEYS:
                ws.set_column(col_idx0, col_idx0, None, percent_fmt)
            elif metric_key in THREE_DECIMAL_METRIC_KEYS:
                ws.set_column(col_idx0, col_idx0, None, decimal_fmt)


def _apply_factor_wide_number_format(writer, df, sheet_name):
    if df.empty:
        return

    # factor_wide 中形如 "中文名|factor_name" 的列为因子值列
    factor_col_idx = [i for i, col in enumerate(df.columns) if "|" in str(col)]
    if not factor_col_idx:
        return

    if writer.engine == "openpyxl":
        ws = writer.book[sheet_name]
        data_start_row = 3
        data_end_row = data_start_row + len(df) - 1
        for col_idx0 in factor_col_idx:
            excel_col = col_idx0 + 1
            for row in range(data_start_row, data_end_row + 1):
                ws.cell(row=row, column=excel_col).number_format = "0.00"
        return

    if writer.engine == "xlsxwriter":
        ws = writer.sheets[sheet_name]
        two_decimal_fmt = writer.book.add_format({"num_format": "0.00"})
        for col_idx0 in factor_col_idx:
            ws.set_column(col_idx0, col_idx0, None, two_decimal_fmt)


def get_latest_trade_date(conn):
    row = conn.execute("SELECT MAX(trade_date) FROM factor_values").fetchone()
    return row[0] if row and row[0] else None


def get_latest_factor_version(conn, trade_date):
    row = conn.execute(
        """
        SELECT factor_version
        FROM factor_values
        WHERE trade_date = ?
        GROUP BY factor_version
        ORDER BY MAX(COALESCE(calc_time, '')) DESC, factor_version DESC
        LIMIT 1
        """,
        (trade_date,),
    ).fetchone()
    return row[0] if row and row[0] else None


def load_factor_values(conn, trade_date, factor_version):
    sql = """
        SELECT trade_date, ts_code, factor_name, factor_value, factor_version
        FROM factor_values
        WHERE trade_date = ? AND factor_version = ?
    """
    return pd.read_sql_query(sql, conn, params=(trade_date, factor_version))


def get_latest_panel_run_id(conn):
    row = conn.execute(
        """
        SELECT run_id
        FROM panel_metrics
        GROUP BY run_id
        ORDER BY MAX(COALESCE(created_at, '')) DESC, run_id DESC
        LIMIT 1
        """
    ).fetchone()
    return row[0] if row and row[0] else None


def load_panel_metrics(conn, run_id):
    if not run_id:
        return pd.DataFrame()
    sql = """
        SELECT run_id, factor_name, metric_name, metric_value,
               eval_start, eval_end, pool_code, rebalance_freq,
               group_num, return_horizon, ic_method, params_json, created_at
        FROM panel_metrics
        WHERE run_id = ?
        ORDER BY factor_name, metric_name
    """
    return pd.read_sql_query(sql, conn, params=(run_id,))


def list_panel_runs(conn):
    sql = """
        SELECT run_id,
               MIN(eval_start) AS eval_start,
               MAX(eval_end) AS eval_end,
               MIN(return_horizon) AS return_horizon,
               MAX(COALESCE(created_at, '')) AS created_at
        FROM panel_metrics
        GROUP BY run_id
    """
    runs = pd.read_sql_query(sql, conn)
    if runs.empty:
        return runs
    start_dt = pd.to_datetime(runs["eval_start"], format="%Y%m%d", errors="coerce")
    end_dt = pd.to_datetime(runs["eval_end"], format="%Y%m%d", errors="coerce")
    runs["eval_days"] = (end_dt - start_dt).dt.days + 1
    runs["return_horizon"] = pd.to_numeric(runs["return_horizon"], errors="coerce")
    return runs


def pick_panel_run_for_window(runs_df, cfg):
    if runs_df.empty:
        return None
    by_eval = runs_df[
        (runs_df["eval_days"].notna())
        & (runs_df["eval_days"] >= cfg["eval_days_min"])
        & (runs_df["eval_days"] <= cfg["eval_days_max"])
    ]
    if not by_eval.empty:
        picked = by_eval.sort_values(["created_at", "run_id"], ascending=[False, False]).iloc[0]
        return picked["run_id"]

    by_horizon = runs_df[runs_df["return_horizon"].isin(cfg["horizon_candidates"])]
    if not by_horizon.empty:
        picked = by_horizon.sort_values(["created_at", "run_id"], ascending=[False, False]).iloc[0]
        return picked["run_id"]
    return None


def build_summary(long_df):
    summary = (
        long_df.groupby("factor_name")["factor_value"]
        .agg(
            coverage="count",
            mean="mean",
            std="std",
            min="min",
            p5=lambda s: s.quantile(0.05),
            median="median",
            p95=lambda s: s.quantile(0.95),
            max="max",
        )
        .reset_index()
        .sort_values("coverage", ascending=False)
    )
    return summary


def build_wide(long_df):
    wide_df = long_df.pivot(index="ts_code", columns="factor_name", values="factor_value").reset_index()
    wide_df.columns.name = None
    return wide_df


def build_sample(long_df, sample_size=20):
    rows = []
    for factor_name, sub in long_df.groupby("factor_name"):
        sub = sub.dropna(subset=["factor_value"]).sort_values("factor_value")
        if sub.empty:
            continue

        bottom = sub.head(sample_size).copy()
        bottom["sample_type"] = "bottom"
        top = sub.tail(sample_size).sort_values("factor_value", ascending=False).copy()
        top["sample_type"] = "top"

        rows.extend([bottom, top])

    if not rows:
        return pd.DataFrame(columns=["factor_name", "sample_type", "ts_code", "factor_value"])

    sample_df = pd.concat(rows, ignore_index=True)
    sample_df = sample_df[["factor_name", "sample_type", "ts_code", "factor_value"]]
    return sample_df.sort_values(["factor_name", "sample_type", "factor_value"], ascending=[True, True, True])


def build_meta(trade_date, factor_version, db_path, long_df):
    return pd.DataFrame(
        [
            {"item": "export_time", "value": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
            {"item": "trade_date", "value": trade_date},
            {"item": "factor_version", "value": factor_version},
            {"item": "db_path", "value": os.path.abspath(db_path)},
            {"item": "factor_count", "value": str(long_df["factor_name"].nunique())},
            {"item": "stock_count", "value": str(long_df["ts_code"].nunique())},
            {"item": "row_count", "value": str(len(long_df))},
        ]
    )


def add_factor_cn(df, factor_col="factor_name"):
    out = df.copy()
    out["factor_name_cn"] = out[factor_col].map(FACTOR_CN).fillna("")
    return out


def build_dictionary_sheet():
    factor_dict = pd.DataFrame(
        [{"type": "factor", "key": k, "zh": v} for k, v in sorted(FACTOR_CN.items())]
    )
    metric_dict = pd.DataFrame(
        [{"type": "metric", "key": k, "zh": v} for k, v in sorted(METRIC_CN.items())]
    )
    return pd.concat([factor_dict, metric_dict], ignore_index=True)


def build_panel_summary(panel_long_df):
    if panel_long_df.empty:
        return pd.DataFrame()
    pivot = panel_long_df.pivot(
        index=["pool_code", "factor_name"],
        columns="metric_name",
        values="metric_value",
    ).reset_index()
    pivot.columns.name = None
    pivot = add_factor_cn(pivot, factor_col="factor_name")
    pivot["pool_name_cn"] = pivot["pool_code"].map(POOL_CN).fillna(pivot["pool_code"])
    pivot["row_name"] = pivot["pool_name_cn"] + " | " + pivot["factor_name_cn"]
    ordered = ["row_name", "pool_name_cn", "pool_code", "factor_name_cn", "factor_name"] + [
        m for m in METRIC_CN if m in pivot.columns
    ]
    return pivot[ordered]


def panel_sheet_columns():
    return [
        "pool_name_cn_股票池",
        "factor_name_cn_因子中文名",
        "factor_name_en_因子英文名",
    ] + [f"{v}|{k}" for k, v in METRIC_CN.items()]


def format_panel_summary(panel_summary_df):
    cols = panel_sheet_columns()
    if panel_summary_df.empty:
        return pd.DataFrame(columns=cols)
    out = panel_summary_df.rename(
        columns={
            "pool_name_cn": "pool_name_cn_股票池",
            "factor_name_cn": "factor_name_cn_因子中文名",
            "factor_name": "factor_name_en_因子英文名",
            **{k: f"{v}|{k}" for k, v in METRIC_CN.items()},
        }
    )
    for c in cols:
        if c not in out.columns:
            out[c] = pd.NA
    return out[cols]


def build_stock_factor_board(conn, trade_date, factor_version, panel_long_df, pool_code=None):
    """构造最终看板：股票名称 + 因子 + 6个面板指标。"""
    if panel_long_df.empty:
        return pd.DataFrame()

    if pool_code is None:
        pools = panel_long_df["pool_code"].dropna().unique().tolist()
        pool_code = pools[0] if pools else None
    if not pool_code:
        return pd.DataFrame()

    panel_sub = panel_long_df[panel_long_df["pool_code"] == pool_code][
        ["factor_name", "metric_name", "metric_value"]
    ].copy()
    if panel_sub.empty:
        return pd.DataFrame()

    metric_wide = panel_sub.pivot(index="factor_name", columns="metric_name", values="metric_value").reset_index()
    for m in METRIC_CN:
        if m not in metric_wide.columns:
            metric_wide[m] = pd.NA

    # 固定使用 10 个目标因子，确保每只股票都有 10 行
    factors = pd.DataFrame({"factor_name": list(FACTOR_CN.keys())})
    factors["factor_name_cn"] = factors["factor_name"].map(FACTOR_CN).fillna("")

    # 股票列表优先按股票池快照获取（例如 HS300 取 universe_hs300）
    hs300_codes = {"399300.SZ", "000300.SH"}
    if pool_code in hs300_codes:
        snap_row = conn.execute(
            "SELECT MAX(trade_date) FROM universe_hs300 WHERE trade_date <= ?",
            (trade_date,),
        ).fetchone()
        snap_date = snap_row[0] if snap_row and snap_row[0] else None
        if snap_date:
            stocks = pd.read_sql_query(
                """
                SELECT u.ts_code, COALESCE(s.name, u.ts_code) AS stock_name
                FROM universe_hs300 u
                LEFT JOIN stock_basic s ON u.ts_code = s.ts_code
                WHERE u.trade_date = ?
                ORDER BY u.ts_code
                """,
                conn,
                params=(snap_date,),
            )
        else:
            stocks = pd.DataFrame()
    else:
        stocks = pd.DataFrame()

    # 兜底：若股票池表没有，退化到当日有因子数据的股票集合
    if stocks.empty:
        stocks = pd.read_sql_query(
            """
            SELECT DISTINCT f.ts_code, COALESCE(s.name, f.ts_code) AS stock_name
            FROM factor_values f
            LEFT JOIN stock_basic s ON f.ts_code = s.ts_code
            WHERE f.trade_date = ? AND f.factor_version = ?
            ORDER BY f.ts_code
            """,
            conn,
            params=(trade_date, factor_version),
        )
    if stocks.empty:
        return pd.DataFrame()

    # 加载每只股票的因子值
    fv = pd.read_sql_query(
        """
        SELECT ts_code, factor_name, factor_value
        FROM factor_values
        WHERE trade_date = ? AND factor_version = ?
        """,
        conn,
        params=(trade_date, factor_version),
    )

    stocks["_k"] = 1
    factors["_k"] = 1
    board = stocks.merge(factors, on="_k", how="inner").drop(columns="_k")
    board = board.merge(fv, on=["ts_code", "factor_name"], how="left")
    board = board.merge(metric_wide, on="factor_name", how="left")

    board = board.rename(
        columns={
            "stock_name": "stock_name_股票名称",
            "factor_name_cn": "factor_name_cn_因子中文名",
            "factor_value": "factor_value_因子值",
            "min_q_excess_ann": f"{METRIC_CN['min_q_excess_ann']}|min_q_excess_ann",
            "max_q_excess_ann": f"{METRIC_CN['max_q_excess_ann']}|max_q_excess_ann",
            "min_q_cum_ret": f"{METRIC_CN['min_q_cum_ret']}|min_q_cum_ret",
            "max_q_cum_ret": f"{METRIC_CN['max_q_cum_ret']}|max_q_cum_ret",
            "min_q_turnover": f"{METRIC_CN['min_q_turnover']}|min_q_turnover",
            "max_q_turnover": f"{METRIC_CN['max_q_turnover']}|max_q_turnover",
            "ic_mean": f"{METRIC_CN['ic_mean']}|ic_mean",
            "ir": f"{METRIC_CN['ir']}|ir",
        }
    )

    board = board[
        [
            "stock_name_股票名称",
            "factor_name_cn_因子中文名",
            "factor_value_因子值",
            f"{METRIC_CN['min_q_excess_ann']}|min_q_excess_ann",
            f"{METRIC_CN['max_q_excess_ann']}|max_q_excess_ann",
            f"{METRIC_CN['min_q_cum_ret']}|min_q_cum_ret",
            f"{METRIC_CN['max_q_cum_ret']}|max_q_cum_ret",
            f"{METRIC_CN['min_q_turnover']}|min_q_turnover",
            f"{METRIC_CN['max_q_turnover']}|max_q_turnover",
            f"{METRIC_CN['ic_mean']}|ic_mean",
            f"{METRIC_CN['ir']}|ir",
        ]
    ]
    return board


def export_excel(
    db_path,
    trade_date=None,
    factor_version=None,
    output=None,
    sample_size=20,
    panel_run_id=None,
    board_pool_code=None,
):
    conn = connect_db(db_path)
    try:
        if trade_date is None:
            trade_date = get_latest_trade_date(conn)
        if not trade_date:
            raise ValueError("factor_values 表为空，请先执行因子计算")

        if factor_version is None:
            factor_version = get_latest_factor_version(conn, trade_date)
        if not factor_version:
            raise ValueError(f"trade_date={trade_date} 找不到可用因子版本")

        long_df = load_factor_values(conn, trade_date, factor_version=factor_version)
        if long_df.empty:
            raise ValueError(f"trade_date={trade_date}, factor_version={factor_version} 无因子数据")
        factor_count = long_df["factor_name"].nunique()

        wide_df = build_wide(long_df)

        factor_cols = [c for c in wide_df.columns if c != "ts_code"]
        rename_map = {c: f"{FACTOR_CN.get(c, '')}|{c}" for c in factor_cols}
        wide_df = wide_df.rename(columns=rename_map)
        wide_df = wide_df.rename(columns={"ts_code": "ts_code_股票代码"})

        runs_df = list_panel_runs(conn)
        panel_run_map = {}
        panel_sheet_map = {}
        for key, cfg in PANEL_WINDOWS.items():
            run_id = panel_run_id if (panel_run_id and key == "1y") else pick_panel_run_for_window(runs_df, cfg)
            panel_run_map[key] = run_id
            panel_long_df = load_panel_metrics(conn, run_id)
            panel_sheet_map[cfg["sheet_name"]] = format_panel_summary(build_panel_summary(panel_long_df))

        if not output:
            output = f"factor_report_{trade_date}.xlsx"

        writer = None
        last_err = None
        for engine in ("openpyxl", "xlsxwriter"):
            try:
                writer = pd.ExcelWriter(output, engine=engine)
                break
            except ImportError as exc:
                last_err = exc

        if writer is None:
            raise ValueError(
                "缺少 Excel 依赖，请安装 openpyxl 或 xlsxwriter："
                "./.venv/bin/pip install openpyxl"
            ) from last_err

        with writer:
            _write_sheet_with_title(
                writer,
                wide_df,
                "factor_wide",
                SHEET_TITLES["factor_wide"],
            )
            _apply_factor_wide_number_format(writer, wide_df, "factor_wide")

            for key in ("1m", "6m", "1y"):
                sheet_name = PANEL_WINDOWS[key]["sheet_name"]
                panel_df = panel_sheet_map[sheet_name]
                _write_sheet_with_title(writer, panel_df, sheet_name, SHEET_TITLES[sheet_name])
                _apply_panel_number_format(writer, panel_df, sheet_name)

        panel_run_desc = "; ".join(
            [
                f"{key}:{panel_run_map.get(key) or '无'}"
                for key in ("1m", "6m", "1y")
            ]
        )
        return output, trade_date, factor_version, len(long_df), factor_count, panel_run_desc
    finally:
        conn.close()


def parse_args():
    parser = argparse.ArgumentParser(description="导出因子结果到 Excel")
    parser.add_argument("--db-path", default=DB_PATH, help="数据库连接，默认 MySQL")
    parser.add_argument("--trade-date", default=None, help="导出指定交易日，格式 YYYYMMDD；默认导出最新交易日")
    parser.add_argument("--factor-version", default=None, help="导出指定因子版本，默认自动选择最新版本")
    parser.add_argument("--output", default=None, help="输出 Excel 文件路径")
    parser.add_argument("--sample-size", type=int, default=20, help="每个因子 top/bottom 样例数量")
    parser.add_argument("--panel-run-id", default=None, help="指定面板指标 run_id，默认自动取最新")
    parser.add_argument("--board-pool-code", default=None, help="final_board 指定股票池代码，如 399300.SZ")
    return parser.parse_args()


def main():
    args = parse_args()
    try:
        output, trade_date, factor_version, row_count, factor_count, panel_run_id = export_excel(
            db_path=args.db_path,
            trade_date=args.trade_date,
            factor_version=args.factor_version,
            output=args.output,
            sample_size=args.sample_size,
            panel_run_id=args.panel_run_id,
            board_pool_code=args.board_pool_code,
        )
        print(f"导出完成: {output}")
        print(
            f"交易日: {trade_date}, 版本: {factor_version}, 因子数: {factor_count}, "
            f"因子记录数: {row_count}, 面板run_id: {panel_run_id or '无'}"
        )
    except ValueError as exc:
        print(str(exc))


if __name__ == "__main__":
    main()
