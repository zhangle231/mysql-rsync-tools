"""节点5：生成导入脚本"""

import csv
import os
from src.state import SyncState


def generate_import_script(state: SyncState) -> SyncState:
    """生成生产端可执行的 MySQL 导入 SQL"""
    export_results = state["export_results"]
    export_dir = state["export_dir"]
    config = state["config"]
    db_name = config["test_db"]["database"]

    import_file = os.path.join(export_dir, "import_data.sql")
    lines = []
    lines.append("-- ============================================================")
    lines.append("-- 自动生成的导入脚本")
    lines.append(f"-- 生成时间: {state['current_sync_time']}")
    lines.append("-- 使用方式: mysql -u user -p < import_data.sql")
    lines.append("-- 执行前请先根据实际路径修改 LOAD DATA 中的文件路径")
    lines.append("-- ============================================================")
    lines.append("")
    lines.append(f"USE {db_name};")
    lines.append("")

    for result in export_results:
        if result["status"] != "ok":
            continue
        if result["rows"] == 0:
            lines.append(f"-- [表] {result['table']} (无增量数据，跳过)")
            lines.append("")
            continue

        table_name = result["table"].split(".")[-1]
        rows = result["rows"]
        columns = result.get("columns", [])

        if rows <= 1000 and columns:
            # 小数据量：生成 INSERT 语句
            col_list = ", ".join(columns)
            update_clause = ", ".join(
                f"{col} = VALUES({col})" for col in columns
            )

            tsv_path = result["file"]
            with open(tsv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f, delimiter="\t", escapechar="\\",
                                    lineterminator="\n", quoting=csv.QUOTE_NONE)

                values_rows = []
                for row in reader:
                    vals = []
                    for v in row:
                        if v == "\\N":
                            vals.append("NULL")
                        else:
                            escaped = v.replace("\\", "\\\\").replace("'", "\\'")
                            vals.append(f"'{escaped}'")
                    values_rows.append(f"({', '.join(vals)})")

            lines.append(f"-- [表] {result['table']} (增量 {rows} 行)")
            lines.append(f"INSERT INTO {table_name} ({col_list}) VALUES")
            for i, vr in enumerate(values_rows):
                comma = "," if i < len(values_rows) - 1 else ""
                lines.append(f"  {vr}{comma}")
            lines.append(f"ON DUPLICATE KEY UPDATE")
            lines.append(f"  {update_clause};")
            lines.append("")

        else:
            # 大数据量：LOAD DATA
            file_name = os.path.basename(result["file"])
            lines.append(f"-- [表] {result['table']} (增量 {rows} 行)")
            lines.append(f"LOAD DATA LOCAL INFILE '/path/to/export/{file_name}'")
            lines.append(f"INTO TABLE {table_name}")
            lines.append("CHARACTER SET utf8mb4")
            lines.append("FIELDS TERMINATED BY '\\t'")
            lines.append("ESCAPED BY '\\\\'")
            lines.append("LINES TERMINATED BY '\\n';")
            lines.append("")

    with open(import_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    state["import_script"] = import_file
    return state
