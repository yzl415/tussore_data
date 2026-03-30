#!/usr/bin/env bash
set -euo pipefail

# 一键生成 4-sheet 报告：
# 1) 补齐 HS300 相关底层数据（默认从 2024-01-01）
# 2) 回补历史因子（默认最近 420 天）
# 3) 计算 1m / 6m / 1y 面板指标
# 4) 导出 factor_wide + panel_1m + panel_6m + panel_1y

DB_PATH="tushare_data.db"
PYTHON_BIN="./.venv/bin/python"
TOKEN="${TUSHARE_TOKEN:-}"
PREPARE_START_DATE="20240101"
FACTOR_VERSION="v1"
POOL="hs300"
INDEX_CODE="399300.SZ"
HISTORY_DAYS=420
OUTPUT="factor_report_4sheets.xlsx"
SKIP_PREPARE=0
SKIP_FACTOR_BACKFILL=0
RETURN_PRICE_MODE="qfq"
ANNUALIZE_METHOD="compound"
EXCESS_BENCHMARK="index"
TRADE_FILTER_MODE="suspend_up"
FACTOR_PREPROCESS_MODE="none"
TURNOVER_METHOD="replace_ratio"
TURNOVER_SCALE="1.0"
REBALANCE_FREQ="W"
GROUP_WEIGHT_MODE="equal"
GROUP_WEIGHT_FIELD="circ_mv"
FACTOR_GROUP_WEIGHT_OVERRIDES=""
FACTOR_TRADE_FILTER_OVERRIDES=""

WINDOW_1M_DAYS=31
WINDOW_6M_DAYS=183
WINDOW_1Y_DAYS=366
EVAL_START="20250314"
EVAL_END="20260311"

usage() {
  cat <<'EOF'
Usage:
  bash run_4sheet_report.sh [options]

Options:
  --db-path PATH              SQLite 路径（默认: tushare_data.db）
  --python-bin PATH           Python 路径（默认: ./.venv/bin/python）
  --token TOKEN               Tushare Token（默认读取环境变量 TUSHARE_TOKEN）
  --prepare-start-date DATE   底层数据补齐起始日（默认: 20240101）
  --factor-version VER        因子版本（默认: v1）
  --pool NAME                 因子股票池（默认: hs300）
  --index-code CODE           面板基准/股票池代码（默认: 399300.SZ）
  --history-days N            因子回补自然日窗口（默认: 420）
  --return-price-mode MODE    收益率价格口径 raw|qfq（默认: qfq）
  --annualize-method MODE     年化口径 simple|compound（默认: compound）
  --excess-benchmark MODE     超额基准 index|universe_ew|universe_ew_tradeable（默认: index）
  --trade-filter-mode MODE    过滤模式 none|suspend|up|down|up_down|suspend_up|suspend_down|suspend_up_down（默认: suspend_up）
  --factor-preprocess-mode M  因子预处理 none|xuntou（默认: none）
  --turnover-method MODE      换手算法 replace_ratio|replace_ratio_half（默认: replace_ratio）
  --turnover-scale N          换手缩放系数（默认: 1.0）
  --rebalance-freq FREQ       调仓频率 D|W|M（默认: W）
  --group-weight-mode MODE    分组收益加权 equal|market_cap（默认: equal）
  --group-weight-field FIELD  市值字段 circ_mv|total_mv（默认: circ_mv）
  --factor-group-weight-overrides SPEC
                             因子级分组加权覆盖，如 cci10=equal 或 cci10=market_cap:total_mv
  --factor-trade-filter-overrides SPEC
                             因子级交易过滤覆盖，如 cci10=up 或 trix10=suspend_up
  --eval-start DATE           1y 面板评估起始日 YYYYMMDD（默认: 20250314）
  --eval-end DATE             面板评估结束日 YYYYMMDD（默认: 20260311）
  --jq-align-baseline         一键切到 JQ 对齐基线（D+qfq+compound+index+suspend_up+xuntou+replace_ratio+market_cap(total_mv)）
  --xuntou-like               一键切换到讯投反推口径（qfq+compound+index+suspend_up+xuntou预处理）
  --output FILE               输出 Excel 文件（默认: factor_report_4sheets.xlsx）
  --skip-prepare              跳过底层数据补齐
  --skip-factor-backfill      跳过历史因子回补，只算面板并导出
  -h, --help                  显示帮助

Example:
  bash run_4sheet_report.sh --token <TUSHARE_TOKEN> --output factor_report_20260312.xlsx
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --db-path)
      DB_PATH="${2:-}"; shift 2;;
    --python-bin)
      PYTHON_BIN="${2:-}"; shift 2;;
    --token)
      TOKEN="${2:-}"; shift 2;;
    --prepare-start-date)
      PREPARE_START_DATE="${2:-}"; shift 2;;
    --factor-version)
      FACTOR_VERSION="${2:-}"; shift 2;;
    --pool)
      POOL="${2:-}"; shift 2;;
    --index-code)
      INDEX_CODE="${2:-}"; shift 2;;
    --history-days)
      HISTORY_DAYS="${2:-}"; shift 2;;
    --return-price-mode)
      RETURN_PRICE_MODE="${2:-}"; shift 2;;
    --annualize-method)
      ANNUALIZE_METHOD="${2:-}"; shift 2;;
    --excess-benchmark)
      EXCESS_BENCHMARK="${2:-}"; shift 2;;
    --trade-filter-mode)
      TRADE_FILTER_MODE="${2:-}"; shift 2;;
    --factor-preprocess-mode)
      FACTOR_PREPROCESS_MODE="${2:-}"; shift 2;;
    --turnover-method)
      TURNOVER_METHOD="${2:-}"; shift 2;;
    --turnover-scale)
      TURNOVER_SCALE="${2:-}"; shift 2;;
    --rebalance-freq)
      REBALANCE_FREQ="${2:-}"; shift 2;;
    --group-weight-mode)
      GROUP_WEIGHT_MODE="${2:-}"; shift 2;;
    --group-weight-field)
      GROUP_WEIGHT_FIELD="${2:-}"; shift 2;;
    --factor-group-weight-overrides)
      FACTOR_GROUP_WEIGHT_OVERRIDES="${2:-}"; shift 2;;
    --factor-trade-filter-overrides)
      FACTOR_TRADE_FILTER_OVERRIDES="${2:-}"; shift 2;;
    --eval-start)
      EVAL_START="${2:-}"; shift 2;;
    --eval-end)
      EVAL_END="${2:-}"; shift 2;;
    --jq-align-baseline)
      REBALANCE_FREQ="D"
      RETURN_PRICE_MODE="qfq"
      ANNUALIZE_METHOD="compound"
      EXCESS_BENCHMARK="index"
      TRADE_FILTER_MODE="suspend_up"
      FACTOR_PREPROCESS_MODE="none"
      TURNOVER_METHOD="replace_ratio"
      TURNOVER_SCALE="1.0"
      GROUP_WEIGHT_MODE="market_cap"
      GROUP_WEIGHT_FIELD="total_mv"
      shift;;
    --xuntou-like)
      RETURN_PRICE_MODE="qfq"
      ANNUALIZE_METHOD="compound"
      EXCESS_BENCHMARK="index"
      TRADE_FILTER_MODE="suspend_up"
      FACTOR_PREPROCESS_MODE="xuntou"
      TURNOVER_METHOD="replace_ratio_half"
      TURNOVER_SCALE="1.0"
      shift;;
    --output)
      OUTPUT="${2:-}"; shift 2;;
    --skip-prepare)
      SKIP_PREPARE=1; shift;;
    --skip-factor-backfill)
      SKIP_FACTOR_BACKFILL=1; shift;;
    -h|--help)
      usage; exit 0;;
    *)
      echo "未知参数: $1" >&2
      usage
      exit 1;;
  esac
done

if [[ ! -f "$DB_PATH" ]]; then
  echo "数据库不存在: $DB_PATH" >&2
  exit 1
fi

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Python 不可执行: $PYTHON_BIN" >&2
  exit 1
fi

if ! command -v sqlite3 >/dev/null 2>&1; then
  echo "缺少 sqlite3 命令，请先安装 sqlite3" >&2
  exit 1
fi

sql() {
  sqlite3 "$DB_PATH" "$1"
}

minus_days() {
  local date_str="$1"
  local days="$2"
  "$PYTHON_BIN" - "$date_str" "$days" <<'PY'
from datetime import datetime, timedelta
import sys
d = datetime.strptime(sys.argv[1], "%Y%m%d")
days = int(sys.argv[2])
print((d - timedelta(days=days)).strftime("%Y%m%d"))
PY
}

if [[ "$SKIP_PREPARE" -eq 0 ]]; then
  echo "[1/5] 补齐 HS300 底层数据..."
  if [[ -z "$TOKEN" ]]; then
    echo "未提供 Tushare Token。请使用 --token 或设置环境变量 TUSHARE_TOKEN" >&2
    exit 1
  fi
  "$PYTHON_BIN" factor_pipeline.py \
    --mode prepare \
    --db-path "$DB_PATH" \
    --token "$TOKEN" \
    --start-date "$PREPARE_START_DATE" \
    --prepare-scope hs300_fast
else
  echo "[1/5] 已跳过底层数据补齐"
fi

echo "[2/5] 读取最新交易日..."
END_DATE="$(sql "SELECT MAX(trade_date) FROM daily;")"
if [[ -z "$END_DATE" ]]; then
  echo "daily 表为空，请先下载行情数据" >&2
  exit 1
fi
START_DATE="$(minus_days "$END_DATE" "$HISTORY_DAYS")"
echo "END_DATE=${END_DATE}, START_DATE=${START_DATE}"

if [[ "$SKIP_FACTOR_BACKFILL" -eq 0 ]]; then
  HS300_SNAP_LEQ_START="$(sql "SELECT MAX(trade_date) FROM universe_hs300 WHERE trade_date <= '$START_DATE';")"
  if [[ -z "$HS300_SNAP_LEQ_START" ]]; then
    HS300_MIN_DATE="$(sql "SELECT MIN(trade_date) FROM universe_hs300;")"
    if [[ -z "$HS300_MIN_DATE" ]]; then
      echo "universe_hs300 表为空，请先运行 --mode prepare 下载成分数据" >&2
      exit 1
    fi
    echo "⚠️  HS300 成分快照最早日期为 ${HS300_MIN_DATE}，晚于因子回补起点 ${START_DATE}"
    echo "    将从 ${HS300_MIN_DATE} 开始回补因子（跳过 ${START_DATE} ~ ${HS300_MIN_DATE} 之间的交易日）"
    START_DATE="$HS300_MIN_DATE"
  else
    echo "HS300 快照覆盖检查通过：回补起点可用快照日期=${HS300_SNAP_LEQ_START}"
  fi

  echo "[3/5] 回补历史因子（按交易日）..."
  OPEN_DATES="$(sql "SELECT cal_date FROM trade_cal WHERE is_open=1 AND cal_date BETWEEN '$START_DATE' AND '$END_DATE' ORDER BY cal_date;")"
  if [[ -z "$OPEN_DATES" ]]; then
    echo "trade_cal 在区间内无开市日: $START_DATE ~ $END_DATE" >&2
    exit 1
  fi

  total=0
  computed=0
  skipped=0
  while IFS= read -r d; do
    [[ -z "$d" ]] && continue
    total=$((total + 1))
    exists_cnt="$(sql "SELECT COUNT(1) FROM factor_values WHERE trade_date='$d' AND factor_version='$FACTOR_VERSION';")"
    if [[ "${exists_cnt:-0}" -gt 0 ]]; then
      skipped=$((skipped + 1))
    echo "  - ${d} 已存在 version=${FACTOR_VERSION}，跳过"
      continue
    fi
    computed=$((computed + 1))
    echo "  - 计算因子: ${d}"
    "$PYTHON_BIN" factor_pipeline.py \
      --mode compute \
      --db-path "$DB_PATH" \
      --asof-date "$d" \
      --pool "$POOL" \
      --factor-version "$FACTOR_VERSION"
  done <<< "$OPEN_DATES"
  echo "因子回补完成: total=$total, computed=$computed, skipped=$skipped"
else
  echo "[3/5] 已跳过历史因子回补"
fi

echo "[4/5] 计算面板窗口 (1m/6m/1y)..."
FACTOR_MAX_DATE="$(sql "SELECT MAX(trade_date) FROM factor_values WHERE factor_version='$FACTOR_VERSION';")"
if [[ -z "$FACTOR_MAX_DATE" ]]; then
  echo "factor_values 为空（version=$FACTOR_VERSION），无法计算面板" >&2
  exit 1
fi

PANEL_END_DATE="$FACTOR_MAX_DATE"
if [[ -n "$EVAL_END" ]]; then
  if [[ "$EVAL_END" > "$FACTOR_MAX_DATE" ]]; then
    echo "EVAL_END=${EVAL_END} 晚于可用因子最大日期 ${FACTOR_MAX_DATE}" >&2
    exit 1
  fi
  PANEL_END_DATE="$EVAL_END"
fi
if [[ -n "$EVAL_START" && "$EVAL_START" > "$PANEL_END_DATE" ]]; then
  echo "EVAL_START=${EVAL_START} 晚于 EVAL_END=${PANEL_END_DATE}" >&2
  exit 1
fi

START_1M="$(minus_days "$PANEL_END_DATE" "$WINDOW_1M_DAYS")"
START_6M="$(minus_days "$PANEL_END_DATE" "$WINDOW_6M_DAYS")"
START_1Y="$(minus_days "$PANEL_END_DATE" "$WINDOW_1Y_DAYS")"
if [[ -n "$EVAL_START" ]]; then
  START_1Y="$EVAL_START"
fi

echo "  eval_end: $PANEL_END_DATE (factor_max=$FACTOR_MAX_DATE)"

echo "  1m: $START_1M ~ $PANEL_END_DATE"
"$PYTHON_BIN" factor_panel_metrics.py \
  --mode compute \
  --db-path "$DB_PATH" \
  --eval-start "$START_1M" \
  --eval-end "$PANEL_END_DATE" \
  --index-code "$INDEX_CODE" \
  --factor-version "$FACTOR_VERSION" \
  --rebalance-freq "$REBALANCE_FREQ" \
  --group-num 5 \
  --return-horizon 1 \
  --ic-method spearman \
  --return-price-mode "$RETURN_PRICE_MODE" \
  --annualize-method "$ANNUALIZE_METHOD" \
  --excess-benchmark "$EXCESS_BENCHMARK" \
  --trade-filter-mode "$TRADE_FILTER_MODE" \
  --factor-preprocess-mode "$FACTOR_PREPROCESS_MODE" \
  --turnover-method "$TURNOVER_METHOD" \
  --turnover-scale "$TURNOVER_SCALE" \
  --group-weight-mode "$GROUP_WEIGHT_MODE" \
  --group-weight-field "$GROUP_WEIGHT_FIELD" \
  ${FACTOR_GROUP_WEIGHT_OVERRIDES:+--factor-group-weight-overrides "$FACTOR_GROUP_WEIGHT_OVERRIDES"} \
  ${FACTOR_TRADE_FILTER_OVERRIDES:+--factor-trade-filter-overrides "$FACTOR_TRADE_FILTER_OVERRIDES"}

echo "  6m: $START_6M ~ $PANEL_END_DATE"
"$PYTHON_BIN" factor_panel_metrics.py \
  --mode compute \
  --db-path "$DB_PATH" \
  --eval-start "$START_6M" \
  --eval-end "$PANEL_END_DATE" \
  --index-code "$INDEX_CODE" \
  --factor-version "$FACTOR_VERSION" \
  --rebalance-freq "$REBALANCE_FREQ" \
  --group-num 5 \
  --return-horizon 1 \
  --ic-method spearman \
  --return-price-mode "$RETURN_PRICE_MODE" \
  --annualize-method "$ANNUALIZE_METHOD" \
  --excess-benchmark "$EXCESS_BENCHMARK" \
  --trade-filter-mode "$TRADE_FILTER_MODE" \
  --factor-preprocess-mode "$FACTOR_PREPROCESS_MODE" \
  --turnover-method "$TURNOVER_METHOD" \
  --turnover-scale "$TURNOVER_SCALE" \
  --group-weight-mode "$GROUP_WEIGHT_MODE" \
  --group-weight-field "$GROUP_WEIGHT_FIELD" \
  ${FACTOR_GROUP_WEIGHT_OVERRIDES:+--factor-group-weight-overrides "$FACTOR_GROUP_WEIGHT_OVERRIDES"} \
  ${FACTOR_TRADE_FILTER_OVERRIDES:+--factor-trade-filter-overrides "$FACTOR_TRADE_FILTER_OVERRIDES"}

echo "  1y: $START_1Y ~ $PANEL_END_DATE"
"$PYTHON_BIN" factor_panel_metrics.py \
  --mode compute \
  --db-path "$DB_PATH" \
  --eval-start "$START_1Y" \
  --eval-end "$PANEL_END_DATE" \
  --index-code "$INDEX_CODE" \
  --factor-version "$FACTOR_VERSION" \
  --rebalance-freq "$REBALANCE_FREQ" \
  --group-num 5 \
  --return-horizon 1 \
  --ic-method spearman \
  --return-price-mode "$RETURN_PRICE_MODE" \
  --annualize-method "$ANNUALIZE_METHOD" \
  --excess-benchmark "$EXCESS_BENCHMARK" \
  --trade-filter-mode "$TRADE_FILTER_MODE" \
  --factor-preprocess-mode "$FACTOR_PREPROCESS_MODE" \
  --turnover-method "$TURNOVER_METHOD" \
  --turnover-scale "$TURNOVER_SCALE" \
  --group-weight-mode "$GROUP_WEIGHT_MODE" \
  --group-weight-field "$GROUP_WEIGHT_FIELD" \
  ${FACTOR_GROUP_WEIGHT_OVERRIDES:+--factor-group-weight-overrides "$FACTOR_GROUP_WEIGHT_OVERRIDES"} \
  ${FACTOR_TRADE_FILTER_OVERRIDES:+--factor-trade-filter-overrides "$FACTOR_TRADE_FILTER_OVERRIDES"}

echo "[5/5] 导出 4-sheet Excel..."
"$PYTHON_BIN" export_factor_excel.py \
  --db-path "$DB_PATH" \
  --trade-date "$PANEL_END_DATE" \
  --factor-version "$FACTOR_VERSION" \
  --output "$OUTPUT"

echo "完成: $OUTPUT"
