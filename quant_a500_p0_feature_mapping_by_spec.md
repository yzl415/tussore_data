# QUANT P0 特征分层清单

- 对应规范: [QUANT实体与特征数据模型-P0特征筛选.md](/Users/zl/code/ssd_demo/docs/QUANT实体与特征数据模型-P0特征筛选.md)
- 当前原始库: `quant_a500_p0_raw.db`
- 文档口径:
  - `基础特征` = 可直接导入的特征 + 所有需计算特征依赖的原子字段
  - `需要计算的特征` = 不能直接导入、需要窗口/聚合/拼接/规则派生的目标特征

## 1. 基础特征

### 1.1 股票维表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `ts_code` | 直接导入 | `stock_basic.ts_code` | 股票维表主键 |
| `name` | 直接导入 | `stock_basic.name` | 股票维表 |
| `exchange` | 直接导入 | `stock_basic.exchange` | 股票维表 |
| `market` | 直接导入 | `stock_basic.market` | 股票维表 |
| `list_status` | 直接导入 | `stock_basic.list_status` | 股票维表 |
| `list_date` | 直接导入 | `stock_basic.list_date` | 股票维表 |
| `primary_industry_code` | 直接导入 | `stock_basic.industry` | 股票维表，行业映射 |

### 1.2 股票事实表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `trade_date` | 计算依赖 | `daily.trade_date` / `daily_basic.trade_date` / `moneyflow.trade_date` | 所有日频窗口计算 |
| `close` | 计算依赖 | `daily.close` | 收益率、均线、波动率、RSI、MACD、突破、近期价格 |
| `high` | 计算依赖 | `daily.high` | 振幅计算 |
| `low` | 计算依赖 | `daily.low` | 振幅计算 |
| `pre_close` | 计算依赖 | `daily.pre_close` | 振幅计算 |
| `vol` | 计算依赖 | `daily.vol` | `volume_ratio_{N}d` |
| `amount` | 计算依赖 | `daily.amount` | `amount_ratio_{N}d`、`main_net_inflow_ratio`、`super_large_order_ratio` |
| `adj_factor` | 计算依赖 | `adj_factor.adj_factor` | 前复权收益、均线、波动率、RSI、MACD、突破、近期价格 |
| `turnover_rate` | 计算依赖 | `daily_basic.turnover_rate` | `turnover_rate_ma_{N}d`、概念/行业换手类特征 |
| `pe_ttm` | 直接导入 | `daily_basic.pe_ttm` | 股票事实直接字段，也可用于行业中位数 |
| `pb` | 直接导入 | `daily_basic.pb` | 股票事实直接字段 |
| `total_mv` | 直接导入 | `daily_basic.total_mv` | 股票事实直接字段，也用于 `ln_total_mv`、`size_bucket` |
| `circ_mv` | 直接导入 | `daily_basic.circ_mv` | 股票事实直接字段 |
| `roe_ttm` | 直接导入 | `fina_indicator.roe` | 股票事实直接字段 |
| `gross_margin_ttm` | 直接导入 | `fina_indicator.grossprofit_margin` | 股票事实直接字段 |
| `net_profit_margin_ttm` | 直接导入 | `fina_indicator.netprofit_margin` | 股票事实直接字段 |
| `revenue_growth_yoy` | 直接导入 | `fina_indicator.tr_yoy` | 股票事实直接字段 |
| `net_profit_growth_yoy` | 直接导入 | `fina_indicator.netprofit_yoy` | 股票事实直接字段 |
| `debt_to_assets` | 直接导入 | `fina_indicator.debt_to_assets` | 股票事实直接字段 |
| `ann_date` | 计算依赖 | `fina_indicator.ann_date` / `cashflow.ann_date` / `income.ann_date` | 财报时点对齐、`report_age_days` |
| `end_date` | 计算依赖 | `fina_indicator.end_date` / `cashflow.end_date` | 财报口径对齐 |
| `n_cashflow_act` | 计算依赖 | `cashflow.n_cashflow_act` | `operating_cashflow_ratio` |
| `n_income` | 计算依赖 | `income.n_income` | `operating_cashflow_ratio` |
| `net_mf_amount` | 直接导入 + 计算依赖 | `moneyflow.net_mf_amount` | `net_mf_amount_1d` 可直接导入，长窗口需滚动求和 |
| `buy_lg_amount` | 计算依赖 | `moneyflow.buy_lg_amount` | 主力净流入计算 |
| `sell_lg_amount` | 计算依赖 | `moneyflow.sell_lg_amount` | 主力净流入计算 |
| `buy_elg_amount` | 计算依赖 | `moneyflow.buy_elg_amount` | 主力净流入、大单占比计算 |
| `sell_elg_amount` | 计算依赖 | `moneyflow.sell_elg_amount` | 主力净流入、大单占比计算 |
| `published_at` | 计算依赖 | `security_news.published_at` | `news_volume_{N}d` |
| `news_ts_code` | 计算依赖 | `security_news.ts_code` | `news_volume_{N}d` |

### 1.3 行业维表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `industry_code` | 直接导入 | `index_classify.index_code` | 行业维表 |
| `industry_name` | 直接导入 | `index_classify.industry_name` | 行业维表 |
| `industry_level` | 直接导入 | `index_classify.level` | 行业维表 |

### 1.4 行业事实表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `trade_date` | 计算依赖 | `daily.trade_date` | 行业日频事实时间键 |
| `security_industry_map` | 计算依赖 | `stock_basic.industry` 或平台桥表 | 行业事实聚合映射，表示某日/快照下行业包含的证券集合 |

### 1.5 概念维表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `concept_id` | 直接导入 | `concept_board.concept_id` | 概念维表 |
| `concept_name` | 直接导入 | `concept_board.concept_name` | 概念维表 |
| `source` | 直接导入 | `concept_board.source` | 概念维表 |

### 1.6 概念事实表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `trade_date` | 计算依赖 | `concept_member.snapshot_date` 或聚合快照日 | 概念日频事实时间键 |
| `security_concept_map` | 计算依赖 | `concept_member.concept_id` + `concept_member.ts_code` + `concept_member.snapshot_date` | 概念事实聚合映射，表示某日/快照下概念包含的证券集合 |

### 1.7 市场维表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `benchmark_code` | 直接导入 | `universe_meta.benchmark_index_code` 或平台配置 | 市场维表 |

### 1.8 市场事实表基础特征

| 基础特征 | 类型 | 来源 | 用途 |
| --- | --- | --- | --- |
| `benchmark_close` | 计算依赖 | `index_daily.close` | 市场收益、市场波动率 |
| `benchmark_pct_chg` | 直接导入 + 计算依赖 | `index_daily.pct_chg` | `market_return_1d` 可直接映射，也可参与波动率计算 |
| `benchmark_trade_date` | 计算依赖 | `index_daily.trade_date` | 市场窗口计算 |
| `northbound_net_inflow` | 直接导入 | `moneyflow_hsgt.north_money` | 市场事实直接字段 |
| `market_amount` | 计算依赖 | `daily.amount` | `market_turnover` |
| `market_pct_chg` | 计算依赖 | `daily.pct_chg` | `breadth_indicator` |
| `limit_up_member` | 计算依赖 | `limit_up_pool.ts_code` + `limit_up_pool.trade_date` | `limit_up_count`、`sentiment_ratio`、概念涨停占比 |
| `limit_down_member` | 计算依赖 | `limit_down_pool.ts_code` + `limit_down_pool.trade_date` | `limit_down_count`、`sentiment_ratio` |

## 2. 需要计算的特征

### 2.1 股票事实表需要计算的特征

| 目标特征 | 依赖基础特征 | 备注 |
| --- | --- | --- |
| `price_return_{N}d` | `close`、`adj_factor`、`trade_date` | `1/5/10/20/60d` |
| `volume_ratio_{N}d` | `vol`、`trade_date` | `5/10/20d` |
| `amount_ratio_{N}d` | `amount`、`trade_date` | `5/20d` |
| `turnover_rate_ma_{N}d` | `turnover_rate`、`trade_date` | `5/10/20d` |
| `amplitude_{N}d` | `high`、`low`、`pre_close`、`trade_date` | `1/5d` |
| `price_ma_ratio_{N}d` | `close`、`adj_factor`、`trade_date` | `5/10/20/60d` |
| `realized_volatility_{N}d` | `close`、`adj_factor`、`trade_date` | `5/20/60d` |
| `rsi_14` | `close`、`adj_factor`、`trade_date` | `14d` |
| `macd` | `close`、`adj_factor`、`trade_date` | `12/26/9` |
| `high_breakout_flag_{N}d` | `close`、`adj_factor`、`trade_date` | `20/60d` |
| `recent_closes` | `close`、`adj_factor`、`trade_date` | `5d` |
| `recent_dates` | `trade_date` | `5d` |
| `ln_total_mv` | `total_mv` | 日频截面 |
| `size_bucket` | `total_mv`、`trade_date` | 日频横截面分桶 |
| `operating_cashflow_ratio` | `n_cashflow_act`、`n_income`、`ann_date`、`end_date` | 财报口径对齐 |
| `report_age_days` | `ann_date`、`trade_date` | 日频特征 |
| `net_mf_amount_{N}d` | `net_mf_amount`、`trade_date` | `1d` 可直接导入，`5d` 需计算 |
| `main_net_inflow_{N}d` | `buy_lg_amount`、`sell_lg_amount`、`buy_elg_amount`、`sell_elg_amount`、`trade_date` | `1/5d` |
| `main_net_inflow_ratio` | `buy_lg_amount`、`sell_lg_amount`、`buy_elg_amount`、`sell_elg_amount`、`amount` | 日频 |
| `super_large_order_ratio` | `buy_elg_amount`、`sell_elg_amount`、`amount` | 日频 |
| `news_volume_{N}d` | `published_at`、`news_ts_code` | `1/3/7d` |

### 2.2 行业事实表需要计算的特征

| 目标特征 | 依赖基础特征 | 备注 |
| --- | --- | --- |
| `industry_return_{N}d` | `security_industry_map`、`close`、`adj_factor`、`trade_date` | `1/5/20d` |
| `industry_volatility_{N}d` | `security_industry_map`、`close`、`adj_factor`、`trade_date` | `20/60d` |
| `industry_turnover_rate_ma_{N}d` | `security_industry_map`、`turnover_rate`、`trade_date` | `5/20d` |
| `industry_momentum_rank` | `industry_return_20d`、`trade_date` | 依赖行业收益结果 |
| `industry_pe_median` | `security_industry_map`、`pe_ttm`、`trade_date` | 日频中位数 |
| `industry_northbound_net_buy_{N}d` | 股票级北向流水或持仓流水 | 当前原始库缺口 |

### 2.3 概念事实表需要计算的特征

| 目标特征 | 依赖基础特征 | 备注 |
| --- | --- | --- |
| `concept_return_{N}d` | `security_concept_map`、`close`、`adj_factor`、`trade_date` | `1/5/10d` |
| `concept_turnover_rate_ma_{N}d` | `security_concept_map`、`turnover_rate`、`trade_date` | `5/10d` |
| `concept_limit_up_ratio_{N}d` | `security_concept_map`、`limit_up_member` | `3/5d` |
| `concept_momentum_rank` | `concept_return_5d`、`trade_date` | 依赖概念收益结果 |
| `concept_member_count` | `security_concept_map` | 日频成员数 |
| `concept_news_volume_{N}d` | `security_concept_map`、`published_at`、`news_ts_code` | `1/3d` |

### 2.4 市场事实表需要计算的特征

| 目标特征 | 依赖基础特征 | 备注 |
| --- | --- | --- |
| `market_return_1d` | `benchmark_pct_chg` 或 `benchmark_close`、`benchmark_trade_date` | `1d` 可直接映射，也可重算 |
| `market_return_5d` | `benchmark_close`、`benchmark_trade_date` | `5d` |
| `market_return_{N}d` | `benchmark_close`、`benchmark_trade_date` | `1/5/20d` |
| `market_volatility_{N}d` | `benchmark_close` 或 `benchmark_pct_chg`、`benchmark_trade_date` | `20/60d` |
| `breadth_indicator` | `market_pct_chg` 或 `close`、`pre_close`、`trade_date` | 日频广度 |
| `market_turnover` | `market_amount`、`trade_date` | 日频聚合 |
| `limit_up_count` | `limit_up_member` | 日频聚合 |
| `limit_down_count` | `limit_down_member` | 日频聚合 |
| `sentiment_ratio` | `limit_up_member`、`limit_down_member` | 日频情绪比 |

## 3. 当前缺口

| 项目 | 缺口 |
| --- | --- |
| 行业维表 | `taxonomy` 需要平台主数据 |
| 行业事实表 | `industry_northbound_net_buy_{N}d` 缺少股票级北向资金或持仓流水 |
| 概念维表 | `concept_type` 需要平台规则枚举 |
| 市场维表 | `market_code`、`market_name`、`market_type` 需要平台配置/主数据 |

## 4. 使用方式

如果按你现在的导入口径，这份文档应这样使用：

1. 先准备第 1 节所有基础特征。
2. 第 1 节里标记为 `直接导入` 的，直接入平台。
3. 第 1 节里标记为 `计算依赖` 的，作为中间原子字段保留。
4. 再按第 2 节逐项计算目标特征并导入。
