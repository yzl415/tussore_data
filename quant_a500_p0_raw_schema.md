# quant_a500_p0_raw.db Table Schema

- Source DB: `quant_a500_p0_raw.db`
- Export time: `2026-04-01 17:13:31 CST`
- Table count: `32`

> Note: `quant_a500_p0_row.db` was not found in the workspace. This document was generated from `quant_a500_p0_raw.db`.

## adj_factor

```sql
CREATE TABLE adj_factor (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                adj_factor REAL,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## balancesheet

```sql
CREATE TABLE balancesheet (
                ts_code TEXT NOT NULL,
                ann_date TEXT,
                f_ann_date TEXT,
                end_date TEXT NOT NULL,
                report_type TEXT NOT NULL DEFAULT '1',
                total_assets REAL,
                total_liab REAL,
                total_hldr_eqy_exc_min_int REAL,
                total_cur_assets REAL,
                total_cur_liab REAL,
                total_nca REAL,
                total_ncl REAL,
                money_cap REAL,
                accounts_receiv REAL,
                inventories REAL,
                goodwill REAL,
                PRIMARY KEY (ts_code, end_date, report_type)
            );
```

## cashflow

```sql
CREATE TABLE cashflow (
                ts_code TEXT NOT NULL,
                ann_date TEXT,
                f_ann_date TEXT,
                end_date TEXT NOT NULL,
                report_type TEXT NOT NULL DEFAULT '1',
                n_cashflow_act REAL,
                n_cashflow_inv_act REAL,
                n_cash_flows_fnc_act REAL,
                free_cashflow REAL,
                PRIMARY KEY (ts_code, end_date, report_type)
            );
```

## concept_board

```sql
CREATE TABLE concept_board (
                concept_id TEXT PRIMARY KEY,
                concept_name TEXT,
                source TEXT,
                fetched_at TEXT
            );
```

## concept_daily

```sql
CREATE TABLE concept_daily (
                concept_id TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                concept_name TEXT,
                leading TEXT,
                leading_code TEXT,
                pct_change REAL,
                leading_pct REAL,
                total_mv REAL,
                turnover_rate REAL,
                up_num INTEGER,
                down_num INTEGER,
                idx_type TEXT,
                level TEXT,
                source TEXT,
                PRIMARY KEY (concept_id, trade_date)
            );
```

## concept_member

```sql
CREATE TABLE concept_member (
                concept_id TEXT NOT NULL,
                concept_name TEXT,
                ts_code TEXT NOT NULL,
                name TEXT,
                snapshot_date TEXT NOT NULL,
                source TEXT,
                PRIMARY KEY (concept_id, ts_code, snapshot_date)
            );
```

## daily

```sql
CREATE TABLE daily (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                vol REAL,
                amount REAL,
                pct_chg REAL, pre_close REAL,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## daily_basic

```sql
CREATE TABLE daily_basic (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                pe REAL,
                pe_ttm REAL,
                pb REAL,
                ps REAL,
                ps_ttm REAL,
                dv_ratio REAL,
                dv_ttm REAL,
                total_share REAL,
                float_share REAL,
                total_mv REAL,
                circ_mv REAL,
                turnover_rate REAL,
                turnover_rate_f REAL,
                volume_ratio REAL,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## factor_values

```sql
CREATE TABLE "factor_values" (
                trade_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                factor_name TEXT NOT NULL,
                factor_value REAL,
                factor_version TEXT DEFAULT 'v1',
                run_id TEXT,
                calc_time TEXT,
                PRIMARY KEY (trade_date, ts_code, factor_name, factor_version)
            );
```

## feature_service_snapshot_head

```sql
CREATE TABLE feature_service_snapshot_head (
                snapshot_id TEXT PRIMARY KEY,
                service_id INTEGER NOT NULL,
                service_name TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                factor_version TEXT NOT NULL,
                benchmark_index_code TEXT NOT NULL,
                universe_name TEXT NOT NULL,
                universe_snapshot_date TEXT NOT NULL,
                expected_count INTEGER NOT NULL,
                record_count INTEGER NOT NULL,
                complete_count INTEGER NOT NULL,
                completeness_ratio REAL NOT NULL,
                publish_status TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                published_at TEXT NOT NULL
            );
```

## feature_service_snapshot_row

```sql
CREATE TABLE feature_service_snapshot_row (
                snapshot_id TEXT NOT NULL,
                service_id INTEGER NOT NULL,
                trade_date TEXT NOT NULL,
                factor_version TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                name TEXT,
                net_asset_growth_rate REAL,
                total_profit_growth_rate REAL,
                parent_np_growth_rate REAL,
                roe_q REAL,
                roe_ytd REAL,
                roe_q_dt REAL,
                financing_cf_growth_rate REAL,
                bias10 REAL,
                trix10 REAL,
                cci10 REAL,
                market_return_1d REAL,
                market_return_5d REAL,
                breadth_indicator REAL,
                sector_rotation_score REAL,
                vix_level REAL,
                PRIMARY KEY (snapshot_id, ts_code)
            );
```

## fina_indicator

```sql
CREATE TABLE fina_indicator (
                ts_code TEXT NOT NULL,
                ann_date TEXT,
                end_date TEXT NOT NULL,
                roe REAL,
                roe_yearly REAL,
                q_roe REAL,
                q_dt_roe REAL, grossprofit_margin REAL, netprofit_margin REAL, tr_yoy REAL, netprofit_yoy REAL, debt_to_assets REAL,
                PRIMARY KEY (ts_code, end_date)
            );
```

## income

```sql
CREATE TABLE income (
                ts_code TEXT NOT NULL,
                ann_date TEXT,
                f_ann_date TEXT,
                end_date TEXT NOT NULL,
                report_type TEXT NOT NULL DEFAULT '1',
                revenue REAL,
                oper_cost REAL,
                operate_profit REAL,
                total_profit REAL,
                n_income REAL,
                n_income_attr_p REAL,
                ebit REAL,
                PRIMARY KEY (ts_code, end_date, report_type)
            );
```

## index_classify

```sql
CREATE TABLE index_classify (
                index_code TEXT NOT NULL,
                industry_name TEXT,
                level TEXT,
                industry_code TEXT,
                is_pub TEXT,
                parent_code TEXT,
                src TEXT,
                PRIMARY KEY (index_code, industry_code)
            );
```

## index_daily

```sql
CREATE TABLE index_daily (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                close REAL,
                pct_chg REAL,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## limit_down_pool

```sql
CREATE TABLE limit_down_pool (
                trade_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                name TEXT,
                latest_price REAL,
                pct_chg REAL,
                amount REAL,
                turnover_rate REAL,
                industry TEXT,
                source TEXT,
                PRIMARY KEY (trade_date, ts_code)
            );
```

## limit_up_pool

```sql
CREATE TABLE limit_up_pool (
                trade_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                name TEXT,
                latest_price REAL,
                pct_chg REAL,
                amount REAL,
                turnover_rate REAL,
                limit_up_days INTEGER,
                first_limit_time TEXT,
                last_limit_time TEXT,
                industry TEXT,
                source TEXT,
                PRIMARY KEY (trade_date, ts_code)
            );
```

## market_features

```sql
CREATE TABLE market_features (
                trade_date TEXT PRIMARY KEY,
                benchmark_index_code TEXT NOT NULL DEFAULT '399300.SZ',
                market_return_1d REAL,
                market_return_5d REAL,
                breadth_indicator REAL,
                sector_rotation_score REAL,
                vix_level REAL,
                definition_version TEXT DEFAULT 'v1',
                calc_time TEXT
            );
```

## moneyflow

```sql
CREATE TABLE moneyflow (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                buy_sm_vol REAL,
                buy_sm_amount REAL,
                sell_sm_vol REAL,
                sell_sm_amount REAL,
                buy_md_vol REAL,
                buy_md_amount REAL,
                sell_md_vol REAL,
                sell_md_amount REAL,
                buy_lg_vol REAL,
                buy_lg_amount REAL,
                sell_lg_vol REAL,
                sell_lg_amount REAL,
                buy_elg_vol REAL,
                buy_elg_amount REAL,
                sell_elg_vol REAL,
                sell_elg_amount REAL,
                net_mf_vol REAL,
                net_mf_amount REAL,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## moneyflow_hsgt

```sql
CREATE TABLE moneyflow_hsgt (
                trade_date TEXT PRIMARY KEY,
                ggt_ss REAL,
                ggt_sz REAL,
                hgt REAL,
                sgt REAL,
                north_money REAL,
                south_money REAL
            );
```

## panel_metrics

```sql
CREATE TABLE panel_metrics (
                run_id TEXT NOT NULL,
                factor_name TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                metric_value REAL,
                eval_start TEXT,
                eval_end TEXT,
                pool_code TEXT,
                rebalance_freq TEXT,
                group_num INTEGER,
                return_horizon INTEGER,
                ic_method TEXT,
                params_json TEXT,
                created_at TEXT,
                PRIMARY KEY (run_id, factor_name, metric_name)
            );
```

## security_limit_event

```sql
CREATE TABLE security_limit_event (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                name TEXT,
                limit_up_flag INTEGER,
                limit_down_flag INTEGER,
                limit_up_days INTEGER,
                blowup_count INTEGER,
                first_limit_time TEXT,
                last_limit_time TEXT,
                latest_price REAL,
                pct_chg REAL,
                turnover_rate REAL,
                amount REAL,
                float_mv REAL,
                total_mv REAL,
                industry TEXT,
                source TEXT,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## security_news

```sql
CREATE TABLE security_news (
                news_id TEXT PRIMARY KEY,
                ts_code TEXT,
                keyword TEXT,
                title TEXT,
                content TEXT,
                published_at TEXT,
                source TEXT,
                url TEXT,
                fetched_at TEXT
            );
```

## security_news_fetch_state

```sql
CREATE TABLE security_news_fetch_state (
                ts_code TEXT PRIMARY KEY,
                last_fetch_at TEXT,
                fetch_status TEXT,
                news_count INTEGER,
                last_error TEXT
            );
```

## stk_limit

```sql
CREATE TABLE stk_limit (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                pre_close REAL,
                up_limit REAL,
                down_limit REAL,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## stock_basic

```sql
CREATE TABLE stock_basic (
                ts_code TEXT PRIMARY KEY,
                name TEXT,
                exchange TEXT,
                area TEXT,
                industry TEXT,
                market TEXT,
                list_date TEXT,
                list_status TEXT
            );
```

## suspend_d

```sql
CREATE TABLE suspend_d (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                suspend_timing TEXT,
                suspend_type TEXT,
                PRIMARY KEY (ts_code, trade_date)
            );
```

## ths_member

```sql
CREATE TABLE ths_member (
                ts_code TEXT PRIMARY KEY,
                name TEXT,
                ths_code TEXT,
                ths_name TEXT
            );
```

## trade_cal

```sql
CREATE TABLE trade_cal (
                cal_date TEXT PRIMARY KEY,
                exchange TEXT,
                is_open INTEGER,
                pretrade_date TEXT
            );
```

## universe_hs300

```sql
CREATE TABLE universe_hs300 (
                trade_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                weight REAL,
                PRIMARY KEY (trade_date, ts_code)
            );
```

## universe_members

```sql
CREATE TABLE universe_members (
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
            );
```

## universe_meta

```sql
CREATE TABLE universe_meta (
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
            );
```
