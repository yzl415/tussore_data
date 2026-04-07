#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据库管理 - 建表、读写、增量更新"""

from db_runtime import (
    DBOperationalError,
    DB_PATH,
    build_upsert_sql,
    connect_db,
    get_table_columns,
    normalize_mysql_column_type,
    write_dataframe,
)


class DBManager:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self.conn = connect_db(db_path)
        self._create_tables()

    def _create_tables(self):
        cur = self.conn.cursor()

        cur.execute("""
            CREATE TABLE IF NOT EXISTS stock_basic (
                ts_code TEXT PRIMARY KEY,
                name TEXT,
                exchange TEXT,
                area TEXT,
                industry TEXT,
                market TEXT,
                list_date TEXT,
                list_status TEXT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS trade_cal (
                cal_date TEXT PRIMARY KEY,
                exchange TEXT,
                is_open INTEGER,
                pretrade_date TEXT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS daily (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                vol REAL,
                amount REAL,
                pct_chg REAL,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_daily_date ON daily(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS daily_basic (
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
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_basic_date ON daily_basic(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS adj_factor (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                adj_factor REAL,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_adj_date ON adj_factor(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS income (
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
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS balancesheet (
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
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS cashflow (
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
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_cashflow_ann ON cashflow(ann_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS fina_indicator (
                ts_code TEXT NOT NULL,
                ann_date TEXT,
                end_date TEXT NOT NULL,
                roe REAL,
                roe_yearly REAL,
                q_roe REAL,
                q_dt_roe REAL,
                PRIMARY KEY (ts_code, end_date)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_fi_ann ON fina_indicator(ann_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS index_classify (
                index_code TEXT NOT NULL,
                industry_name TEXT,
                level TEXT,
                industry_code TEXT,
                is_pub TEXT,
                parent_code TEXT,
                src TEXT,
                PRIMARY KEY (index_code, industry_code)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS concept_board (
                concept_id TEXT PRIMARY KEY,
                concept_name TEXT,
                source TEXT,
                fetched_at TEXT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS concept_member (
                concept_id TEXT NOT NULL,
                concept_name TEXT,
                ts_code TEXT NOT NULL,
                name TEXT,
                snapshot_date TEXT NOT NULL,
                source TEXT,
                PRIMARY KEY (concept_id, ts_code, snapshot_date)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_concept_member_code ON concept_member(ts_code)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS concept_daily (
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
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_concept_daily_date ON concept_daily(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS limit_up_pool (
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
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_limit_up_pool_date ON limit_up_pool(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS limit_down_pool (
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
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_limit_down_pool_date ON limit_down_pool(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS ths_member (
                ts_code TEXT PRIMARY KEY,
                name TEXT,
                ths_code TEXT,
                ths_name TEXT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS factor_values (
                trade_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                factor_name TEXT NOT NULL,
                factor_value REAL,
                factor_version TEXT DEFAULT 'v1',
                run_id TEXT,
                calc_time TEXT,
                PRIMARY KEY (trade_date, ts_code, factor_name)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS universe_hs300 (
                trade_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                weight REAL,
                PRIMARY KEY (trade_date, ts_code)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_universe_hs300_date ON universe_hs300(trade_date)")
        cur.execute("""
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
        """)
        cur.execute("""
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
        """)
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_universe_members_snapshot "
            "ON universe_members(universe_name, snapshot_date)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_universe_members_code "
            "ON universe_members(ts_code)"
        )

        cur.execute("""
            CREATE TABLE IF NOT EXISTS index_daily (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                close REAL,
                pct_chg REAL,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_index_daily_date ON index_daily(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS suspend_d (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                suspend_timing TEXT,
                suspend_type TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_suspend_date ON suspend_d(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS stk_limit (
                ts_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                pre_close REAL,
                up_limit REAL,
                down_limit REAL,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_stk_limit_date ON stk_limit(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS moneyflow (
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
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_moneyflow_date ON moneyflow(trade_date)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS moneyflow_hsgt (
                trade_date TEXT PRIMARY KEY,
                ggt_ss REAL,
                ggt_sz REAL,
                hgt REAL,
                sgt REAL,
                north_money REAL,
                south_money REAL
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS security_news (
                news_id TEXT PRIMARY KEY,
                ts_code TEXT,
                keyword TEXT,
                title TEXT,
                content TEXT,
                published_at TEXT,
                source TEXT,
                url TEXT,
                fetched_at TEXT
            )
        """)
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_security_news_ts_pub "
            "ON security_news(ts_code, published_at)"
        )

        cur.execute("""
            CREATE TABLE IF NOT EXISTS security_news_fetch_state (
                ts_code TEXT PRIMARY KEY,
                last_fetch_at TEXT,
                fetch_status TEXT,
                news_count INTEGER,
                last_error TEXT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS security_limit_event (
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
            )
        """)
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_security_limit_event_trade "
            "ON security_limit_event(trade_date)"
        )

        cur.execute("""
            CREATE TABLE IF NOT EXISTS panel_metrics (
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
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_panel_factor ON panel_metrics(factor_name)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_panel_created ON panel_metrics(created_at)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS market_features (
                trade_date TEXT PRIMARY KEY,
                benchmark_index_code TEXT NOT NULL DEFAULT '399300.SZ',
                market_return_1d REAL,
                market_return_5d REAL,
                breadth_indicator REAL,
                sector_rotation_score REAL,
                vix_level REAL,
                definition_version TEXT DEFAULT 'v1',
                calc_time TEXT
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_market_features_benchmark ON market_features(benchmark_index_code)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS feature_service_snapshot_head (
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
            )
        """)
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_feature_snapshot_head_service_pub "
            "ON feature_service_snapshot_head(service_id, publish_status, published_at)"
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_feature_snapshot_head_trade "
            "ON feature_service_snapshot_head(service_id, trade_date)"
        )

        cur.execute("""
            CREATE TABLE IF NOT EXISTS feature_service_snapshot_row (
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
            )
        """)
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_feature_snapshot_row_service_trade "
            "ON feature_service_snapshot_row(service_id, trade_date)"
        )

        self._ensure_column("factor_values", "factor_version", "TEXT DEFAULT 'v1'")
        self._ensure_column("factor_values", "run_id", "TEXT")
        self._ensure_column("factor_values", "calc_time", "TEXT")
        self._ensure_column("stock_basic", "exchange", "TEXT")
        self._ensure_column("trade_cal", "exchange", "TEXT")
        self._ensure_column("trade_cal", "pretrade_date", "TEXT")
        self._ensure_column("daily", "pre_close", "REAL")
        self._ensure_column("fina_indicator", "grossprofit_margin", "REAL")
        self._ensure_column("fina_indicator", "netprofit_margin", "REAL")
        self._ensure_column("fina_indicator", "tr_yoy", "REAL")
        self._ensure_column("fina_indicator", "netprofit_yoy", "REAL")
        self._ensure_column("fina_indicator", "debt_to_assets", "REAL")
        self._migrate_factor_values_primary_key()
        cur.execute("CREATE INDEX IF NOT EXISTS idx_factor_name_date ON factor_values(factor_name, trade_date)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_factor_run ON factor_values(run_id)")

        self.conn.commit()

    def _ensure_column(self, table_name, column_name, column_type):
        """为历史库做轻量迁移：缺列时自动补列。"""
        cols = self._get_table_columns(table_name)
        if column_name in cols:
            return
        if self.conn.backend == "mysql":
            column_type = normalize_mysql_column_type(column_name, column_type)
        self.conn.execute(
            f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"
        )

    def _migrate_factor_values_primary_key(self):
        """将 factor_values 主键升级为包含 factor_version，避免多版本互相覆盖。"""
        if self.conn.backend == "mysql":
            return
        info = self.conn.execute("PRAGMA table_info(factor_values)").fetchall()
        pk_cols = [row[1] for row in sorted(info, key=lambda r: r[5]) if row[5] > 0]
        target_pk = ["trade_date", "ts_code", "factor_name", "factor_version"]
        if pk_cols == target_pk:
            return

        # 兼容旧表：主键为 (trade_date, ts_code, factor_name)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS factor_values_v2 (
                trade_date TEXT NOT NULL,
                ts_code TEXT NOT NULL,
                factor_name TEXT NOT NULL,
                factor_value REAL,
                factor_version TEXT DEFAULT 'v1',
                run_id TEXT,
                calc_time TEXT,
                PRIMARY KEY (trade_date, ts_code, factor_name, factor_version)
            )
        """)
        self.conn.execute("""
            INSERT OR REPLACE INTO factor_values_v2
            (trade_date, ts_code, factor_name, factor_value, factor_version, run_id, calc_time)
            SELECT
                trade_date,
                ts_code,
                factor_name,
                factor_value,
                COALESCE(factor_version, 'v1'),
                run_id,
                calc_time
            FROM factor_values
        """)
        self.conn.execute("DROP TABLE factor_values")
        self.conn.execute("ALTER TABLE factor_values_v2 RENAME TO factor_values")

    def save_df(self, df, table_name):
        """将 DataFrame 写入表，冲突时替换"""
        if df is None or df.empty:
            return 0
        # 只保留表中存在的列
        table_cols = self._get_table_columns(table_name)
        cols = [c for c in df.columns if c in table_cols]
        df = df[cols]
        return write_dataframe(self.conn, table_name, df, mode="upsert")

    def _get_table_columns(self, table_name):
        return get_table_columns(self.conn, table_name)

    def get_max_date(self, table_name, date_col='trade_date'):
        """获取表中最大日期，用于增量更新"""
        try:
            row = self.conn.execute(
                f"SELECT MAX({date_col}) FROM {table_name}"
            ).fetchone()
            return row[0] if row and row[0] else None
        except DBOperationalError:
            return None

    def get_trade_dates(self, start_date, end_date):
        """获取指定范围内的交易日列表"""
        cur = self.conn.execute(
            "SELECT cal_date FROM trade_cal WHERE is_open=1 AND cal_date>=? AND cal_date<=? ORDER BY cal_date",
            (start_date, end_date)
        )
        return [row[0] for row in cur.fetchall()]

    def get_all_stock_codes(self):
        """获取所有上市股票代码"""
        cur = self.conn.execute(
            "SELECT ts_code FROM stock_basic WHERE COALESCE(list_status, '') IN ('', 'L')"
        )
        return [row[0] for row in cur.fetchall()]

    def get_downloaded_dates(self, table_name):
        """获取表中已有的交易日集合"""
        try:
            cur = self.conn.execute(
                f"SELECT DISTINCT trade_date FROM {table_name}"
            )
            return {row[0] for row in cur.fetchall()}
        except DBOperationalError:
            return set()

    def get_downloaded_stocks(self, table_name):
        """获取财务表中已有的股票代码集合"""
        try:
            cur = self.conn.execute(
                f"SELECT DISTINCT ts_code FROM {table_name}"
            )
            return {row[0] for row in cur.fetchall()}
        except DBOperationalError:
            return set()

    def get_news_attempted_stock_codes(self):
        """获取已经尝试抓取过新闻的股票代码集合。"""
        try:
            cur = self.conn.execute(
                "SELECT ts_code FROM security_news_fetch_state WHERE ts_code IS NOT NULL"
            )
            return {row[0] for row in cur.fetchall()}
        except DBOperationalError:
            return set()

    def get_news_fetched_today_stock_codes(self):
        """获取今日已成功抓取新闻的股票代码集合。"""
        try:
            cur = self.conn.execute(
                """
                SELECT ts_code
                FROM security_news_fetch_state
                WHERE ts_code IS NOT NULL
                  AND fetch_status = 'success'
                  AND substr(last_fetch_at, 1, 10) = date('now', 'localtime')
                """
            )
            return {row[0] for row in cur.fetchall()}
        except DBOperationalError:
            return set()

    def upsert_news_fetch_state(self, ts_code, fetch_status, news_count=0, last_error=None):
        sql = build_upsert_sql(
            "security_news_fetch_state",
            ["ts_code", "last_fetch_at", "fetch_status", "news_count", "last_error"],
            self.conn.backend,
        )
        self.conn.execute(
            sql,
            (ts_code, None, fetch_status, news_count, last_error),
        )
        self.conn.execute(
            "UPDATE security_news_fetch_state SET last_fetch_at = CURRENT_TIMESTAMP WHERE ts_code = ?",
            (ts_code,),
        )
        self.conn.commit()

    def get_stock_latest_end_date(self, table_name, ts_code):
        """获取某只股票在财务表中的最大报告期"""
        try:
            row = self.conn.execute(
                f"SELECT MAX(end_date) FROM {table_name} WHERE ts_code=?",
                (ts_code,)
            ).fetchone()
            return row[0] if row and row[0] else None
        except DBOperationalError:
            return None

    def get_stock_max_date(self, table_name, ts_code, date_col='trade_date'):
        """获取某只股票在指定表中的最大日期"""
        try:
            row = self.conn.execute(
                f"SELECT MAX({date_col}) FROM {table_name} WHERE ts_code=?",
                (ts_code,),
            ).fetchone()
            return row[0] if row and row[0] else None
        except DBOperationalError:
            return None

    def get_hs300_stock_codes(self):
        """获取已入库的沪深300成分股（历史并集）"""
        try:
            cur = self.conn.execute("SELECT DISTINCT ts_code FROM universe_hs300 ORDER BY ts_code")
            return [row[0] for row in cur.fetchall()]
        except DBOperationalError:
            return []

    def get_universe_stock_codes(self, universe_name, asof_date=None):
        """获取通用股票池某个快照的股票代码；未传日期时取最新快照。"""
        try:
            if asof_date:
                row = self.conn.execute(
                    """
                    SELECT MAX(snapshot_date)
                    FROM universe_members
                    WHERE universe_name = ? AND snapshot_date <= ?
                    """,
                    (universe_name, asof_date),
                ).fetchone()
            else:
                row = self.conn.execute(
                    """
                    SELECT MAX(snapshot_date)
                    FROM universe_members
                    WHERE universe_name = ?
                    """,
                    (universe_name,),
                ).fetchone()
            snapshot_date = row[0] if row and row[0] else None
            if not snapshot_date:
                return []

            cur = self.conn.execute(
                """
                SELECT ts_code
                FROM universe_members
                WHERE universe_name = ? AND snapshot_date = ?
                ORDER BY ts_code
                """,
                (universe_name, snapshot_date),
            )
            return [row[0] for row in cur.fetchall()]
        except DBOperationalError:
            return []

    def table_count(self, table_name):
        try:
            row = self.conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()
            return row[0]
        except DBOperationalError:
            return 0

    def close(self):
        self.conn.close()
if __name__ == '__main__':
    db = DBManager()
    print(f"数据库已创建: {db.db_path}")
    for t in ['stock_basic', 'trade_cal', 'daily', 'daily_basic',
              'adj_factor', 'income', 'balancesheet', 'cashflow',
              'fina_indicator', 'index_classify', 'concept_board',
              'concept_member', 'concept_daily', 'limit_up_pool', 'limit_down_pool',
              'ths_member', 'factor_values',
              'universe_hs300', 'universe_meta', 'universe_members',
              'index_daily', 'suspend_d', 'stk_limit',
              'panel_metrics', 'market_features']:
        print(f"  {t}: {db.table_count(t)} rows")
    db.close()
