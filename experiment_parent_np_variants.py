#!/usr/bin/env python3
import sqlite3
from datetime import datetime

import numpy as np
import pandas as pd

DB = 'tushare_data.db'
BASE_VERSION = 'v_growth_rules_20260317'
SOURCE_VERSION = 'v_growth_fix_20260317'
CANDIDATES = {
    'v_parentnp_current_20260318': 'current_yoy',
    'v_parentnp_prevpos_20260318': 'prev_pos_only',
    'v_parentnp_nosmall_20260318': 'no_small_base_5pct',
}


def prev_year_same_period(end_date: str) -> str:
    return f"{int(end_date) - 10000:08d}"


def latest_report(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    tmp = df.copy()
    tmp['ann_date'] = tmp['ann_date'].fillna('')
    tmp['end_date'] = tmp['end_date'].fillna('')
    tmp = tmp.sort_values(['ts_code', 'ann_date', 'end_date'])
    return tmp.groupby('ts_code', as_index=False).tail(1)


def calc_parent_np(asof_date: str, mode: str) -> pd.DataFrame:
    conn = sqlite3.connect(DB)
    sql = """
        SELECT ts_code, ann_date, end_date, report_type, n_income_attr_p
        FROM income
        WHERE ann_date IS NOT NULL AND ann_date <> '' AND ann_date <= ?
    """
    df = pd.read_sql_query(sql, conn, params=(asof_date,))
    if df.empty:
        conn.close()
        return pd.DataFrame(columns=['ts_code', 'factor_value'])
    df = df[df['report_type'].astype(str) == '1'].copy()
    latest = latest_report(df[['ts_code', 'ann_date', 'end_date', 'n_income_attr_p']])
    if latest.empty:
        conn.close()
        return pd.DataFrame(columns=['ts_code', 'factor_value'])
    latest = latest.rename(columns={'n_income_attr_p': 'current_value'})
    latest['prev_end_date'] = latest['end_date'].map(prev_year_same_period)
    prev = df[['ts_code', 'end_date', 'n_income_attr_p']].rename(columns={'n_income_attr_p': 'prev_value'})
    merged = latest.merge(prev, left_on=['ts_code', 'prev_end_date'], right_on=['ts_code', 'end_date'], how='left')
    conn.close()

    denom = merged['prev_value']
    current = merged['current_value']
    base = np.where((denom != 0) & denom.notna(), (current - denom) / denom, np.nan)
    ratio = denom.abs() / current.abs().replace(0, np.nan)
    ratio = ratio.where(current.abs() != 0, np.inf)

    if mode == 'current_yoy':
        value = base
    elif mode == 'prev_pos_only':
        value = np.where((denom > 0) & denom.notna(), base, np.nan)
    elif mode == 'no_small_base_5pct':
        value = np.where((denom != 0) & denom.notna() & (ratio >= 0.05), base, np.nan)
    else:
        raise ValueError(mode)

    out = merged[['ts_code']].copy()
    out['factor_value'] = value
    out = out.dropna(subset=['factor_value'])
    return out


def clone_base_version(conn: sqlite3.Connection, new_version: str):
    conn.execute('DELETE FROM factor_values WHERE factor_version=?', (new_version,))
    conn.execute(
        """
        INSERT INTO factor_values (trade_date, ts_code, factor_name, factor_value, factor_version, run_id, calc_time)
        SELECT trade_date, ts_code, factor_name, factor_value, ?, run_id, calc_time
        FROM factor_values
        WHERE factor_version=?
        """,
        (new_version, BASE_VERSION),
    )


def replace_parent_np(conn: sqlite3.Connection, new_version: str, mode: str):
    dates = pd.read_sql_query(
        "SELECT DISTINCT trade_date FROM factor_values WHERE factor_version=? ORDER BY trade_date",
        conn,
        params=(new_version,),
    )['trade_date'].tolist()
    conn.execute(
        "DELETE FROM factor_values WHERE factor_version=? AND factor_name='parent_np_growth_rate'",
        (new_version,),
    )
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    rows = []
    for d in dates:
        df = calc_parent_np(d, mode)
        if df.empty:
            continue
        for _, r in df.iterrows():
            rows.append((d, r['ts_code'], 'parent_np_growth_rate', float(r['factor_value']), new_version, f'parentnp_{mode}', now))
    conn.executemany(
        """
        INSERT INTO factor_values (trade_date, ts_code, factor_name, factor_value, factor_version, run_id, calc_time)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def main():
    conn = sqlite3.connect(DB)
    try:
        for version, mode in CANDIDATES.items():
            print('building', version, mode)
            clone_base_version(conn, version)
            inserted = replace_parent_np(conn, version, mode)
            conn.commit()
            print('inserted_parent_np_rows', inserted)
            summary = pd.read_sql_query(
                """
                SELECT trade_date, COUNT(*) AS cnt
                FROM factor_values
                WHERE factor_version=? AND factor_name='parent_np_growth_rate'
                GROUP BY trade_date
                ORDER BY trade_date DESC
                LIMIT 3
                """,
                conn,
                params=(version,),
            )
            print(summary.to_string(index=False))
    finally:
        conn.close()


if __name__ == '__main__':
    main()
