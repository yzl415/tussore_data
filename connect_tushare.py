#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tushare Pro 数据接口连接脚本
需要先安装: pip install tushare
"""

import tushare as ts
import pandas as pd
from datetime import datetime, timedelta


class TushareClient:
    """Tushare Pro 客户端封装类"""

    def __init__(self, token):
        """
        初始化Tushare Pro接口
        :param token: Tushare Pro的token
        """
        self.token = token
        ts.set_token(token)
        self.pro = ts.pro_api()
        print("Tushare Pro 接口初始化成功")

    def get_daily(self, ts_code=None, trade_date=None, start_date=None, end_date=None):
        """
        获取股票日线行情数据
        :param ts_code: 股票代码，如 '000001.SZ'
        :param trade_date: 交易日期，格式 'YYYYMMDD'
        :param start_date: 开始日期，格式 'YYYYMMDD'
        :param end_date: 结束日期，格式 'YYYYMMDD'
        :return: DataFrame
        """
        try:
            df = self.pro.daily(
                ts_code=ts_code,
                trade_date=trade_date,
                start_date=start_date,
                end_date=end_date
            )
            print(f"成功获取 {len(df)} 条日线数据")
            return df
        except Exception as e:
            print(f"获取日线数据失败: {e}")
            return None

    def get_stock_basic(self, exchange='', list_status='L'):
        """
        获取股票基本信息
        :param exchange: 交易所 SSE上交所 SZSE深交所
        :param list_status: 上市状态 L上市 D退市 P暂停上市
        :return: DataFrame
        """
        try:
            df = self.pro.stock_basic(exchange=exchange, list_status=list_status)
            print(f"成功获取 {len(df)} 只股票基本信息")
            return df
        except Exception as e:
            print(f"获取股票基本信息失败: {e}")
            return None

    def get_trade_cal(self, exchange='SSE', start_date=None, end_date=None):
        """
        获取交易日历
        :param exchange: 交易所 SSE上交所 SZSE深交所
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: DataFrame
        """
        try:
            df = self.pro.trade_cal(
                exchange=exchange,
                start_date=start_date,
                end_date=end_date
            )
            print(f"成功获取 {len(df)} 条交易日历数据")
            return df
        except Exception as e:
            print(f"获取交易日历失败: {e}")
            return None

    def get_daily_basic(self, ts_code=None, trade_date=None, start_date=None, end_date=None):
        """
        获取每日指标数据（市盈率、市净率等）
        :param ts_code: 股票代码
        :param trade_date: 交易日期
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: DataFrame
        """
        try:
            df = self.pro.daily_basic(
                ts_code=ts_code,
                trade_date=trade_date,
                start_date=start_date,
                end_date=end_date
            )
            print(f"成功获取 {len(df)} 条每日指标数据")
            return df
        except Exception as e:
            print(f"获取每日指标失败: {e}")
            return None


def main():
    """主函数 - 使用示例"""

    # 替换为你的Tushare token
    TOKEN = '1c08876a4d0f78f53915b1b5f92a6bd18ad640c4b9470976bb3ee617'

    # 初始化客户端
    client = TushareClient(TOKEN)

    # 示例1: 获取平安银行最近10天的日线数据
    print("\n=== 示例1: 获取平安银行日线数据 ===")
    end_date = datetime.now().strftime('%Y%m%d')
    start_date = (datetime.now() - timedelta(days=10)).strftime('%Y%m%d')
    df_daily = client.get_daily(
        ts_code='000001.SZ',
        start_date=start_date,
        end_date=end_date
    )
    if df_daily is not None:
        print(df_daily.head())

    # 示例2: 获取所有上市股票基本信息
    # print("\n=== 示例2: 获取股票列表 ===")
    # df_stocks = client.get_stock_basic(list_status='L')
    # if df_stocks is not None:
    #     print(df_stocks.head())

    # 示例3: 获取最近一周的交易日历
    # print("\n=== 示例3: 获取交易日历 ===")
    # df_cal = client.get_trade_cal(
    #     exchange='SSE',
    #     start_date=start_date,
    #     end_date=end_date
    # )
    # if df_cal is not None:
    #     print(df_cal)

    # 示例4: 获取某只股票的每日指标
    print("\n=== 示例4: 获取每日指标 ===")
    df_basic = client.get_daily_basic(
        ts_code='000001.SZ',
        start_date=start_date,
        end_date=end_date
    )
    if df_basic is not None:
        print(df_basic.head())


if __name__ == '__main__':
    main()
