#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出本地结果 vs JQ 结果的汇报版 Excel。"""

import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.utils import get_column_letter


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
    "min_q_excess_ann": "最小分位超额年化",
    "max_q_excess_ann": "最大分位超额年化",
    "min_q_cum_ret": "最小分位累计收益",
    "max_q_cum_ret": "最大分位累计收益",
    "min_q_turnover": "最小分位换手率",
    "max_q_turnover": "最大分位换手率",
    "ic_mean": "IC均值",
    "ir": "IR值",
}

METRIC_ORDER = [
    "ic_mean",
    "ir",
    "min_q_cum_ret",
    "max_q_cum_ret",
    "min_q_excess_ann",
    "max_q_excess_ann",
    "min_q_turnover",
    "max_q_turnover",
]

PERCENT_METRICS = {
    "min_q_cum_ret",
    "max_q_cum_ret",
    "min_q_excess_ann",
    "max_q_excess_ann",
    "min_q_turnover",
    "max_q_turnover",
}

DECIMAL_METRICS = {
    "ic_mean",
    "ir",
}

JQ_TO_LOCAL_METRIC_MAP = {
    "ic_mean": "ic_mean",
    "ir": "ir",
    "compound_return_1q": "min_q_cum_ret",
    "compound_return_5q": "max_q_cum_ret",
    "turnover_mean_1q": "min_q_turnover",
    "turnover_mean_5q": "max_q_turnover",
}


def parse_args():
    parser = argparse.ArgumentParser(description="导出本地结果 vs JQ 结果汇报版 Excel")
    parser.add_argument("--compare-csv", default="jq_vs_ours_jq_aligned_1y_compare_latest.csv")
    parser.add_argument("--ours-csv", default="hs300_panel_1y_ours_latest.csv")
    parser.add_argument("--jq-csv", default="hs300_panel_1y_jq_latest.csv")
    parser.add_argument("--unmapped-csv", default="jq_vs_ours_jq_aligned_1y_unmapped_factors_latest.csv")
    parser.add_argument("--output", default="本地_vs_JQ结果对比汇报_latest.xlsx")
    return parser.parse_args()


def _read_csv(path_str):
    path = Path(path_str)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {path}")
    return pd.read_csv(path)


def _safe_cn(mapping, key):
    return mapping.get(key, key)


def build_overview(compare_df, ours_df, jq_df, unmapped_df):
    first = compare_df.iloc[0]
    ours_factors = set(ours_df["factor_name"].dropna().unique().tolist())
    compared_factors = set(compare_df["factor_name"].dropna().unique().tolist())
    jq_factors = set(jq_df["code"].dropna().unique().tolist())

    rows = [
        {"分组": "基础信息", "项目": "生成时间", "值": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
        {"分组": "基础信息", "项目": "run_id", "值": str(first["run_id"])},
        {"分组": "基础信息", "项目": "评估区间开始", "值": str(first["eval_start"])},
        {"分组": "基础信息", "项目": "评估区间结束", "值": str(first["eval_end"])},
        {"分组": "基础信息", "项目": "JQ对照日期", "值": str(first["jq_date"])},
        {"分组": "整体结果", "项目": "对比明细行数", "值": int(len(compare_df))},
        {"分组": "整体结果", "项目": "纳入对比因子数", "值": int(compare_df["factor_name"].nunique())},
        {"分组": "整体结果", "项目": "纳入对比指标数", "值": int(compare_df["metric_name"].nunique())},
        {"分组": "整体结果", "项目": "overall_mean_abs_diff", "值": float(compare_df["abs_diff"].mean())},
        {"分组": "整体结果", "项目": "overall_median_abs_diff", "值": float(compare_df["abs_diff"].median())},
        {"分组": "数据覆盖", "项目": "本地结果因子数", "值": int(len(ours_factors))},
        {"分组": "数据覆盖", "项目": "JQ原始因子数", "值": int(len(jq_factors))},
        {"分组": "数据覆盖", "项目": "JQ未映射因子数", "值": int(len(unmapped_df))},
        {"分组": "数据覆盖", "项目": "本地未纳入对比因子数", "值": int(len(ours_factors - compared_factors))},
    ]
    return pd.DataFrame(rows)


def build_factor_summary(compare_df):
    out = (
        compare_df.groupby("factor_name", as_index=False)
        .agg(
            mean_abs_diff=("abs_diff", "mean"),
            median_abs_diff=("abs_diff", "median"),
            max_abs_diff=("abs_diff", "max"),
            compared_metric_count=("metric_name", "nunique"),
        )
        .sort_values("mean_abs_diff", ascending=True)
        .reset_index(drop=True)
    )
    out.insert(0, "排名", range(1, len(out) + 1))
    out.insert(1, "因子中文名", out["factor_name"].map(lambda x: _safe_cn(FACTOR_CN, x)))
    out = out.rename(columns={"factor_name": "因子英文名"})
    return out


def build_metric_summary(compare_df):
    out = (
        compare_df.groupby("metric_name", as_index=False)
        .agg(
            mean_abs_diff=("abs_diff", "mean"),
            median_abs_diff=("abs_diff", "median"),
            max_abs_diff=("abs_diff", "max"),
            compared_factor_count=("factor_name", "nunique"),
        )
        .sort_values("mean_abs_diff", ascending=True)
        .reset_index(drop=True)
    )
    out.insert(0, "排名", range(1, len(out) + 1))
    out.insert(1, "指标中文名", out["metric_name"].map(lambda x: _safe_cn(METRIC_CN, x)))
    out = out.rename(columns={"metric_name": "指标英文名"})
    return out


def build_top_diff(compare_df, top_n=20):
    out = compare_df.copy()
    out["factor_name_cn"] = out["factor_name"].map(lambda x: _safe_cn(FACTOR_CN, x))
    out["metric_name_cn"] = out["metric_name"].map(lambda x: _safe_cn(METRIC_CN, x))
    out = out.sort_values("abs_diff", ascending=False).head(top_n).reset_index(drop=True)
    out.insert(0, "排名", range(1, len(out) + 1))
    wanted = [
        "排名",
        "factor_name_cn",
        "factor_name",
        "jq_factor",
        "metric_name_cn",
        "metric_name",
        "ours_value",
        "jq_value",
        "diff_ours_minus_jq",
        "abs_diff",
        "note",
    ]
    out = out[wanted].rename(
        columns={
            "factor_name_cn": "因子中文名",
            "factor_name": "因子英文名",
            "jq_factor": "JQ因子名",
            "metric_name_cn": "指标中文名",
            "metric_name": "指标英文名",
            "ours_value": "本地结果",
            "jq_value": "JQ结果",
            "diff_ours_minus_jq": "差值_本地减JQ",
            "abs_diff": "绝对差值",
            "note": "映射说明",
        }
    )
    return out


def build_compare_matrix(compare_df):
    factor_order = list(compare_df.groupby("factor_name")["abs_diff"].mean().sort_values().index)
    metric_order = [m for m in METRIC_ORDER if m in compare_df["metric_name"].unique()]

    base = pd.DataFrame({"factor_name": factor_order})
    base["因子中文名"] = base["factor_name"].map(lambda x: _safe_cn(FACTOR_CN, x))
    base = base.rename(columns={"factor_name": "因子英文名"})

    rows = []
    for factor in factor_order:
        sub = compare_df[compare_df["factor_name"] == factor].set_index("metric_name")
        row = {
            "因子中文名": _safe_cn(FACTOR_CN, factor),
            "因子英文名": factor,
        }
        for metric in metric_order:
            if metric in sub.index:
                row[f"{_safe_cn(METRIC_CN, metric)}|本地"] = sub.at[metric, "ours_value"]
                row[f"{_safe_cn(METRIC_CN, metric)}|JQ"] = sub.at[metric, "jq_value"]
                row[f"{_safe_cn(METRIC_CN, metric)}|差值"] = sub.at[metric, "diff_ours_minus_jq"]
                row[f"{_safe_cn(METRIC_CN, metric)}|绝对差值"] = sub.at[metric, "abs_diff"]
            else:
                row[f"{_safe_cn(METRIC_CN, metric)}|本地"] = pd.NA
                row[f"{_safe_cn(METRIC_CN, metric)}|JQ"] = pd.NA
                row[f"{_safe_cn(METRIC_CN, metric)}|差值"] = pd.NA
                row[f"{_safe_cn(METRIC_CN, metric)}|绝对差值"] = pd.NA
        rows.append(row)
    return pd.DataFrame(rows)


def build_compare_detail(compare_df):
    factor_rank = {
        factor: i
        for i, factor in enumerate(
            compare_df.groupby("factor_name")["abs_diff"].mean().sort_values().index.tolist(), start=1
        )
    }
    metric_rank = {metric: i for i, metric in enumerate(METRIC_ORDER, start=1)}

    out = compare_df.copy()
    out["factor_rank"] = out["factor_name"].map(factor_rank)
    out["metric_rank"] = out["metric_name"].map(lambda x: metric_rank.get(x, 999))
    out["因子中文名"] = out["factor_name"].map(lambda x: _safe_cn(FACTOR_CN, x))
    out["指标中文名"] = out["metric_name"].map(lambda x: _safe_cn(METRIC_CN, x))
    out = out.sort_values(["factor_rank", "metric_rank"]).reset_index(drop=True)
    wanted = [
        "run_id",
        "eval_start",
        "eval_end",
        "jq_date",
        "因子中文名",
        "factor_name",
        "jq_factor",
        "指标中文名",
        "metric_name",
        "ours_value",
        "jq_value",
        "diff_ours_minus_jq",
        "abs_diff",
        "note",
    ]
    out = out[wanted].rename(
        columns={
            "factor_name": "因子英文名",
            "metric_name": "指标英文名",
            "ours_value": "本地结果",
            "jq_value": "JQ结果",
            "diff_ours_minus_jq": "差值_本地减JQ",
            "abs_diff": "绝对差值",
            "jq_factor": "JQ因子名",
            "note": "映射说明",
        }
    )
    return out


def build_ours_sheet(ours_df, compared_factors):
    out = ours_df.copy()
    out["因子中文名"] = out["factor_name"].map(lambda x: _safe_cn(FACTOR_CN, x))
    out["是否纳入本次对比"] = out["factor_name"].isin(compared_factors).map({True: "是", False: "否"})
    cols = [
        "run_id",
        "eval_start",
        "eval_end",
        "created_at",
        "因子中文名",
        "factor_name",
        "是否纳入本次对比",
        "ic_mean",
        "ir",
        "min_q_cum_ret",
        "max_q_cum_ret",
        "min_q_excess_ann",
        "max_q_excess_ann",
        "min_q_turnover",
        "max_q_turnover",
    ]
    existing = [c for c in cols if c in out.columns]
    out = out[existing].rename(columns={"factor_name": "因子英文名"})
    return out


def build_jq_sheet(jq_df, compare_df, ours_df):
    factor_order = ours_df[["factor_name"]].drop_duplicates().rename(columns={"factor_name": "因子英文名"})
    compared_factors = set(compare_df["factor_name"].dropna().unique().tolist())
    factor_order["因子中文名"] = factor_order["因子英文名"].map(lambda x: _safe_cn(FACTOR_CN, x))
    factor_order["是否纳入本次对比"] = factor_order["因子英文名"].isin(compared_factors).map({True: "是", False: "否"})

    factor_map = (
        compare_df[["factor_name", "jq_factor"]]
        .drop_duplicates()
        .rename(columns={"factor_name": "因子英文名", "jq_factor": "JQ因子名"})
    )

    jq_norm = jq_df.copy()
    jq_norm["min_q_excess_ann"] = jq_norm["annual_return_1q"] - jq_norm["annual_return_bm"]
    jq_norm["max_q_excess_ann"] = jq_norm["annual_return_5q"] - jq_norm["annual_return_bm"]
    jq_norm = jq_norm.rename(columns={"date": "jq_date", "code": "JQ因子名"})
    jq_norm = jq_norm.merge(factor_map, on="JQ因子名", how="left")

    keep_cols = [
        "jq_date",
        "category",
        "universe",
        "bt_cycle",
        "skip_paused",
        "commision_slippage",
        "因子英文名",
        "JQ因子名",
        "ic_mean",
        "ir",
        "min_q_cum_ret",
        "max_q_cum_ret",
        "min_q_excess_ann",
        "max_q_excess_ann",
        "min_q_turnover",
        "max_q_turnover",
    ]

    rename_map = {
        "compound_return_1q": "min_q_cum_ret",
        "compound_return_5q": "max_q_cum_ret",
        "turnover_mean_1q": "min_q_turnover",
        "turnover_mean_5q": "max_q_turnover",
    }
    jq_norm = jq_norm.rename(columns=rename_map)
    jq_norm = jq_norm[keep_cols]

    out = factor_order.merge(jq_norm, on="因子英文名", how="left")
    ordered_cols = [
        "jq_date",
        "category",
        "universe",
        "bt_cycle",
        "skip_paused",
        "commision_slippage",
        "因子中文名",
        "因子英文名",
        "JQ因子名",
        "是否纳入本次对比",
        "ic_mean",
        "ir",
        "min_q_cum_ret",
        "max_q_cum_ret",
        "min_q_excess_ann",
        "max_q_excess_ann",
        "min_q_turnover",
        "max_q_turnover",
    ]
    return out[ordered_cols]


def build_factor_mapping_sheet(compare_df, ours_df, unmapped_df):
    mapped = (
        compare_df[["factor_name", "jq_factor"]]
        .drop_duplicates()
        .rename(columns={"factor_name": "本地因子英文名", "jq_factor": "JQ因子名"})
    )
    mapped["本地因子中文名"] = mapped["本地因子英文名"].map(lambda x: _safe_cn(FACTOR_CN, x))
    mapped["映射状态"] = "已纳入对比"

    ours_only = sorted(set(ours_df["factor_name"]) - set(compare_df["factor_name"]))
    ours_only_df = pd.DataFrame(
        {
            "本地因子英文名": ours_only,
            "JQ因子名": "",
            "本地因子中文名": [_safe_cn(FACTOR_CN, x) for x in ours_only],
            "映射状态": "本地有，当前未纳入JQ对比",
        }
    )

    jq_only_df = pd.DataFrame(
        {
            "本地因子英文名": "",
            "JQ因子名": unmapped_df.iloc[:, 0].tolist() if not unmapped_df.empty else [],
            "本地因子中文名": "",
            "映射状态": "JQ有，当前未映射到本地",
        }
    )

    out = pd.concat([mapped, ours_only_df, jq_only_df], ignore_index=True)
    return out[["映射状态", "本地因子中文名", "本地因子英文名", "JQ因子名"]]


def build_metric_mapping_sheet(compare_df):
    out = (
        compare_df[["metric_name", "note"]]
        .drop_duplicates()
        .rename(columns={"metric_name": "本地指标英文名", "note": "映射说明"})
    )
    out["本地指标中文名"] = out["本地指标英文名"].map(lambda x: _safe_cn(METRIC_CN, x))
    out["JQ指标口径"] = out["映射说明"].astype(str).str.replace("vs ", "", regex=False)
    return out[["本地指标中文名", "本地指标英文名", "JQ指标口径", "映射说明"]]


def _apply_basic_style(ws):
    header_fill = PatternFill("solid", fgColor="D9EAF7")
    header_font = Font(bold=True)

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    for col_cells in ws.columns:
        max_len = 0
        col_idx = col_cells[0].column
        for cell in col_cells[:200]:
            value = "" if cell.value is None else str(cell.value)
            max_len = max(max_len, len(value))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 2, 10), 28)


def _metric_type(metric_name):
    if metric_name in PERCENT_METRICS:
        return "percent"
    if metric_name in DECIMAL_METRICS:
        return "decimal"
    return None


def _apply_number_format_by_column(ws, header_keywords, fmt):
    for cell in ws[1]:
        header = str(cell.value or "")
        if any(keyword in header for keyword in header_keywords):
            for row in range(2, ws.max_row + 1):
                ws.cell(row=row, column=cell.column).number_format = fmt


def _apply_number_format_by_metric_rows(ws, metric_col_name, target_col_names):
    header_map = {str(cell.value or ""): cell.column for cell in ws[1]}
    metric_col = header_map.get(metric_col_name)
    if not metric_col:
        return

    target_cols = [header_map[name] for name in target_col_names if name in header_map]
    if not target_cols:
        return

    for row in range(2, ws.max_row + 1):
        metric_name = ws.cell(row=row, column=metric_col).value
        metric_type = _metric_type(metric_name)
        if not metric_type:
            continue
        fmt = "0.00%" if metric_type == "percent" else "0.000"
        for col in target_cols:
            ws.cell(row=row, column=col).number_format = fmt


def _apply_number_formats(ws):
    percent_headers = [
        "min_q_cum_ret",
        "max_q_cum_ret",
        "min_q_excess_ann",
        "max_q_excess_ann",
        "min_q_turnover",
        "max_q_turnover",
        "累计收益|",
        "超额年化|",
        "换手率|",
        "累计收益",
        "超额年化",
        "换手率",
    ]
    decimal_headers = [
        "ic_mean",
        "ir",
        "IC均值|",
        "IR值|",
        "IC均值",
        "IR值",
    ]

    if ws.title in {"06_本地结果", "07_JQ结果", "04_对比矩阵"}:
        _apply_number_format_by_column(ws, percent_headers, "0.00%")
        _apply_number_format_by_column(ws, decimal_headers, "0.000")
        return

    if ws.title == "05_对比明细":
        _apply_number_format_by_metric_rows(
            ws,
            "指标英文名",
            ["本地结果", "JQ结果", "差值_本地减JQ", "绝对差值"],
        )
        return

    if ws.title == "03_Top差异":
        _apply_number_format_by_metric_rows(
            ws,
            "指标英文名",
            ["本地结果", "JQ结果", "差值_本地减JQ", "绝对差值"],
        )
        return

    if ws.title == "02_按指标汇总":
        _apply_number_format_by_metric_rows(
            ws,
            "指标英文名",
            ["mean_abs_diff", "median_abs_diff", "max_abs_diff"],
        )
        return

    if ws.title == "01_按因子汇总":
        _apply_number_format_by_column(ws, ["mean_abs_diff", "median_abs_diff", "max_abs_diff"], "0.000")
        return

    if ws.title == "00_总览":
        _apply_number_format_by_column(ws, ["值"], "0.000")
        return


def _apply_abs_diff_heatmap(ws):
    abs_cols = []
    for cell in ws[1]:
        value = str(cell.value or "")
        if "绝对差值" in value or "abs_diff" in value:
            abs_cols.append(cell.column)

    for col in abs_cols:
        col_letter = get_column_letter(col)
        ref = f"{col_letter}2:{col_letter}{ws.max_row}"
        ws.conditional_formatting.add(
            ref,
            ColorScaleRule(
                start_type="min",
                start_color="EAF4E8",
                mid_type="percentile",
                mid_value=50,
                mid_color="FFF2CC",
                end_type="max",
                end_color="F4CCCC",
            ),
        )


def export_report(compare_csv, ours_csv, jq_csv, unmapped_csv, output):
    compare_df = _read_csv(compare_csv)
    ours_df = _read_csv(ours_csv)
    jq_df = _read_csv(jq_csv)
    unmapped_df = _read_csv(unmapped_csv)

    compared_factors = set(compare_df["factor_name"].dropna().unique().tolist())

    sheets = {
        "00_总览": build_overview(compare_df, ours_df, jq_df, unmapped_df),
        "01_按因子汇总": build_factor_summary(compare_df),
        "02_按指标汇总": build_metric_summary(compare_df),
        "03_Top差异": build_top_diff(compare_df, top_n=20),
        "04_对比矩阵": build_compare_matrix(compare_df),
        "05_对比明细": build_compare_detail(compare_df),
        "06_本地结果": build_ours_sheet(ours_df, compared_factors),
        "07_JQ结果": build_jq_sheet(jq_df, compare_df, ours_df),
        "08_因子映射": build_factor_mapping_sheet(compare_df, ours_df, unmapped_df),
        "09_指标映射": build_metric_mapping_sheet(compare_df),
    }

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for sheet_name, df in sheets.items():
            df.to_excel(writer, sheet_name=sheet_name, index=False)

        for ws in writer.book.worksheets:
            _apply_basic_style(ws)
            _apply_number_formats(ws)
            _apply_abs_diff_heatmap(ws)


def main():
    args = parse_args()
    export_report(
        compare_csv=args.compare_csv,
        ours_csv=args.ours_csv,
        jq_csv=args.jq_csv,
        unmapped_csv=args.unmapped_csv,
        output=args.output,
    )
    print(f"导出完成: {args.output}")


if __name__ == "__main__":
    main()
