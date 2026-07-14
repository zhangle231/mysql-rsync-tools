---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: f4ff5be3e1f50ff475cd88e8c986c75f_0f2ff4aa7f5611f19adb525400826444
    ReservedCode1: 7o4J9mei+FO4tsmRm2/a+Eem+IAzz185Bv7Di6O6gBMgjqhg9HmSj7dokH/a793lNR57ocAi3j3tgitEBUCOhFCCxnklxk4ucD390oH2p1KOPiFoz2bIOgafHqTZVOGBKogvmgL2rU2kS8BSRvI/ymHs7PxBUsWCA5oexy/2E7kUGP5JTFWcjAJpaSY=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: f4ff5be3e1f50ff475cd88e8c986c75f_0f2ff4aa7f5611f19adb525400826444
    ReservedCode2: 7o4J9mei+FO4tsmRm2/a+Eem+IAzz185Bv7Di6O6gBMgjqhg9HmSj7dokH/a793lNR57ocAi3j3tgitEBUCOhFCCxnklxk4ucD390oH2p1KOPiFoz2bIOgafHqTZVOGBKogvmgL2rU2kS8BSRvI/ymHs7PxBUsWCA5oexy/2E7kUGP5JTFWcjAJpaSY=
---

# MySQL 隔离环境离线增量同步系统 — 详细设计文档

> **版本**：v1.0  
> **日期**：2026-07-14  
> **状态**：已评审通过  
> **前置依赖**：PRD v1.0（已评审通过）

---

## 1. 文档目的

本文档定义智能体各模块的详细实现方案，包括 LangGraph 图编排设计、节点输入输出、配置文件 Schema、文件格式规范、异常处理策略。开发人员可直接据此编码实现。

---

## 2. 智能体整体架构

### 2.1 模块组成

```
┌──────────────────────────────────────────────────────┐
│                    CLI 入口 (main.py)                  │
│  参数：--config, --reset-time, --dry-run              │
└──────────────────────┬───────────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────────┐
│               LangGraph StateGraph                    │
│                                                       │
│  load_config → discover_tables → export_tables        │
│       → generate_md5 → generate_import_script         │
│       → generate_readme → generate_report             │
│       → package → update_timestamp → cleanup          │
│                                                       │
│  每个节点独立，按序执行；节点失败可跳过继续              │
└──────────────────────────────────────────────────────┘
```

### 2.2 全局状态对象

```python
# State Schema
class SyncState(TypedDict):
    # === 输入配置 ===
    config: dict                    # 完整配置字典

    # === 表发现结果 ===
    tables: list[str]               # ["mydb.orders", "mydb.customers", ...]
    skipped_tables: list[dict]      # [{"table": "mydb.logs", "reason": "无 update_time 字段"}]

    # === 导出结果 ===
    export_results: list[dict]      # [{"table": "...", "file": "...", "rows": 100, "status": "ok"}]
    last_sync_time: str             # "2026-07-14 10:00:00"
    current_sync_time: str          # "2026-07-14 15:00:00"

    # === 生成物 ===
    md5_file: str                   # file_md5.list 路径
    import_script: str              # import_data.sql 路径
    readme_file: str                # README_操作说明.md 路径
    report_file: str                # 导出报告路径
    package_file: str               # 压缩包路径

    # === 状态 ===
    errors: list[dict]              # [{"node": "export", "table": "...", "error": "..."}]
    warnings: list[str]             # ["表 xxx 本周期无增量数据"]
```

---

## 3. 节点详细设计

### 3.1 节点1：load_config（配置加载）

| 项目 | 内容 |
|---|---|
| **职责** | 读取配置文件，校验必填项，初始化目录结构 |
| **输入** | config_path（CLI 参数或默认路径） |
| **输出** | state.config 完整配置字典 |
| **异常** | 配置文件缺失/格式错误 → 终止，打印错误 |

**校验规则**：
- `[test_db]` 段必填：host, port, user, password, database
- `[export]` 段必填：time_field
- `[paths]` 段必填：export_dir, table_list

### 3.2 节点2：discover_tables（表发现）

| 项目 | 内容 |
|---|---|
| **职责** | 连接测试库，查询 information_schema，生成 table_list.conf |
| **输入** | state.config |
| **输出** | state.tables, state.skipped_tables |

**查询 SQL**：

```sql
SELECT TABLE_NAME
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = '{database}'
  AND TABLE_TYPE = 'BASE TABLE'
  AND TABLE_NAME NOT IN (SELECT TABLE_NAME FROM information_schema.VIEWS WHERE TABLE_SCHEMA = '{database}')
ORDER BY TABLE_NAME
```

然后逐表检查是否存在指定的 time_field：

```sql
SELECT COUNT(*) FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = '{database}'
  AND TABLE_NAME = '{table}'
  AND COLUMN_NAME = '{time_field}'
```

**逻辑**：
1. 如果 `table_list.conf` 已存在，直接读取，跳过发现
2. 否则连接测试库，执行上述 SQL
3. 有 time_field 的表 → `state.tables`
4. 无 time_field 的表 → `state.skipped_tables`（warning）
5. 写入 `table_list.conf`

### 3.3 节点3：export_tables（增量导出）

| 项目 | 内容 |
|---|---|
| **职责** | 逐表导出增量 TSV，记录结果 |
| **输入** | state.tables, state.config, last_sync_time |
| **输出** | state.export_results, state.current_sync_time, state.warnings |

**流程**：

```
1. 记录 current_sync_time = NOW()（测试库当前时间）
2. 读取 last_sync_time（若文件不存在，默认 "1970-01-01 00:00:00"）
3. FOR EACH table IN tables:
    a. 检查单表预估行数（EXPLAIN SELECT），超 max_rows_per_table → 跳过 + warning
    b. 执行导出 SQL → TSV 文件
    c. 统计行数
    d. 行数 = 0 → warning（空增量），继续
    e. 记录 export_results
4. 异常处理：单表失败 → 记录 error，继续下一表
```

**导出 SQL**：

```sql
SELECT * FROM {database}.{table}
WHERE {time_field} >= '{last_sync_time}'
  AND {time_field} < '{current_sync_time}'
```

**TSV 格式**：

| 属性 | 值 |
|---|---|
| 分隔符 | `\t` |
| 行终止符 | `\n` |
| NULL | `\N` |
| 转义 | `\` |
| 字符集 | utf8mb4 |
| 首行 | 无列名 |

**pymysql 导出实现**：

```python
import pymysql
import csv

conn = pymysql.connect(host=..., charset='utf8mb4')
cursor = conn.cursor()
cursor.execute(export_sql)

with open(output_path, 'w', newline='', encoding='utf-8') as f:
    writer = csv.writer(f, delimiter='\t', escapechar='\\',
                        lineterminator='\n', quoting=csv.QUOTE_NONE)
    while True:
        rows = cursor.fetchmany(batch_size)  # batch_size 默认 5000
        if not rows:
            break
        for row in rows:
            # 将 None 转换为 \N
            writer.writerow(['\\N' if v is None else v for v in row])
```

### 3.4 节点4：generate_md5（MD5 清单）

| 项目 | 内容 |
|---|---|
| **职责** | 对所有 TSV 文件生成 MD5 值 |
| **输入** | state.export_results |
| **输出** | state.md5_file |

**格式**（与 Linux `md5sum` 兼容）：

```
d41d8cd98f00b204e9800998ecf8427e  orders.tsv
098f6bcd4621d373cade4e832627b4f6  customers.tsv
```

### 3.5 节点5：generate_import_script（导入脚本）

| 项目 | 内容 |
|---|---|
| **职责** | 生成生产端可执行的 MySQL 导入 SQL |
| **输入** | state.export_results, state.config |
| **输出** | state.import_script |

**策略选择**：
- 单表行数 ≤ 1000：生成 `INSERT ... ON DUPLICATE KEY UPDATE` 逐行语句
- 单表行数 > 1000：生成 `LOAD DATA LOCAL INFILE` 语句（运维需调整路径）

**生成的 SQL 模板**：

```sql
-- ============================================================
-- 自动生成的导入脚本
-- 生成时间: 2026-07-14 15:00:00
-- 使用方式: mysql -u user -p < import_data.sql
-- 执行前请先根据实际路径修改 LOAD DATA 中的文件路径
-- ============================================================

USE mydb;

-- [表] orders (增量 320 行)
LOAD DATA LOCAL INFILE '/path/to/export/orders.tsv'
INTO TABLE orders
CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t'
ESCAPED BY '\\'
LINES TERMINATED BY '\n'
(col1, col2, col3, ...);

-- [表] customers (增量 15 行)
INSERT INTO customers (id, name, update_time) VALUES
(1, '张三', '2026-07-14 12:00:00'),
(2, '李四', '2026-07-14 13:30:00')
ON DUPLICATE KEY UPDATE
  name = VALUES(name),
  update_time = VALUES(update_time);
```

### 3.6 节点6：generate_readme（操作说明）

| 项目 | 内容 |
|---|---|
| **职责** | 生成运维人员操作手册 |
| **输入** | state.export_results, state.md5_file, state.import_script |
| **输出** | state.readme_file |

**模板结构**：

```markdown
# 数据同步操作说明

## 本次同步概览
- 同步时间窗口: 2026-06-01 10:00:00 ~ 2026-07-14 15:00:00
- 涉及表数: 12 张
- 总增量行数: 8,520 行
- 生成时间: 2026-07-14 15:05:00

## 文件清单
| 文件 | 说明 |
|------|------|
| file_md5.list | MD5 校验清单 |
| import_data.sql | 导入脚本 |
| *.tsv | 增量数据文件 |

## 操作步骤

### 第1步：校验文件完整性
\`\`\`bash
md5sum -c file_md5.list
\`\`\`
预期输出：所有文件显示 "OK"。如有 "FAILED"，请停止操作并联系开发人员。

### 第2步：备份生产库（强烈建议）
\`\`\`bash
mysqldump -u user -p mydb > backup_$(date +%Y%m%d).sql
\`\`\`

### 第3步：执行导入
\`\`\`bash
mysql -u user -p < import_data.sql
\`\`\`

### 第4步：验证（可选）
执行以下 SQL 确认导入结果：
\`\`\`sql
-- 检查各表行数是否与上述概览一致
SELECT 'orders' AS tbl, COUNT(*) FROM orders WHERE update_time >= '2026-06-01 10:00:00' AND update_time < '2026-07-14 15:00:00'
UNION ALL
SELECT 'customers', COUNT(*) FROM customers WHERE update_time >= '2026-06-01 10:00:00' AND update_time < '2026-07-14 15:00:00';
\`\`\`

## 回滚方案
如导入异常，使用第2步的备份文件恢复：
\`\`\`bash
mysql -u user -p mydb < backup_20260714.sql
\`\`\`

## 注意事项
- 导入期间生产库相关表可能短暂锁表，建议在低峰期操作
- 如遇主键冲突，脚本使用 ON DUPLICATE KEY UPDATE 自动覆盖
- 导入完成后请反馈结果给开发人员
```

### 3.7 节点7：generate_report（导出报告）

| 项目 | 内容 |
|---|---|
| **职责** | 生成开发人员侧导出明细报告 |
| **输入** | state |
| **输出** | state.report_file |

**模板结构**：

```markdown
# 增量数据导出报告

## 基本信息
- 导出时间: 2026-07-14 15:00:00
- 总耗时: 2 分 35 秒
- 时间窗口: 2026-06-01 10:00:00 → 2026-07-14 15:00:00

## 导出明细
| 表名 | 状态 | 增量行数 | 文件大小 | 备注 |
|------|------|---------|---------|------|
| mydb.orders | ✅ 成功 | 320 | 45 KB | |
| mydb.customers | ✅ 成功 | 15 | 2 KB | |
| mydb.logs | ⏭️ 跳过 | 0 | 1 KB | 本周期无增量数据 |
| mydb.big_table | ⚠️ 超限 | - | - | 增量 600 万行，超出阈值 500 万 |

## 统计
- 总表数: 12
- 成功: 10
- 跳过(空增量): 1
- 跳过(超限): 1
- 失败: 0
- 总行数: 8,520

## 警告
- mydb.logs: 本周期无增量数据
- mydb.big_table: 增量 6,000,000 行超出阈值，请分批处理

## 异常
（无）
```

### 3.8 节点8：package（打包）

| 项目 | 内容 |
|---|---|
| **职责** | 将所有产物打包为 tar.gz |
| **输入** | 导出目录路径 |
| **输出** | state.package_file |

**包内结构**：

```
sync_20260714_150500/
├── orders.tsv
├── customers.tsv
├── ...
├── file_md5.list
├── import_data.sql
├── README_操作说明.md
└── 导出报告_20260714_150500.md
```

### 3.9 节点9：update_timestamp（更新时间戳）

| 项目 | 内容 |
|---|---|
| **职责** | 将 current_sync_time 写入 last_sync_time.txt |
| **输入** | state.current_sync_time |
| **输出** | last_sync_time.txt 更新 |

**注意**：只有在 export_tables 节点全部成功时才更新。若有表导出失败，该表的下次导出仍从旧时间戳开始（需人工介入排查）。

### 3.10 节点10：cleanup（历史清理）

| 项目 | 内容 |
|---|---|
| **职责** | 清理超过保留期的历史导出目录 |
| **输入** | state.config.retention_days |
| **输出** | 删除过期目录 |

---

## 4. 配置文件 Schema

### 4.1 sync_config.ini

```ini
[test_db]
host = 192.168.1.100           # 测试库地址（必填）
port = 3306                     # 测试库端口（必填）
user = readonly_user            # 测试库账号（必填）
password = ******               # 测试库密码（必填）
database = mydb                 # 数据库名（必填）
charset = utf8mb4               # 字符集（默认 utf8mb4）
connect_timeout = 10            # 连接超时秒数（默认 10）

[export]
time_field = update_time        # 增量判定字段（必填）
batch_size = 5000               # 导出/导入批处理行数（默认 5000）
max_rows_per_table = 5000000    # 单表行数上限（默认 500 万）

[paths]
base_dir = ./sync_data          # 工作根目录（默认 ./sync_data）
                                 # 实际导出目录: {base_dir}/export_{timestamp}/
table_list = ./table_list.conf  # 表清单文件路径

[cleanup]
retention_days = 90             # 历史文件保留天数（默认 90）
enabled = true                  # 是否启用自动清理

[package]
format = tar.gz                 # 打包格式
```

### 4.2 table_list.conf

```text
# 业务表清单
# 每行一个完整表名（database.table）
# # 开头为注释
mydb.orders
mydb.order_items
mydb.customers
mydb.products
```

---

## 5. 目录结构

```
mysql-rsync-tools/
├── main.py                      # CLI 入口
├── sync_config.ini              # 配置文件
├── table_list.conf              # 表清单（可自动生成）
├── last_sync_time.txt           # 上次同步时间戳（自动维护）
├── requirements.txt             # Python 依赖
├── src/
│   ├── __init__.py
│   ├── state.py                 # State Schema 定义
│   ├── graph.py                 # LangGraph 图编排
│   ├── nodes/
│   │   ├── __init__.py
│   │   ├── load_config.py       # 节点1
│   │   ├── discover_tables.py   # 节点2
│   │   ├── export_tables.py     # 节点3
│   │   ├── generate_md5.py      # 节点4
│   │   ├── generate_import.py   # 节点5
│   │   ├── generate_readme.py   # 节点6
│   │   ├── generate_report.py   # 节点7
│   │   ├── package.py           # 节点8
│   │   ├── update_timestamp.py  # 节点9
│   │   └── cleanup.py           # 节点10
│   └── utils/
│       ├── __init__.py
│       ├── db.py                # 数据库连接工具
│       └── file_utils.py        # 文件操作工具
├── sync_data/                   # 运行时数据目录（自动创建）
│   └── export_20260714_150500/  # 按时间戳命名的导出目录
│       ├── orders.tsv
│       ├── customers.tsv
│       ├── file_md5.list
│       ├── import_data.sql
│       ├── README_操作说明.md
│       └── 导出报告_20260714_150500.md
└── tests/                       # 测试用例
    └── ...
```

---

## 6. CLI 接口设计

```bash
# 完整流程（默认）
python main.py

# 指定配置文件
python main.py --config /path/to/sync_config.ini

# 仅发现表（不导出）
python main.py --discover-only

# 仅导出（跳过表发现）
python main.py --export-only

# 重置时间戳（全量重新导出）
python main.py --reset-time

# 干跑（不实际导出，仅检查配置和表清单）
python main.py --dry-run
```

---

## 7. 异常处理策略

### 7.1 错误分级

| 级别 | 含义 | 处理方式 |
|---|---|---|
| FATAL | 配置错误、无法连接测试库 | 立即终止，打印错误 |
| ERROR | 单表导出失败 | 记录 error，继续下一表，不更新该表时间戳 |
| WARNING | 空增量、超限、无时间字段 | 记录 warning，继续执行 |

### 7.2 重试策略

| 场景 | 重试次数 | 间隔 |
|---|---|---|
| 测试库连接超时 | 3 | 5 秒 |
| 单表导出失败 | 3 | 2 秒 |

### 7.3 错误码

| 错误码 | 含义 |
|---|---|
| E001 | 配置文件缺失或格式错误 |
| E002 | 无法连接测试数据库 |
| E003 | 表清单为空 |
| E004 | 单表导出失败（超过重试次数） |
| E005 | 文件写入失败（磁盘满/权限不足） |
| W001 | 表无 time_field 字段 |
| W002 | 本周期无增量数据 |
| W003 | 增量超出单表上限 |

---

## 8. Python 依赖

```
# requirements.txt
langgraph>=0.2.0
pymysql>=1.1.0
python-dotenv>=1.0.0
```

> 注：v1.0 中 TSV 读写使用 Python 标准库 csv 模块，不依赖 pandas，减小打包体积。如需后续引入 pandas 做数据分析，可在配置文件中切换导出引擎。
*（内容由AI生成，仅供参考）*
