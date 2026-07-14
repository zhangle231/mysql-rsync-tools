---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: f4ff5be3e1f50ff475cd88e8c986c75f_f28291b47f4e11f1a322525400e6dd8f
    ReservedCode1: DwL0GVEJ/Q+GGTUGJtxceeflt+t+Iz7yswSLmZzCveV2rnhFq4VihDfqEALOGUB0iGE+2IgKK8+kiG5qG3MH7omQijg4mkSkGTFHB9xWDX9dYcLs2PCzEug69ILIhKiR8xsLkSNyZJwEEV61/YYjkRgQoHc5+lGFpi/HkuKUfhqJ0o8yAsMROw+SdDE=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: f4ff5be3e1f50ff475cd88e8c986c75f_f28291b47f4e11f1a322525400e6dd8f
    ReservedCode2: DwL0GVEJ/Q+GGTUGJtxceeflt+t+Iz7yswSLmZzCveV2rnhFq4VihDfqEALOGUB0iGE+2IgKK8+kiG5qG3MH7omQijg4mkSkGTFHB9xWDX9dYcLs2PCzEug69ILIhKiR8xsLkSNyZJwEEV61/YYjkRgQoHc5+lGFpi/HkuKUfhqJ0o8yAsMROw+SdDE=
---

# MySQL隔离环境离线增量同步系统设计文档

> **版本**：v1.1  
> **更新日期**：2026-07-14  
> **变更说明**：优化生产端导出方案（去除 FILE 权限依赖）、明确边界条件与竞态处理、规范化导出格式、补充大表/表结构/外键等约束说明、新增表清单独立配置与生产端脚本模板附录。

---

## 1. 文档概述

### 1.1 项目背景

生产MySQL与测试MySQL网络完全物理隔离，无任何直连、专线、网络互通能力，无法实现线上实时同步。业务数据同步周期不固定，为不定期触发（数周/数月一次），仅需同步增量数据，严格禁止全量数据同步，避免生产库压力及数据冗余问题。为满足安全规范，生产环境禁止部署任何自研程序、脚本及代理服务，仅允许使用MySQL及操作系统原生工具完成数据导出。最终通过离线文件中转+本地智能体自动化处理，实现安全、可控、可校验的增量数据同步闭环。

### 1.2 核心设计目标

- **零生产侵入**：生产环境仅使用原生命令，无自研代码、无Python环境、无常驻进程
- **纯增量同步**：基于 update_time 时间戳精准增量，底层杜绝全量扫描、全量导出
- **全流程自动化**：测试端实现文件校验、数据导入、一致性对账、过期清理、报告生成全自动化
- **故障隔离可控**：单表同步失败不影响整体流程，支持异常重试、差异溯源
- **可审计可追溯**：每次同步自动生成标准化报告，留存同步明细、校验结果、异常日志

### 1.3 适用场景

- 生产、测试数据库网络物理隔离，仅支持离线文件中转
- 低频不定期同步场景（数周/数月手动触发一次）
- 生产环境安全管控严格，禁止部署第三方自研程序
- 需严格区分增量数据、规避全量同步风险的MySQL业务库

---

## 2. 整体架构设计

### 2.1 环境拓扑

本系统采用三段式隔离架构，各环境职责明确、完全解耦，网络互不打通：

- **生产环境（Linux + MySQL）**：仅负责增量数据导出，无自研程序部署
- **中转介质**：人工U盘/压缩包离线传输文件，无网络交互
- **执行环境（本机Windows）**：部署LangGraph智能体，承担所有自动化逻辑
- **目标环境（Linux + 测试MySQL）**：仅接收Windows远程导入的增量数据，无代码部署

网络连通规则：仅Windows本机可访问测试Linux数据库，生产库与测试库、生产库与本机均无网络连通。

### 2.2 核心架构分工

| 环境 | 核心能力 | 技术依赖 | 是否有自研代码 |
|---|---|---|---|
| 生产Linux | 多表增量TSV导出、MD5生成、同步时间更新 | MySQL客户端、Shell管道重定向、md5sum | 无（仅系统原生命令） |
| Windows本机 | 文件校验、批量导入、数据对账、文件清理、报告生成、异常重试 | Python、LangGraph、pymysql、hashlib | 有（完整智能体程序） |
| 测试Linux | 接收增量数据入库 | MySQL服务 | 无 |

### 2.3 整体流程链路

生产端手动导出增量数据 → 人工离线文件中转 → Windows智能体自动校验文件完整性 → 远程导入测试MySQL → 全量数据一致性校验 → 自动清理过期文件 → 生成同步报告

---

## 3. 详细功能设计

### 3.1 生产端能力设计（Linux，零自研代码）

生产端全程使用操作系统及MySQL原生能力，无任何自定义业务代码，满足生产安全规范，支持**多业务表批量增量导出**，自动过滤系统表。

#### 3.1.1 核心规则

- **增量判定唯一依据**：update_time 时间戳
- **边界条件（重要）**：使用 `WHERE update_time >= '{last_sync_time}'`（含等于），确保不遗漏同秒数据。时间戳精度默认秒级；若业务表使用毫秒/微秒级 DATETIME，需在配置中声明精度
- **竞态处理（重要）**：导出前先记录当前时间戳 T（`SELECT NOW()`），执行 `WHERE update_time >= '{last_sync_time}' AND update_time < '{T}'` 导出，最后将 T 写入 last_sync_time.txt。避免导出期间新写入数据的 update_time 被遗漏
- **严格禁止全量导出**：所有导出SQL必须携带 update_time 筛选条件，无条件禁止执行
- **表过滤规则**：独立配置文件维护业务表清单（见 3.1.4），自动排除 mysql、information_schema、performance_schema、sys 等系统库/系统表
- **单表独立文件**：每张业务表生成独立 TSV 文件，避免多表数据混杂
- **导出方式**：通过 MySQL 客户端执行 SELECT 查询，Shell 管道重定向 stdout 输出为 TSV 文件。**不使用 `SELECT ... INTO OUTFILE`**，因此**不需要 FILE 全局权限**，仅需业务表 SELECT 权限即可

#### 3.1.2 导出文件格式规范（TSV）

| 项目 | 规范 |
|---|---|
| 字段分隔符 | Tab（`\t`） |
| 行终止符 | LF（`\n`） |
| NULL 值表示 | `\N`（MySQL 默认） |
| 特殊字符转义 | 反斜杠转义（`\`），由 mysql --raw 模式控制 |
| 字符集 | 导出时显式指定 `--default-character-set=utf8mb4` |
| 字段包围符 | 无（不包裹引号） |
| 首行 | 不含列名（仅数据行） |

导出命令示例：

```bash
mysql -u user -p -h localhost --default-character-set=utf8mb4 --batch --raw --skip-column-names \
  -e "SELECT * FROM db.table WHERE update_time >= '2025-01-01 00:00:00' AND update_time < '2026-01-01 00:00:00'" \
  > /path/to/export/table_name.tsv
```

Windows 端使用 pandas 读取 TSV 时对应配置：

```python
pd.read_csv(filepath, sep='\t', na_values=['\\N'], keep_default_na=False,
            escapechar='\\', encoding='utf-8', header=None)
```

#### 3.1.3 标准化操作流程

1. **记录导出截止时间戳**：`SELECT NOW()` 获取当前时间 T，作为本次导出的上界
2. **读取同步基准时间**：读取本地 last_sync_time.txt，获取上一次同步的截止时间戳，作为本次增量筛选起点
3. **批量多表增量导出**：通过 Bash 循环遍历业务表清单，执行 `mysql` 客户端查询并重定向到 TSV 文件，WHERE 条件为 `update_time >= '{last_sync_time}' AND update_time < '{T}'`
4. **生成文件校验清单**：通过系统 md5sum 命令批量生成所有 TSV 文件的 MD5 值，写入 file_md5.list
5. **更新同步时间戳**：将步骤 1 记录的 T 写入 last_sync_time.txt，作为下一次同步基准
6. **打包离线传输**：将所有 TSV 文件、MD5 清单、时间戳文件打包，人工拷贝至 Windows 本机

#### 3.1.4 业务表清单配置（独立文件）

生产端维护独立的业务表清单文件 `table_list.conf`，格式为每行一个完整表名（`库名.表名`），支持 `#` 开头注释行和空行：

```text
# 业务表清单 - 每行一个，格式：database.table
# 修改后保存即可，下次导出时生效
mydb.orders
mydb.order_items
mydb.customers
mydb.products
```

智能体端同步读取相同格式的配置文件，确保两端表清单一致。新增业务表仅需更新此文件，智能体无需改动代码。

#### 3.1.5 生产端MySQL最小权限

- 业务表 SELECT 查询权限
- **无 FILE、ALTER、DROP、INSERT、UPDATE 等高危权限**
- 无需 `INTO OUTFILE` 权限（采用管道重定向导出）

#### 3.1.6 已知限制：物理删除数据无法同步

本方案仅基于 update_time 做增量，生产环境已物理删除的行不会出现在导出结果中，因此测试环境可能残留生产已删除的僵尸数据。

- **当前评估**：暂不影响业务，v1.1 不做处理
- **后续规划**：若未来需要支持删除同步，将纳入版本规划（可选方案：软删除字段 is_deleted、或测试端周期全量对账清理）

### 3.2 Windows智能体核心能力设计（LangGraph架构）

智能体采用模块化图编排架构，无任何大模型依赖，纯规则驱动，具备全局状态记忆、分支决策、异常重试、故障隔离能力，所有自动化能力集中在本机执行，不占用服务器资源。

#### 3.2.1 核心模块拆分

- **配置解析模块**：读取本地配置文件（含表清单、大表行数阈值、过期清理天数、重试次数、测试库连接信息等）
- **文件校验模块**：解析 Linux 生成的 MD5 清单，比对本地 TSV 文件完整性，文件损坏直接拦截导入流程
- **表结构校验模块**：导入前逐表比对测试库与 TSV 文件的字段数量与名称，不匹配时告警并跳过该表，写入报告
- **增量导入模块**：分块读取 TSV 文件，远程写入 Linux 测试 MySQL，主键冲突自动覆盖更新（使用 `INSERT ... ON DUPLICATE KEY UPDATE`），支持多级重试
- **数据校验模块**：逐表比对增量行数、update_time 区间、最大时间戳，精准识别数据差异
- **文件管理模块**：自动扫描本地目录，清理过期历史文件，避免磁盘堆积
- **报告生成模块**：自动生成标准化 Markdown 同步报告，汇总各表同步结果、异常信息、校验明细

#### 3.2.2 关键特性

- **多表批量处理**：自动扫描目录下所有增量 TSV，逐表独立处理，单表失败隔离，不影响其他表同步
- **断点续跑基础能力**：全局状态记忆，记录已处理表、异常表，避免重复同步
- **全链路重试机制**：文件读取、数据库连接、数据导入失败自动重试，达到重试上限后标记异常
- **跨平台兼容**：自动适配 Linux 导出文件格式、Windows 本地路径、远程 Linux 数据库编码
- **空增量表处理**：识别空增量 TSV 文件（仅含表头或空文件），自动跳过导入，不报错、不阻塞流程，并在报告中记录"该表本周期无增量数据"
- **大表阈值保护**：配置文件可设置单表行数上限（默认 500 万行），超过阈值时跳过该表导入，并在报告中提示"该表增量数据量过大（xxx 行），超出当前版本支持上限，请等待后续版本支持大表分批导入"
- **表结构最小化校验**：导入前检查测试库表字段数量与名称是否与 TSV 列一致，不一致时告警并跳过，避免字段缺失/错位导致数据污染
- **连接池管理**：使用 DBUtils.PooledDB 或 pymysql 连接池，配置连接超时、空闲回收、自动重连，防止长连接被 MySQL wait_timeout 断开

#### 3.2.3 配置文件规范

```ini
# sync_config.ini

[database]
host = 192.168.1.100
port = 3306
user = sync_user
password = ******
database = mydb
charset = utf8mb4
pool_size = 5
connect_timeout = 10
read_timeout = 30

[sync]
# 单表最大行数阈值，超过则跳过并提示
max_rows_per_table = 5000000
# 导入失败最大重试次数
max_retry = 3
# 历史文件保留天数
retention_days = 90

[paths]
sync_csv = ./sync_csv
sync_state = ./sync_state
sync_report = ./sync_report
table_list = ./table_list.conf
```

#### 3.2.4 导入策略

- 使用 `INSERT INTO table (...) VALUES (...), (...), ... ON DUPLICATE KEY UPDATE col1=VALUES(col1), ...`
- 批量提交，每批默认 5000 行，可通过配置调整
- 不使用 `REPLACE INTO`（DELETE + INSERT），避免触发外键级联删除和自增 ID 空洞

### 3.3 测试端能力设计（Linux MySQL）

- 仅开放远程访问权限至 Windows 本机，禁止其他网段访问
- 数据库账号最小权限：SELECT、INSERT、UPDATE（用于 ON DUPLICATE KEY UPDATE），满足导入及校验需求
- 无需部署任何程序、脚本，被动接收增量数据
- MySQL wait_timeout 建议设置为 >= 600 秒，与连接池 keepalive 配合

---

## 4. 环境部署与依赖规范

### 4.1 生产Linux环境

- **系统依赖**：Bash、md5sum、MySQL 客户端（系统自带或通过包管理器安装，无需额外依赖）
- **数据规范**：所有业务表必须包含 update_time 字段，字符集统一 utf8mb4
- **约束**：禁止全量导出、禁止无时间条件查询大表、禁止使用 `INTO OUTFILE`

### 4.2 Windows本机执行环境

#### 4.2.1 基础环境

- Python 版本：3.9~3.12（3.12 已实测可用）
- 运行方式：虚拟环境隔离，避免依赖冲突
- 网络要求：可正常访问测试 Linux MySQL 端口（默认 3306）

#### 4.2.2 核心依赖包

```
langgraph
pymysql
pandas
python-dotenv
DBUtils
```

安装命令（使用清华镜像源）：

```bash
pip install langgraph pymysql pandas python-dotenv DBUtils -i https://pypi.tuna.tsinghua.edu.cn/simple
```

#### 4.2.3 本地目录规范

| 目录 | 用途 |
|---|---|
| ./sync_csv | 存放离线拷贝的增量 TSV 文件、MD5 清单、时间戳文件 |
| ./sync_state | 存放智能体运行状态、临时缓存数据 |
| ./sync_report | 自动生成的同步报告归档目录 |
| ./table_list.conf | 业务表清单配置文件 |

### 4.3 测试Linux数据库环境

- MySQL 字符集：utf8mb4，与生产端统一
- 表结构：与生产业务表结构一致，主键唯一
- 访问策略：仅放行本机 Windows IP 远程连接
- 外键约束：建议测试库关闭外键约束或确保导入顺序符合依赖关系；若存在外键，需在配置中声明，智能体按依赖顺序导入

---

## 5. 数据校验与容错机制

### 5.1 双层校验机制

- **文件层校验**：MD5 哈希比对，杜绝文件传输损坏、篡改问题
- **数据层校验**：逐表比对增量总行数、最大 update_time、数据时间区间，确保生产与测试增量数据完全一致

### 5.2 容错与异常处理

- **单表故障隔离**：单表导入失败、数据异常仅标记该表，其余表正常同步执行
- **多级自动重试**：数据库连接超时、文件读写失败、导入失败自动重试，可配置重试次数
- **过期文件自动清理**：每次启动任务自动扫描本地文件，删除超期历史数据，释放磁盘空间
- **异常全量记录**：所有失败、重试、差异数据、空增量、大表超限、表结构不匹配等全部写入最终报告，方便人工排查修复

---

## 6. 输出产物规范

每次手动触发同步任务后，自动输出标准化产物，实现全程可审计：

- 各业务表增量 TSV 原始数据文件
- 文件 MD5 校验清单（file_md5.list）
- 最新同步时间戳文件（last_sync_time.txt）
- Markdown 格式同步报告，包含以下内容：
  - 任务执行时间、耗时
  - 同步表清单及各表状态（成功/跳过/失败/空增量/超限）
  - 各表增量行数、文件大小
  - 校验结果（行数比对、时间区间比对）
  - 空增量表列表（标注"本周期无增量数据"）
  - 大表超限告警列表
  - 表结构不匹配告警列表
  - 异常明细与重试记录

---

## 7. 核心优势总结

1. **生产绝对安全**：零自研代码、零额外进程、零 FILE 权限，完全依托 Shell 管道原生能力，无安全风险
2. **严格增量可控**：基于时间戳精准同步，从架构层面杜绝全量数据同步风险；明确的边界条件与竞态处理确保数据不遗漏
3. **跨环境完美适配**：适配生产 Linux、测试 Linux、执行 Windows 三段异构环境
4. **自动化程度高**：仅需人工导出+中转，其余校验、导入、对账、清理、报告全自动化
5. **可追溯可运维**：标准化报告+异常记录，问题定位简单，运维成本极低
6. **扩展性强**：新增业务表仅需更新 table_list.conf，智能体无需改代码，自动适配处理

---

## 8. 约束与注意事项

### 8.1 必须满足的前置条件

- 所有业务表必须存在 update_time 字段，无该字段的表无法实现增量同步
- 生产端导出必须严格携带时间条件，禁止无条件全表导出
- 离线中转文件必须完整拷贝，MD5 校验不通过禁止执行导入操作
- 测试库表结构需与生产库保持一致，字段数量或名称不匹配将跳过该表
- 本机 Windows 需保持网络稳定，避免远程连接测试库超时中断任务

### 8.2 已知功能限制

| 限制项 | 说明 | 状态 |
|---|---|---|
| 物理删除同步 | 生产物理删除的行测试库无法感知，测试库可能残留僵尸数据 | v1.1 暂不支持，评估暂无影响 |
| 大表增量 | 单表增量超过 500 万行（可配置）时自动跳过 | v1.1 加阈值保护，后续版本支持分批导入 |
| 表结构变更 | 仅做字段名/数量的最小化校验，不处理类型变更、默认值变更等 | v1.1 仅告警跳过，不做自动适配 |
| 外键约束 | 若测试库存在外键，需确保导入顺序符合依赖或关闭外键检查 | 需人工保障 |
| 触发器 | ON DUPLICATE KEY UPDATE 会触发表上的 AFTER UPDATE 触发器 | 若存在触发器需评估影响 |
| 跨表一致性 | 多表独立导出，无法保证跨表事务一致性 | 架构层面限制 |

---

## 附录A：生产端标准化脚本模板

以下为生产端操作人员执行增量导出的标准化 Bash 脚本模板，保存在生产服务器指定目录，每次同步时手动执行。

```bash
#!/bin/bash
# ============================================================
# MySQL 增量数据导出脚本 (v1.1)
# 用途：从生产 MySQL 导出指定业务表的增量 TSV 数据
# 使用：bash export_incremental.sh
# ============================================================

set -euo pipefail

# ==================== 配置区（按实际环境修改）====================
MYSQL_HOST="localhost"
MYSQL_PORT="3306"
MYSQL_USER="readonly_user"
MYSQL_PASS="your_password"
MYSQL_DB="mydb"
EXPORT_DIR="/data/sync_export/$(date +%Y%m%d_%H%M%S)"
TABLE_LIST="./table_list.conf"
LAST_SYNC_FILE="./last_sync_time.txt"
CHARACTER_SET="utf8mb4"

# ==================== 初始化 ====================
mkdir -p "$EXPORT_DIR"
echo "[INFO] 导出目录: $EXPORT_DIR"

# ==================== 步骤1：记录截止时间戳 ====================
CUTOFF_TIME=$(mysql -u "$MYSQL_USER" -p"$MYSQL_PASS" -h "$MYSQL_HOST" -P "$MYSQL_PORT" \
    --default-character-set="$CHARACTER_SET" --batch --skip-column-names \
    -e "SELECT NOW()")
echo "[INFO] 本次导出截止时间: $CUTOFF_TIME"

# ==================== 步骤2：读取上次同步基准时间 ====================
if [ -f "$LAST_SYNC_FILE" ]; then
    LAST_SYNC_TIME=$(cat "$LAST_SYNC_FILE" | tr -d '[:space:]')
    echo "[INFO] 上次同步截止时间: $LAST_SYNC_TIME"
else
    # 首次同步：使用一个足够早的时间
    LAST_SYNC_TIME="1970-01-01 00:00:00"
    echo "[WARN] 未找到 last_sync_time.txt，使用默认起始时间: $LAST_SYNC_TIME"
fi

# ==================== 步骤3：批量导出 ====================
EXPORT_COUNT=0
while IFS= read -r line || [ -n "$line" ]; do
    # 跳过注释行和空行
    [[ "$line" =~ ^[[:space:]]*# ]] && continue
    [[ -z "${line// }" ]] && continue

    TABLE_FULL="$line"
    TABLE_NAME=$(echo "$TABLE_FULL" | sed 's/.*\.//')
    OUTPUT_FILE="$EXPORT_DIR/${TABLE_NAME}.tsv"

    echo "[INFO] 导出 $TABLE_FULL -> $OUTPUT_FILE"

    mysql -u "$MYSQL_USER" -p"$MYSQL_PASS" -h "$MYSQL_HOST" -P "$MYSQL_PORT" \
        --default-character-set="$CHARACTER_SET" --batch --raw --skip-column-names \
        -e "SELECT * FROM $TABLE_FULL WHERE update_time >= '$LAST_SYNC_TIME' AND update_time < '$CUTOFF_TIME'" \
        > "$OUTPUT_FILE"

    ROW_COUNT=$(wc -l < "$OUTPUT_FILE")
    echo "[INFO] $TABLE_FULL 导出完成，行数: $ROW_COUNT"
    EXPORT_COUNT=$((EXPORT_COUNT + 1))
done < "$TABLE_LIST"

echo "[INFO] 共导出 $EXPORT_COUNT 张表"

# ==================== 步骤4：生成 MD5 校验清单 ====================
MD5_FILE="$EXPORT_DIR/file_md5.list"
cd "$EXPORT_DIR"
md5sum *.tsv > "$MD5_FILE"
echo "[INFO] MD5 校验清单已生成: $MD5_FILE"

# ==================== 步骤5：更新同步时间戳 ====================
echo "$CUTOFF_TIME" > "$LAST_SYNC_FILE"
echo "[INFO] 同步时间戳已更新: $CUTOFF_TIME (写入 $LAST_SYNC_FILE)"

# ==================== 步骤6：打包 ====================
PACKAGE_NAME="sync_$(date +%Y%m%d_%H%M%S).tar.gz"
cd "$(dirname "$EXPORT_DIR")"
tar -czf "$PACKAGE_NAME" "$(basename "$EXPORT_DIR")"
echo "[INFO] 打包完成: $(dirname "$EXPORT_DIR")/$PACKAGE_NAME"
echo "[INFO] 请将此压缩包拷贝至 Windows 本机的 ./sync_csv 目录解压后执行智能体同步"
```

---

## 附录B：版本历史

| 版本 | 日期 | 变更内容 |
|---|---|---|
| v1.0 | - | 初始版本 |
| v1.1 | 2026-07-14 | 生产端导出方案从 INTO OUTFILE 改为 Shell 管道重定向（去除 FILE 权限依赖）；明确 update_time 边界条件（>=）与竞态处理（预记截止时间）；规范化 TSV 导出格式；新增表结构最小化校验；新增单表行数阈值保护；新增空增量表报告记录；新增连接池管理；新增独立表清单配置文件；补充外键/触发器/物理删除等已知限制说明；新增附录A生产端脚本模板 |
*（内容由AI生成，仅供参考）*
