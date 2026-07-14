"""节点2：表发现"""

import os
from src.state import SyncState
from src.utils.db import connect_with_retry


def discover_tables(state: SyncState) -> SyncState:
    """连接测试库，查询 information_schema，生成 table_list.conf"""
    config = state["config"]
    table_list_path = config["paths"]["table_list"]

    # 如果 table_list.conf 已存在，直接读取
    if os.path.exists(table_list_path):
        from src.utils.file_utils import read_table_list

        tables = read_table_list(table_list_path)
        state["tables"] = tables
        state["skipped_tables"] = []
        return state

    # 连接测试库查询
    conn = connect_with_retry(config)

    try:
        cursor = conn.cursor()
        db_name = config["test_db"]["database"]
        time_field = config["export"]["time_field"]

        # 查询所有基础表
        cursor.execute(
            "SELECT TABLE_NAME FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE' "
            "ORDER BY TABLE_NAME",
            (db_name,),
        )
        all_tables = [row[0] for row in cursor.fetchall()]

        tables = []
        skipped_tables = []

        for table_name in all_tables:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s",
                (db_name, table_name, time_field),
            )
            has_field = cursor.fetchone()[0] > 0

            full_name = f"{db_name}.{table_name}"
            if has_field:
                tables.append(full_name)
            else:
                skipped_tables.append({"table": full_name, "reason": f"无 {time_field} 字段"})

        # 写入配置文件
        with open(table_list_path, "w", encoding="utf-8") as f:
            f.write("# 业务表清单 - 自动生成\n")
            f.write(f"# 数据库: {db_name}\n")
            f.write(f"# 时间字段: {time_field}\n")
            f.write("# 修改后保存即可，下次导出时生效\n\n")
            for t in tables:
                f.write(f"{t}\n")

        state["tables"] = tables
        state["skipped_tables"] = skipped_tables

        for s in skipped_tables:
            state.setdefault("warnings", []).append(
                f"[W001] {s['table']}: {s['reason']}"
            )

    finally:
        conn.close()

    return state
