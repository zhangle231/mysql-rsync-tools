"""节点3：增量导出"""

import csv
import os
import time
from src.state import SyncState
from src.utils.db import connect_with_retry
from src.utils.file_utils import read_last_sync_time, ensure_dir


def export_tables(state: SyncState, base_dir: str = None) -> SyncState:
    """逐表导出增量 TSV"""
    config = state["config"]
    tables = state["tables"]
    db_name = config["test_db"]["database"]
    time_field = config["export"]["time_field"]
    batch_size = config["export"]["batch_size"]
    max_rows = config["export"]["max_rows_per_table"]

    if base_dir is None:
        base_dir = config["paths"]["base_dir"]

    # 确定工作目录
    from datetime import datetime

    export_dir = os.path.join(base_dir, f"export_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
    ensure_dir(export_dir)
    state["export_dir"] = export_dir

    # 连接测试库
    conn = connect_with_retry(config)

    try:
        cursor = conn.cursor()

        # 记录当前时间作为截止时间
        cursor.execute("SELECT NOW()")
        current_sync_time = str(cursor.fetchone()[0])
        state["current_sync_time"] = current_sync_time

        # 读取上次同步时间
        last_sync_file = os.path.join(base_dir, "last_sync_time.txt")
        start_time = config["export"].get("start_time")
        last_sync_time = read_last_sync_time(last_sync_file, fallback=start_time)
        state["last_sync_time"] = last_sync_time

        export_results = []

        for table_full in tables:
            table_name = table_full.split(".")[-1]
            output_file = os.path.join(export_dir, f"{table_name}.tsv")

            try:
                # 步骤 a：检查增量行数
                count_sql = (
                    f"SELECT COUNT(*) FROM {table_full} "
                    f"WHERE {time_field} >= %s AND {time_field} < %s"
                )
                cursor.execute(count_sql, (last_sync_time, current_sync_time))
                row_count = cursor.fetchone()[0]

                if row_count > max_rows:
                    export_results.append({
                        "table": table_full,
                        "file": output_file,
                        "rows": row_count,
                        "status": "skipped",
                        "reason": f"增量 {row_count} 行超出阈值 {max_rows}",
                    })
                    state.setdefault("warnings", []).append(
                        f"[W003] {table_full}: 增量 {row_count} 行超出阈值 {max_rows}"
                    )
                    continue

                if row_count == 0:
                    # 空增量，仍然写入空文件（保留表结构占位）
                    with open(output_file, "w", encoding="utf-8", newline="") as f:
                        pass
                    export_results.append({
                        "table": table_full,
                        "file": output_file,
                        "rows": 0,
                        "status": "ok",
                        "note": "本周期无增量数据",
                    })
                    state.setdefault("warnings", []).append(
                        f"[W002] {table_full}: 本周期无增量数据"
                    )
                    continue

                # 步骤 b：执行导出
                export_sql = (
                    f"SELECT * FROM {table_full} "
                    f"WHERE {time_field} >= %s AND {time_field} < %s"
                )

                # 获取列名
                cursor.execute(export_sql, (last_sync_time, current_sync_time))
                columns = [desc[0] for desc in cursor.description]

                with open(output_file, "w", encoding="utf-8", newline="") as f:
                    writer = csv.writer(
                        f, delimiter="\t", escapechar="\\",
                        lineterminator="\n", quoting=csv.QUOTE_NONE,
                    )
                    exported = 0
                    while True:
                        rows = cursor.fetchmany(batch_size)
                        if not rows:
                            break
                        for row in rows:
                            writer.writerow([
                                "\\N" if v is None else str(v) for v in row
                            ])
                        exported += len(rows)

                export_results.append({
                    "table": table_full,
                    "file": output_file,
                    "rows": exported,
                    "status": "ok",
                    "columns": columns,
                })

            except Exception as e:
                # 单表失败隔离
                export_results.append({
                    "table": table_full,
                    "file": output_file,
                    "rows": 0,
                    "status": "failed",
                    "reason": str(e),
                })
                state.setdefault("errors", []).append({
                    "node": "export_tables",
                    "table": table_full,
                    "error": str(e),
                })

        state["export_results"] = export_results

    finally:
        conn.close()

    return state
