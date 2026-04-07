"""
This is a insert mysql Python module.

This module provides a simple example of how to document a Python module,
class, function, and method with comments and docstrings.
"""

# import mysql.connector
import argparse

import numpy as np
import pandas as pd
import pymysql


def get_excel_data(file_path="./"):
    df = pd.read_excel(file_path)

    # 将所有NaN转换为None
    df = df.replace({np.nan: None})

    return df.values


def has_duplicate_pairs(data, f1, f2=None):
    """
    检测导入文件中是否包含重复项
    1.f1单行检测
    2.f1:f2 两行检测
    """
    seen = set()
    for item in data:
        if f2 is None:
            pair = item[f1]
            if pair in seen:
                raise Exception(f"导入数据检测出重复项:{item[f1]}")
        else:
            pair = (item[f1], item[f2])
            if pair in seen:
                raise Exception(f"导入数据检测出重复项:{item[f1]},{item[f2]}")
        seen.add(pair)
    return False


def get_projects(cursor):
    """
    获取项目列表
    """
    query = "SELECT name,id FROM config_project where is_delete = 0"
    cursor.execute(query)
    results = cursor.fetchall()

    return {row[0]: row[1] for row in results}


def get_topics(cursor, project_id):
    """
    获取主题域列表
    """
    query = (
        f"SELECT name,id FROM topic_domain "
        f"where is_delete = 0 and project_id = {project_id}"
    )
    cursor.execute(query)
    results = cursor.fetchall()
    return {row[0]: row[1] for row in results}


def get_entitys(cursor, project_id):
    """
    获取实体列表
    """
    query = (
        "SELECT name,code,id,dim_table,fact_table,ins_name_col,ins_code_col "
        f"FROM entity_info where is_delete = 0 and project_id = {project_id}"
    )
    cursor.execute(query)
    results = cursor.fetchall()
    return {row[0]: row for row in results}, {row[1]: row[2] for row in results}


def get_feature_detail(cursor, project_id, entity_id, code):
    """
    获取单个特征信息
    """
    query = (
        "SELECT name,code, project_id,data_type,source_type,field_type,"
        "source_table,data_length,data_accuracy "
        "FROM feature_basic "
        f"where deleted = 0 and project_id = {project_id} "
        f"and entity_id = {entity_id} and code = '{code}'"
    )
    cursor.execute(query)
    results = cursor.fetchall()
    r = results[0]

    return (
        f"('{r[0]}','{r[1]}',{r[2]},'{r[3]}',{r[4]},{r[5]},"
        f"'{r[6]}',{r[7]},{r[8]})"
    )


def get_features(cursor, project_id):
    """
    获取特征列表
    """
    query = (
        "SELECT name,code,id,entity_id from feature_basic "
        f"where deleted = 0 and project_id = {project_id}"
    )
    cursor.execute(query)
    results = cursor.fetchall()
    return {f"{row[0]}:{row[3]}": row for row in results}


def check_et_ready_data(input_data, projects, topics, entity_name_map, entity_code_map):
    """
    检查实体导入数据生成用于导入的数据列表
    """
    ready_data = []
    for index, d in enumerate(input_data):
        if len(d) < 6:
            raise Exception(f"数据格式错误，缺少参数，第{index}行，数据:{d}")
        if d[0] in entity_name_map:
            raise Exception(f"实体名称重复，第{index}行，数据:{d}")
        if d[1] in entity_code_map:
            raise Exception(f"实体编码重复，第{index}行，数据:{d}")
        if d[2] not in projects:
            raise Exception(f"项目不存在，第{index}行，数据:{d}")
        if d[3] not in topics:
            raise Exception(f"主题域不存在，{d}")

        name, code, project_id, topic_domain_id, desc, table_type = (
            d[0],
            d[1],
            projects[d[2]],
            topics[d[3]],
            d[4],
            2,
        )
        high_entity = entity_name_map[d[5]] if d[5] and d[5] in entity_name_map else 0
        high_level_entity = high_entity[2] if high_entity else 0
        ins_name_col = ""
        ins_code_col = ""

        if high_entity:
            high_code = high_entity[1]
            high_name = high_entity[0]

            ins_name_col = high_entity[5]
            ins_code_col = high_entity[6]
            if not ins_name_col:
                raise Exception(f"请先配置实体:{high_name}特征表实例名称")

            if not ins_code_col:
                raise Exception(f"请先配置实体:{high_name}特征表实例编码")

            dim_table, fact_table = generate_table(high_code)
        else:
            dim_table, fact_table = generate_table(code)

        ready_data.append(
            f"(1,1,'{name}','{code}',{project_id},{topic_domain_id},"
            f"'{desc}',{high_level_entity},'{dim_table}','{fact_table}',"
            f"{table_type},'{ins_name_col}','{ins_code_col}')"
        )

    return ",".join(ready_data)


def generate_table(code):
    return f"ads_ffs_{code}_dim_rt", f"ads_ffs_feature_fact_{code}_rti"


def entity_insert_event(
    cursor, insert_data_sql, project_id, input_data, ins_name_sql, ins_code_sql
):
    """
    执行实体列表批量插入数据库
    """
    sql = (
        "insert into entity_info "
        "(status,type,name,code, project_id,topic_domain_id,"
        "desc,high_level_entity,dim_table,fact_table,table_type,ins_name_col,"
        f"ins_code_col) values {insert_data_sql}"
    )
    cursor.execute(sql)

    # 将实体的维表固定列特征插入数据库
    ins_data = []
    for r in input_data:
        query = (
            "select id,high_level_entity from entity_info "
            f"where project_id = {project_id} and name = '{r[0]}' and is_delete = 0"
        )
        cursor.execute(query)
        results = cursor.fetchall()
        line = results[0]
        et_id = line[0]

        # ins_data.append(f"({ins_name_sql},{is_online},{et_id})")
        # ins_data.append(f"({ins_code_sql},{is_online},{et_id})")
        ins_data.append(f"({ins_name_sql},{et_id})")
        ins_data.append(f"({ins_code_sql},{et_id})")

    ins_sql = ",".join(ins_data)
    # sql = f"insert into feature_basic (name,code, project_id,data_type,source_type,"
    #       f"field_type,source_table,is_online,entity_id) values {ins_sql}"
    sql = (
        "insert into feature_basic "
        "(name,code, project_id,data_type,source_type,field_type,"
        f"source_table,data_length,data_accuracy,entity_id) values {ins_sql}"
    )

    cursor.execute(sql)
    # sql = f"update feature_basic set is_online = 1 where project_id = {project_id};"
    # cursor.execute(sql)
    # 插入语句事务提交生效
    cnx.commit()

    cursor.close()
    cnx.close()


def entity_import_func(cursor, file_path=""):
    """
    实体导入
    """
    input_data = get_excel_data(file_path)

    has_duplicate_pairs(input_data, 0)
    has_duplicate_pairs(input_data, 1)

    projects = get_projects(cursor)
    try:
        project_id = projects[input_data[0][2]]
    except Exception:
        raise Exception(f"项目未找到,请先创建:{input_data[0][2]}")

    topics = get_topics(cursor, project_id)

    entity_name_map, entity_code_map = get_entitys(cursor, project_id)
    if input_data[0][5] not in entity_name_map:
        raise Exception(f"上游实体名称未未找到,请填写:{input_data[0][5]}")

    high_entity = entity_name_map[input_data[0][5]]
    ins_name_sql = get_feature_detail(cursor, project_id, high_entity[2], high_entity[5])
    ins_code_sql = get_feature_detail(cursor, project_id, high_entity[2], high_entity[6])

    ready_data = check_et_ready_data(
        input_data, projects, topics, entity_name_map, entity_code_map
    )

    entity_insert_event(
        cursor, ready_data, project_id, input_data, ins_name_sql, ins_code_sql
    )


def feature_import_func(cursor, file_path):
    """
    特征导入
    """
    input_data = get_excel_data(file_path)

    has_duplicate_pairs(input_data, 0, 1)

    projects = get_projects(cursor)

    try:
        project_id = projects[input_data[0][2]]
    except Exception:
        raise Exception(f"项目未找到,请先创建:{input_data[0][2]}")

    entitys, _ = get_entitys(cursor, project_id)

    ft_map = get_features(cursor, project_id)

    source_table = entitys[input_data[0][3]][4]

    ready_data = check_ft_ready_data(
        input_data, projects, entitys, ft_map, source_table
    )

    ft_insert_event(cursor, ready_data)


def check_ft_ready_data(input_data, projects, entitys, feature_name_map, source_table):
    """
    检测特征数据返回导入数据库的数据列表
    """
    ready_data = []

    for index, d in enumerate(input_data):
        if not d[0]:
            raise Exception(f"名称不能为空,第{index}行, 数据:{d}")
        if not d[1]:
            raise Exception(f"编码不能为空,第{index}行, 数据:{d}")
        if d[2] not in projects:
            raise Exception(f"项目不存在, 第{index}行, 数据:{d}")

        if d[3] not in entitys:
            raise Exception(f"实体不存在,{d}")

        if len(d) < 8:
            raise Exception(f"数据格式错误，缺少参数，第{index}行，数据:{d}")

        name, code, project_id, entity_id, unit = (
            d[0],
            d[1],
            projects[d[2]],
            entitys[d[3]][2],
            d[7],
        )

        if f"{d[0]}:{entity_id}" in feature_name_map:
            raise Exception(f"特征重复, 第{index}行, 数据:{d}")

        # ready_data.append(
        #     f"('{name}','{code}',{project_id},{entity_id},'int',2,2,"
        #     f"'{source_table}',10,10,1)"
        # )
        ready_data.append(
            f"('{name}','{code}',{project_id},{entity_id},'decimal',2,2,"
            f"'{source_table}',27,9,'{unit}')"
        )
    return ",".join(ready_data)


def ft_insert_event(cursor, insert_data_sql):
    # sql = f"insert into feature_basic (name,code, project_id,entity_id,data_type,"
    #       f"source_type,field_type,source_table,data_length,data_accuracy,is_online)"
    #       f" values {insert_data_sql}"
    sql = (
        "insert into feature_basic "
        "(name,code, project_id,entity_id,data_type,source_type,field_type,"
        f"source_table,data_length,data_accuracy,unit) values {insert_data_sql}"
    )
    cursor.execute(sql)

    cnx.commit()
    cursor.close()
    cnx.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="解析命令行参数")
    parser.add_argument("-i", help="数据库IP", required=True)
    parser.add_argument("-o", help="数据库端口号", required=True)
    parser.add_argument("-u", help="数据库用户名", required=True)
    parser.add_argument("-p", help="数据库密码", required=True)
    parser.add_argument("-d", help="数据库名", required=True)
    parser.add_argument("-f", help="文件路径", required=True)
    parser.add_argument("-t", help="导入类型", required=True)

    """
    示例:
    导入实体:python script_import.py -i 192.168.41.76 -u ffs -p FFs@2025! -d ffs_dev -o 3306 -t 1 -f et.xlsx
    导入特征:python script_import.py -i 192.168.41.76 -u ffs -p FFs@2025! -d ffs_dev -o 3306 -t 2 -f ft.xlsx
    """

    args = parser.parse_args()
    print(args)
    try:
        cnx = pymysql.connect(
            host=args.i,
            port=int(args.o),
            user=args.u,
            password=args.p,
            database=args.d,
        )
        cursor = cnx.cursor()
    except Exception as e:
        raise Exception(f"数据库连接失败,{e}")

    if args.t == "1":
        entity_import_func(cursor, args.f)
    elif args.t == "2":
        feature_import_func(cursor, args.f)
    else:
        raise Exception("导入类型未找到 -t; 1-实体 2-特征")

    print("=============导入完成=============")
