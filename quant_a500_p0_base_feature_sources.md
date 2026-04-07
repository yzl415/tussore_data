# quant_a500_p0_raw.db 基础特征与来源

- Scope DB: `quant_a500_p0_raw.db`
- 说明: 当前工作区未找到 `quant_a500_p0_row.db`，以下基于实际存在的 `quant_a500_p0_raw.db` 和项目代码梳理。
- 口径: 这里的“基础特征”指可以直接从库表读取的原始字段，不包含代码里二次计算后的特征值。

## 1. 需要计算的特征

以下字段属于计算特征，**不属于基础特征**：

### 1.1 个股计算特征

- `net_asset_growth_rate`
- `total_profit_growth_rate`
- `parent_np_growth_rate`
- `roe_q`
- `roe_ytd`
- `roe_q_dt`
- `financing_cf_growth_rate`
- `bias10`
- `trix10`
- `cci10`

### 1.2 市场计算特征

- `market_return_1d`
- `market_return_5d`
- `breadth_indicator`
- `sector_rotation_score`
- `vix_level`

## 2. 基础特征清单

### 2.1 证券主数据

| 特征组 | 基础特征 | 来源数据库 | 来源表 | 来源字段 | 说明 |
|---|---|---|---|---|---|
| 证券主数据 | 证券代码 | `quant_a500_p0_raw.db` | `stock_basic` | `ts_code` | 股票主键 |
| 证券主数据 | 证券名称 | `quant_a500_p0_raw.db` | `stock_basic` | `name` | 展示字段 |
| 证券主数据 | 交易所 | `quant_a500_p0_raw.db` | `stock_basic` | `exchange` | SSE/SZSE/BSE |
| 证券主数据 | 地域 | `quant_a500_p0_raw.db` | `stock_basic` | `area` | 原始主数据 |
| 证券主数据 | 行业 | `quant_a500_p0_raw.db` | `stock_basic` | `industry` | 行业维度，市场特征也会用到 |
| 证券主数据 | 市场板块 | `quant_a500_p0_raw.db` | `stock_basic` | `market` | 主板/创业板等 |
| 证券主数据 | 上市日期 | `quant_a500_p0_raw.db` | `stock_basic` | `list_date` | 过滤上市时长 |
| 证券主数据 | 上市状态 | `quant_a500_p0_raw.db` | `stock_basic` | `list_status` | 过滤在市股票 |

### 2.2 交易日历与股票池

| 特征组 | 基础特征 | 来源数据库 | 来源表 | 来源字段 | 说明 |
|---|---|---|---|---|---|
| 交易日历 | 交易日 | `quant_a500_p0_raw.db` | `trade_cal` | `cal_date` | 时间轴主键 |
| 交易日历 | 是否开市 | `quant_a500_p0_raw.db` | `trade_cal` | `is_open` | 过滤非交易日 |
| 交易日历 | 前一交易日 | `quant_a500_p0_raw.db` | `trade_cal` | `pretrade_date` | 时间对齐 |
| 交易日历 | 交易所 | `quant_a500_p0_raw.db` | `trade_cal` | `exchange` | 日历归属 |
| 股票池 | 股票池名称 | `quant_a500_p0_raw.db` | `universe_members` | `universe_name` | 当前池标识 |
| 股票池 | 快照日期 | `quant_a500_p0_raw.db` | `universe_members` | `snapshot_date` | 选股快照日 |
| 股票池 | 成分股代码 | `quant_a500_p0_raw.db` | `universe_members` | `ts_code` | 股票池成分 |
| 股票池 | 分桶标签 | `quant_a500_p0_raw.db` | `universe_members` | `selection_bucket` | 科技/防御等 |
| 股票池 | 行业标签 | `quant_a500_p0_raw.db` | `universe_members` | `industry` | 选股侧行业 |
| 股票池 | 评分 | `quant_a500_p0_raw.db` | `universe_members` | `score` | 选股评分 |
| 股票池 | 权重 | `quant_a500_p0_raw.db` | `universe_members` | `weight` | 股票池权重 |
| 股票池 | 桶内排序 | `quant_a500_p0_raw.db` | `universe_members` | `rank_in_bucket` | 选股排序 |
| 股票池 | 入选原因 | `quant_a500_p0_raw.db` | `universe_members` | `selected_reason` | 文本说明 |
| 股票池元信息 | 基准指数代码 | `quant_a500_p0_raw.db` | `universe_meta` | `benchmark_index_code` | 市场特征基准 |
| 股票池元信息 | 最新快照日 | `quant_a500_p0_raw.db` | `universe_meta` | `latest_snapshot_date` | 当前池版本 |

### 2.3 行情与估值类原始特征

| 特征组 | 基础特征 | 来源数据库 | 来源表 | 来源字段 | 说明 |
|---|---|---|---|---|---|
| 日行情 | 开盘价 | `quant_a500_p0_raw.db` | `daily` | `open` | 日频原始行情 |
| 日行情 | 最高价 | `quant_a500_p0_raw.db` | `daily` | `high` | 技术指标原料 |
| 日行情 | 最低价 | `quant_a500_p0_raw.db` | `daily` | `low` | 技术指标原料 |
| 日行情 | 收盘价 | `quant_a500_p0_raw.db` | `daily` | `close` | 技术指标原料 |
| 日行情 | 成交量 | `quant_a500_p0_raw.db` | `daily` | `vol` | 流动性原料 |
| 日行情 | 成交额 | `quant_a500_p0_raw.db` | `daily` | `amount` | 资金流比例原料 |
| 日行情 | 涨跌幅 | `quant_a500_p0_raw.db` | `daily` | `pct_chg` | 市场广度和行业轮动原料 |
| 日行情 | 昨收价 | `quant_a500_p0_raw.db` | `daily` | `pre_close` | 原始行情字段 |
| 复权因子 | 复权因子 | `quant_a500_p0_raw.db` | `adj_factor` | `adj_factor` | 前复权价格计算原料 |
| 估值换手 | PE | `quant_a500_p0_raw.db` | `daily_basic` | `pe` | 估值原始字段 |
| 估值换手 | PE_TTM | `quant_a500_p0_raw.db` | `daily_basic` | `pe_ttm` | 估值原始字段 |
| 估值换手 | PB | `quant_a500_p0_raw.db` | `daily_basic` | `pb` | 估值原始字段 |
| 估值换手 | PS | `quant_a500_p0_raw.db` | `daily_basic` | `ps` | 估值原始字段 |
| 估值换手 | PS_TTM | `quant_a500_p0_raw.db` | `daily_basic` | `ps_ttm` | 估值原始字段 |
| 估值换手 | 股息率 | `quant_a500_p0_raw.db` | `daily_basic` | `dv_ratio` | 估值原始字段 |
| 估值换手 | 股息率_TTM | `quant_a500_p0_raw.db` | `daily_basic` | `dv_ttm` | 估值原始字段 |
| 估值换手 | 总股本 | `quant_a500_p0_raw.db` | `daily_basic` | `total_share` | 股本原始字段 |
| 估值换手 | 流通股本 | `quant_a500_p0_raw.db` | `daily_basic` | `float_share` | 股本原始字段 |
| 估值换手 | 总市值 | `quant_a500_p0_raw.db` | `daily_basic` | `total_mv` | 市值原始字段 |
| 估值换手 | 流通市值 | `quant_a500_p0_raw.db` | `daily_basic` | `circ_mv` | 市值原始字段 |
| 估值换手 | 换手率 | `quant_a500_p0_raw.db` | `daily_basic` | `turnover_rate` | 交易活跃度 |
| 估值换手 | 自由流通换手率 | `quant_a500_p0_raw.db` | `daily_basic` | `turnover_rate_f` | 交易活跃度 |
| 估值换手 | 量比 | `quant_a500_p0_raw.db` | `daily_basic` | `volume_ratio` | 原始量比字段 |

### 2.4 财务类原始特征

| 特征组 | 基础特征 | 来源数据库 | 来源表 | 来源字段 | 说明 |
|---|---|---|---|---|---|
| 利润表 | 公告日 | `quant_a500_p0_raw.db` | `income` | `ann_date` | 财报对齐主键 |
| 利润表 | 报告期 | `quant_a500_p0_raw.db` | `income` | `end_date` | 财报对齐主键 |
| 利润表 | 报表类型 | `quant_a500_p0_raw.db` | `income` | `report_type` | 默认使用 `1` |
| 利润表 | 营业收入 | `quant_a500_p0_raw.db` | `income` | `revenue` | 可直接使用或计算同比 |
| 利润表 | 营业成本 | `quant_a500_p0_raw.db` | `income` | `oper_cost` | 毛利率原料 |
| 利润表 | 利润总额 | `quant_a500_p0_raw.db` | `income` | `total_profit` | `total_profit_growth_rate` 原料 |
| 利润表 | 净利润 | `quant_a500_p0_raw.db` | `income` | `n_income` | 净利率原料 |
| 利润表 | 归母净利润 | `quant_a500_p0_raw.db` | `income` | `n_income_attr_p` | `parent_np_growth_rate` 原料 |
| 利润表 | EBIT | `quant_a500_p0_raw.db` | `income` | `ebit` | 原始财务字段 |
| 资产负债表 | 公告日 | `quant_a500_p0_raw.db` | `balancesheet` | `ann_date` | 财报对齐主键 |
| 资产负债表 | 报告期 | `quant_a500_p0_raw.db` | `balancesheet` | `end_date` | 财报对齐主键 |
| 资产负债表 | 报表类型 | `quant_a500_p0_raw.db` | `balancesheet` | `report_type` | 默认使用 `1` |
| 资产负债表 | 总资产 | `quant_a500_p0_raw.db` | `balancesheet` | `total_assets` | 杠杆类原料 |
| 资产负债表 | 总负债 | `quant_a500_p0_raw.db` | `balancesheet` | `total_liab` | 杠杆类原料 |
| 资产负债表 | 股东权益合计(不含少数股东权益) | `quant_a500_p0_raw.db` | `balancesheet` | `total_hldr_eqy_exc_min_int` | `net_asset_growth_rate` 原料 |
| 资产负债表 | 货币资金 | `quant_a500_p0_raw.db` | `balancesheet` | `money_cap` | 原始财务字段 |
| 资产负债表 | 应收账款 | `quant_a500_p0_raw.db` | `balancesheet` | `accounts_receiv` | 原始财务字段 |
| 资产负债表 | 存货 | `quant_a500_p0_raw.db` | `balancesheet` | `inventories` | 原始财务字段 |
| 现金流量表 | 公告日 | `quant_a500_p0_raw.db` | `cashflow` | `ann_date` | 财报对齐主键 |
| 现金流量表 | 报告期 | `quant_a500_p0_raw.db` | `cashflow` | `end_date` | 财报对齐主键 |
| 现金流量表 | 报表类型 | `quant_a500_p0_raw.db` | `cashflow` | `report_type` | 默认使用 `1` |
| 现金流量表 | 经营现金流净额 | `quant_a500_p0_raw.db` | `cashflow` | `n_cashflow_act` | 原始财务字段 |
| 现金流量表 | 投资现金流净额 | `quant_a500_p0_raw.db` | `cashflow` | `n_cashflow_inv_act` | 原始财务字段 |
| 现金流量表 | 筹资现金流净额 | `quant_a500_p0_raw.db` | `cashflow` | `n_cash_flows_fnc_act` | `financing_cf_growth_rate` 原料 |
| 现金流量表 | 自由现金流 | `quant_a500_p0_raw.db` | `cashflow` | `free_cashflow` | 原始财务字段 |
| 财务指标 | ROE | `quant_a500_p0_raw.db` | `fina_indicator` | `roe` | `roe_ytd` 原料 |
| 财务指标 | 年化 ROE | `quant_a500_p0_raw.db` | `fina_indicator` | `roe_yearly` | 原始财务字段 |
| 财务指标 | 单季度 ROE | `quant_a500_p0_raw.db` | `fina_indicator` | `q_roe` | `roe_q` 原料 |
| 财务指标 | 单季度扣非 ROE | `quant_a500_p0_raw.db` | `fina_indicator` | `q_dt_roe` | `roe_q_dt` 原料 |
| 财务指标 | 毛利率 | `quant_a500_p0_raw.db` | `fina_indicator` | `grossprofit_margin` | 原始财务字段 |
| 财务指标 | 净利率 | `quant_a500_p0_raw.db` | `fina_indicator` | `netprofit_margin` | 原始财务字段 |
| 财务指标 | 营收同比 | `quant_a500_p0_raw.db` | `fina_indicator` | `tr_yoy` | 原始财务字段 |
| 财务指标 | 净利润同比 | `quant_a500_p0_raw.db` | `fina_indicator` | `netprofit_yoy` | 原始财务字段 |
| 财务指标 | 资产负债率 | `quant_a500_p0_raw.db` | `fina_indicator` | `debt_to_assets` | 原始财务字段 |

### 2.5 指数与北向原始特征

| 特征组 | 基础特征 | 来源数据库 | 来源表 | 来源字段 | 说明 |
|---|---|---|---|---|---|
| 指数行情 | 基准指数收盘价 | `quant_a500_p0_raw.db` | `index_daily` | `close` | `market_return_5d`/`vix_level` 原料 |
| 指数行情 | 基准指数涨跌幅 | `quant_a500_p0_raw.db` | `index_daily` | `pct_chg` | `market_return_1d` 原料 |
| 指数行情 | 基准指数代码 | `quant_a500_p0_raw.db` | `index_daily` | `ts_code` | 过滤基准指数 |
| 北向资金 | 北向净流入 | `quant_a500_p0_raw.db` | `moneyflow_hsgt` | `north_money` | 市场状态原始字段 |
| 北向资金 | 港股通沪 | `quant_a500_p0_raw.db` | `moneyflow_hsgt` | `ggt_ss` | 原始字段 |
| 北向资金 | 港股通深 | `quant_a500_p0_raw.db` | `moneyflow_hsgt` | `ggt_sz` | 原始字段 |
| 北向资金 | 沪股通 | `quant_a500_p0_raw.db` | `moneyflow_hsgt` | `hgt` | 原始字段 |
| 北向资金 | 深股通 | `quant_a500_p0_raw.db` | `moneyflow_hsgt` | `sgt` | 原始字段 |
| 北向资金 | 南向净流入 | `quant_a500_p0_raw.db` | `moneyflow_hsgt` | `south_money` | 原始字段 |

### 2.6 可选基础数据

以下表不是 15 个计算特征的必需输入，但也是当前 P0 原始库可直接提供的数据源。

| 特征组 | 基础特征 | 来源数据库 | 来源表 | 来源字段 | 说明 |
|---|---|---|---|---|---|
| 概念板块 | 概念板块主数据 | `quant_a500_p0_raw.db` | `concept_board` | `concept_id`, `concept_name`, `source`, `fetched_at` | 需 `--include-concept` |
| 概念板块 | 概念板块成分 | `quant_a500_p0_raw.db` | `concept_member` | `concept_id`, `ts_code`, `snapshot_date`, `source` | 需 `--include-concept` |
| 概念板块 | 概念板块日行情 | `quant_a500_p0_raw.db` | `concept_daily` | 多字段 | 主题强弱分析 |
| 涨停池 | 涨停池原始数据 | `quant_a500_p0_raw.db` | `limit_up_pool` | 多字段 | 需 `--include-limit-pools` |
| 跌停池 | 跌停池原始数据 | `quant_a500_p0_raw.db` | `limit_down_pool` | 多字段 | 需 `--include-limit-pools` |
| 个股新闻 | 新闻原始数据 | `quant_a500_p0_raw.db` | `security_news` | `news_id`, `ts_code`, `title`, `content`, `published_at`, `source`, `url` | 需 `--include-news` |
| 新闻抓取状态 | 抓取状态 | `quant_a500_p0_raw.db` | `security_news_fetch_state` | `ts_code`, `last_fetch_at`, `fetch_status`, `news_count`, `last_error` | 需 `--include-news` |

## 3. 计算特征与基础特征来源映射

### 3.1 个股计算特征

| 计算特征 | 直接依赖的基础字段 | 来源数据库 | 来源表 |
|---|---|---|---|
| `net_asset_growth_rate` | `ts_code`, `ann_date`, `end_date`, `report_type`, `total_hldr_eqy_exc_min_int` | `quant_a500_p0_raw.db` | `balancesheet` |
| `total_profit_growth_rate` | `ts_code`, `ann_date`, `end_date`, `report_type`, `total_profit` | `quant_a500_p0_raw.db` | `income` |
| `parent_np_growth_rate` | `ts_code`, `ann_date`, `end_date`, `report_type`, `n_income_attr_p` | `quant_a500_p0_raw.db` | `income` |
| `roe_q` | `ts_code`, `ann_date`, `end_date`, `q_roe` | `quant_a500_p0_raw.db` | `fina_indicator` |
| `roe_ytd` | `ts_code`, `ann_date`, `end_date`, `roe` | `quant_a500_p0_raw.db` | `fina_indicator` |
| `roe_q_dt` | `ts_code`, `ann_date`, `end_date`, `q_dt_roe` | `quant_a500_p0_raw.db` | `fina_indicator` |
| `financing_cf_growth_rate` | `ts_code`, `ann_date`, `end_date`, `report_type`, `n_cash_flows_fnc_act` | `quant_a500_p0_raw.db` | `cashflow` |
| `bias10` | `ts_code`, `trade_date`, `close`, `adj_factor` | `quant_a500_p0_raw.db` | `daily`, `adj_factor` |
| `trix10` | `ts_code`, `trade_date`, `close`, `adj_factor` | `quant_a500_p0_raw.db` | `daily`, `adj_factor` |
| `cci10` | `ts_code`, `trade_date`, `high`, `low`, `close`, `adj_factor` | `quant_a500_p0_raw.db` | `daily`, `adj_factor` |

### 3.2 市场计算特征

| 计算特征 | 直接依赖的基础字段 | 来源数据库 | 来源表 |
|---|---|---|---|
| `market_return_1d` | `trade_date`, `close`, `pct_chg`, `ts_code=benchmark_index_code` | `quant_a500_p0_raw.db` | `index_daily` |
| `market_return_5d` | `trade_date`, `close`, `ts_code=benchmark_index_code` | `quant_a500_p0_raw.db` | `index_daily` |
| `vix_level` | `trade_date`, `close`, `pct_chg`, `ts_code=benchmark_index_code` | `quant_a500_p0_raw.db` | `index_daily` |
| `breadth_indicator` | `trade_date`, `pct_chg` | `quant_a500_p0_raw.db` | `daily` |
| `sector_rotation_score` | `trade_date`, `pct_chg`, `ts_code`, `industry` | `quant_a500_p0_raw.db` | `daily`, `stock_basic` |

## 4. 取数注意点

- `prepare_a500_p0_base_data.py` 的 P0 下载会拉 `stock_basic`、`trade_cal`、`index_daily`、`daily`、`daily_basic`、`adj_factor`、`moneyflow`、`moneyflow_hsgt`、`income`、`cashflow`、`fina_indicator`，并按参数决定是否拉概念、涨跌停池、新闻。
- 但按当前代码，`download_p0_base_data_for_universe()` **没有默认下载 `balancesheet`**。
- 如果后续确实要计算 `net_asset_growth_rate`，需要确保 `quant_a500_p0_raw.db.balancesheet.total_hldr_eqy_exc_min_int` 已提前补齐。
