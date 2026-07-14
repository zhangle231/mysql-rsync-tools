"""节点6：生成操作说明"""

import os
from src.state import SyncState


def generate_readme(state: SyncState) -> SyncState:
    """生成运维人员操作手册"""
    export_results = state["export_results"]
    export_dir = state["export_dir"]

    readme_file = os.path.join(export_dir, "README_操作说明.md")

    # 统计
    ok_count = sum(1 for r in export_results if r["status"] == "ok" and r["rows"] > 0)
    empty_count = sum(1 for r in export_results if r["status"] == "ok" and r["rows"] == 0)
    failed_count = sum(1 for r in export_results if r["status"] == "failed")
    skipped_count = sum(1 for r in export_results if r["status"] == "skipped")
    total_rows = sum(r["rows"] for r in export_results if r["status"] == "ok")

    # 生成验证 SQL
    verify_sql_parts = []
    for r in export_results:
        if r["status"] == "ok" and r["rows"] > 0:
            table_name = r["table"].split(".")[-1]
            verify_sql_parts.append(
                f"SELECT '{table_name}' AS tbl, COUNT(*) FROM {table_name} "
                f"WHERE update_time >= '{state['last_sync_time']}' "
                f"AND update_time < '{state['current_sync_time']}'"
            )

    verify_sql = "\nUNION ALL\n".join(verify_sql_parts) + ";" if verify_sql_parts else "（无增量数据，无需验证）"

    # 文件清单表格
    file_rows = "| 文件 | 说明 |\n|------|------|\n"
    file_rows += "| file_md5.list | MD5 校验清单 |\n"
    file_rows += "| import_data.sql | 导入脚本 |\n"
    file_rows += "| *.tsv | 增量数据文件 |\n"

    # 表清单表格
    table_rows = "| 表名 | 状态 | 增量行数 |\n|------|------|--------|\n"
    for r in export_results:
        status_map = {"ok": "✅ 有数据", "failed": "❌ 失败", "skipped": "⚠️ 超限"}
        status_text = status_map.get(r["status"], r["status"])
        if r["status"] == "ok" and r["rows"] == 0:
            status_text = "⏭️ 无增量"
        table_rows += f"| {r['table']} | {status_text} | {r['rows']} |\n"

    content = f"""# 数据同步操作说明

## 本次同步概览
- 同步时间窗口: {state['last_sync_time']} ~ {state['current_sync_time']}
- 涉及表数: {len(export_results)} 张
- 有增量数据的表: {ok_count} 张
- 总增量行数: {total_rows} 行
- 生成时间: {state['current_sync_time']}

## 文件清单
{file_rows}

## 表状态
{table_rows}

## 操作步骤

### 第1步：校验文件完整性
```bash
md5sum -c file_md5.list
```
预期输出：所有文件显示 "OK"。如有 "FAILED"，请停止操作并联系开发人员。

### 第2步：备份生产库（强烈建议）
```bash
mysqldump -u user -p {state['config']['test_db']['database']} > backup_$(date +%Y%m%d).sql
```

### 第3步：执行导入
```bash
mysql -u user -p < import_data.sql
```

### 第4步：验证（可选）
执行以下 SQL 确认导入结果：
```sql
{verify_sql}
```
预期：各表 COUNT 结果应与上方表状态中的增量行数一致。

## 回滚方案
如导入异常，使用第2步的备份文件恢复：
```bash
mysql -u user -p {state['config']['test_db']['database']} < backup_YYYYMMDD.sql
```

## 注意事项
- 导入期间相关表可能短暂锁表，建议在低峰期操作
- 如遇主键冲突，脚本使用 ON DUPLICATE KEY UPDATE 自动覆盖
- 导入完成后请反馈结果给开发人员
"""

    with open(readme_file, "w", encoding="utf-8") as f:
        f.write(content)

    state["readme_file"] = readme_file
    return state
