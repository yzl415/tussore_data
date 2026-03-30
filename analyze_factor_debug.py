#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Analyze factor debug exports and surface likely optimization points."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def parse_args():
    parser = argparse.ArgumentParser(description="Analyze factor debug CSV exports")
    parser.add_argument("--debug-csv", required=True, help="CSV exported by factor_panel_metrics --debug-output")
    parser.add_argument("--compare-csv", required=True, help="ours-vs-jq compare csv")
    parser.add_argument("--factor-name", required=True, help="Factor name to analyze")
    parser.add_argument("--output-prefix", required=True, help="Output file prefix")
    return parser.parse_args()


def safe_float(series):
    return pd.to_numeric(series, errors="coerce")


def normalize_bool(series):
    if series.dtype == bool:
        return series
    return series.astype(str).str.lower().map({"true": True, "false": False}).fillna(False)


def build_daily_summary(df):
    out = (
        df.groupby("trade_date", as_index=False)
        .agg(
            max_group_ret=("max_group_ret", "first"),
            min_group_ret=("min_group_ret", "first"),
            bench_ret=("bench_ret", "first"),
            universe_size=("universe_size", "first"),
            raw_size=("raw_size", "first"),
            tradeable_size=("tradeable_size", "first"),
            min_group_size=("min_group_size", "first"),
            max_group_size=("max_group_size", "first"),
            blocked_count=("blocked", "sum"),
            selected_max_count=("selected_max", "sum"),
            selected_min_count=("selected_min", "sum"),
        )
    )
    out["max_excess"] = out["max_group_ret"] - out["bench_ret"]
    out["min_excess"] = out["min_group_ret"] - out["bench_ret"]
    return out.sort_values("trade_date").reset_index(drop=True)


def build_selected_contrib(df, side):
    selected_col = f"selected_{side}"
    group_ret_col = f"{side}_group_ret"
    tmp = df[df[selected_col]].copy()
    if tmp.empty:
        return tmp
    tmp["contribution"] = safe_float(tmp["group_weight"]) * safe_float(tmp["fwd_ret"])
    tmp["alpha_contribution"] = safe_float(tmp["group_weight"]) * (
        safe_float(tmp["fwd_ret"]) - safe_float(tmp["bench_ret"])
    )
    tmp["group_ret_gap"] = safe_float(tmp[group_ret_col]) - safe_float(tmp["bench_ret"])
    return tmp


def build_blocked_candidates(df):
    blocked = df[df["blocked"]].copy()
    if blocked.empty:
        return blocked
    raw_rank = df[["trade_date", "ts_code", "factor_value_raw"]].copy()
    raw_rank["raw_rank_desc"] = raw_rank.groupby("trade_date")["factor_value_raw"].rank(
        method="first", ascending=False
    )
    raw_rank["raw_rank_asc"] = raw_rank.groupby("trade_date")["factor_value_raw"].rank(
        method="first", ascending=True
    )
    blocked = blocked.merge(
        raw_rank[["trade_date", "ts_code", "raw_rank_desc", "raw_rank_asc"]],
        on=["trade_date", "ts_code"],
        how="left",
    )
    blocked["would_be_max"] = blocked["raw_rank_desc"] <= blocked["max_group_size"]
    blocked["would_be_min"] = blocked["raw_rank_asc"] <= blocked["min_group_size"]
    blocked["alpha_if_included"] = safe_float(blocked["fwd_ret"]) - safe_float(blocked["bench_ret"])
    return blocked


def summarize_compare(compare_df, factor_name):
    sub = compare_df[compare_df["factor_name"] == factor_name].copy()
    if sub.empty:
        return sub
    return sub.sort_values("abs_diff", ascending=False).reset_index(drop=True)


def build_markdown(
    factor_name,
    compare_sub,
    daily,
    max_contrib,
    min_contrib,
    blocked,
    output_prefix,
):
    lines = []
    lines.append(f"# {factor_name} Debug Analysis")
    lines.append("")
    if compare_sub.empty:
        lines.append("No compare rows found for this factor.")
        return "\n".join(lines) + "\n"

    lines.append("## Compare Summary")
    lines.append("")
    for _, row in compare_sub.iterrows():
        lines.append(
            f"- `{row['metric_name']}`: ours `{row['ours_value']:.6f}`, "
            f"jq `{row['jq_value']:.6f}`, abs diff `{row['abs_diff']:.6f}`"
        )
    lines.append("")

    worst_daily = daily.reindex(
        daily["max_excess"].abs().sort_values(ascending=False).index
    ).head(10)
    lines.append("## Largest Daily Max-Group Alpha Moves")
    lines.append("")
    for _, row in worst_daily.iterrows():
        lines.append(
            f"- `{row['trade_date']}`: max_ret `{row['max_group_ret']:.6f}`, "
            f"bench `{row['bench_ret']:.6f}`, max_excess `{row['max_excess']:.6f}`, "
            f"blocked `{int(row['blocked_count'])}`"
        )
    lines.append("")

    top_max_stock = (
        max_contrib.groupby("ts_code", as_index=False)
        .agg(
            appearances=("trade_date", "count"),
            total_alpha=("alpha_contribution", "sum"),
            mean_weight=("group_weight", "mean"),
            mean_ret=("fwd_ret", "mean"),
        )
        .sort_values("total_alpha", ascending=False)
        .head(10)
    )
    lines.append("## Top Max-Group Contributors")
    lines.append("")
    for _, row in top_max_stock.iterrows():
        lines.append(
            f"- `{row['ts_code']}`: appearances `{int(row['appearances'])}`, "
            f"total_alpha `{row['total_alpha']:.6f}`, mean_weight `{row['mean_weight']:.6f}`, "
            f"mean_ret `{row['mean_ret']:.6f}`"
        )
    lines.append("")

    top_min_stock = (
        min_contrib.groupby("ts_code", as_index=False)
        .agg(
            appearances=("trade_date", "count"),
            total_alpha=("alpha_contribution", "sum"),
            mean_weight=("group_weight", "mean"),
            mean_ret=("fwd_ret", "mean"),
        )
        .sort_values("total_alpha")
        .head(10)
    )
    lines.append("## Top Min-Group Contributors")
    lines.append("")
    for _, row in top_min_stock.iterrows():
        lines.append(
            f"- `{row['ts_code']}`: appearances `{int(row['appearances'])}`, "
            f"total_alpha `{row['total_alpha']:.6f}`, mean_weight `{row['mean_weight']:.6f}`, "
            f"mean_ret `{row['mean_ret']:.6f}`"
        )
    lines.append("")

    blocked_top = (
        blocked[(blocked["would_be_max"]) | (blocked["would_be_min"])]
        .sort_values("alpha_if_included", ascending=False)
        .head(10)
    )
    lines.append("## Blocked Names That Would Have Entered Groups")
    lines.append("")
    if blocked_top.empty:
        lines.append("- None")
    else:
        for _, row in blocked_top.iterrows():
            target = "max" if row["would_be_max"] else "min"
            lines.append(
                f"- `{row['trade_date']}` `{row['ts_code']}` would_be_{target}, "
                f"alpha_if_included `{row['alpha_if_included']:.6f}`, "
                f"reason `{row['blocked_reason']}`"
            )
    lines.append("")

    repeated_blocked = (
        blocked.groupby(["ts_code", "blocked_reason"], as_index=False)
        .agg(
            appearances=("trade_date", "count"),
            mean_alpha=("alpha_if_included", "mean"),
            max_alpha=("alpha_if_included", "max"),
        )
        .sort_values("appearances", ascending=False)
        .head(10)
    )
    lines.append("## Repeated Blocked Names")
    lines.append("")
    if repeated_blocked.empty:
        lines.append("- None")
    else:
        for _, row in repeated_blocked.iterrows():
            lines.append(
                f"- `{row['ts_code']}` reason `{row['blocked_reason']}`: appearances `{int(row['appearances'])}`, "
                f"mean_alpha `{row['mean_alpha']:.6f}`, max_alpha `{row['max_alpha']:.6f}`"
            )
    lines.append("")

    lines.append("## Likely Optimization Targets")
    lines.append("")
    metric_names = compare_sub["metric_name"].tolist()
    if any(m in ("max_q_cum_ret", "max_q_excess_ann") for m in metric_names):
        lines.append(
            "- `max_q` metrics dominate the remaining error, so the next code check should focus on how top-group returns are formed, not on factor formula changes."
        )
    if not blocked_top.empty:
        lines.append(
            "- `suspend_up` filtering is still altering group composition on high-impact dates. The next experiment should compare current `t`-day blocking with an execution-aware replacement rule rather than removing the filter globally."
        )
    extreme_stock = None
    if not top_max_stock.empty:
        extreme_stock = top_max_stock.iloc[0]["ts_code"]
    if extreme_stock:
        lines.append(
            f"- `{extreme_stock}` is a recurring top contributor. Check whether JQ holds the same name on the same dates before changing any global logic."
        )
    lines.append(
        f"- Detailed CSV outputs are under the `{output_prefix}` prefix; use those before touching baseline parameters."
    )
    lines.append("")
    return "\n".join(lines) + "\n"


def main():
    args = parse_args()
    debug_csv = Path(args.debug_csv)
    compare_csv = Path(args.compare_csv)
    output_prefix = Path(args.output_prefix)

    df = pd.read_csv(debug_csv)
    compare_df = pd.read_csv(compare_csv)
    df = df[df["factor_name"] == args.factor_name].copy()
    if df.empty:
        raise SystemExit(f"No rows found for factor={args.factor_name} in {debug_csv}")

    for col in ("blocked", "in_tradeable", "selected_min", "selected_max"):
        df[col] = normalize_bool(df[col])
    for col in (
        "factor_value_raw",
        "factor_value_post",
        "fwd_ret",
        "group_weight",
        "min_group_ret",
        "max_group_ret",
        "bench_ret",
        "universe_size",
        "raw_size",
        "tradeable_size",
        "min_group_size",
        "max_group_size",
    ):
        if col in df.columns:
            df[col] = safe_float(df[col])

    compare_sub = summarize_compare(compare_df, args.factor_name)
    daily = build_daily_summary(df)
    max_contrib = build_selected_contrib(df, "max")
    min_contrib = build_selected_contrib(df, "min")
    blocked = build_blocked_candidates(df)

    daily.to_csv(f"{output_prefix}_daily.csv", index=False)
    max_contrib.sort_values(["trade_date", "alpha_contribution"], ascending=[True, False]).to_csv(
        f"{output_prefix}_max_contrib.csv", index=False
    )
    min_contrib.sort_values(["trade_date", "alpha_contribution"]).to_csv(
        f"{output_prefix}_min_contrib.csv", index=False
    )
    blocked.sort_values(["trade_date", "alpha_if_included"], ascending=[True, False]).to_csv(
        f"{output_prefix}_blocked.csv", index=False
    )

    markdown = build_markdown(
        args.factor_name,
        compare_sub,
        daily,
        max_contrib,
        min_contrib,
        blocked,
        str(output_prefix),
    )
    Path(f"{output_prefix}.md").write_text(markdown, encoding="utf-8")
    print(f"analysis written: {output_prefix}.md")


if __name__ == "__main__":
    main()
