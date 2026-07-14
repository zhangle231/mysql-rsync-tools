---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: f4ff5be3e1f50ff475cd88e8c986c75f_1db08ec57f6111f19adb525400826444
    ReservedCode1: sgz6iUo+hF1RLRYVvusJcvFxyf//L1YzT22UcCn9mTVoQ17drReWHGJibYkkH0dVsUBat4W0tVJ/ht4Baf9bd8Mvqx582r4NE7Ux/oOzSBqQ2SsDKWSHSwikaZRmog+zFBfeLUUSyEeXCbLGzx7OzTqGLVdrKceM9nIXziI5UpYiZY6zi5xkEISqaWs=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: f4ff5be3e1f50ff475cd88e8c986c75f_1db08ec57f6111f19adb525400826444
    ReservedCode2: sgz6iUo+hF1RLRYVvusJcvFxyf//L1YzT22UcCn9mTVoQ17drReWHGJibYkkH0dVsUBat4W0tVJ/ht4Baf9bd8Mvqx582r4NE7Ux/oOzSBqQ2SsDKWSHSwikaZRmog+zFBfeLUUSyEeXCbLGzx7OzTqGLVdrKceM9nIXziI5UpYiZY6zi5xkEISqaWs=
---



# MySQL 隔离环境离线增量同步系统 — 测试方案

> **版本**：v1.0  
> **日期**：2026-07-14  
> **状态**：已评审通过  
> **前置依赖**：PRD v1.0（已评审通过）、详细设计 v1.0（已评审通过）

---

## 1. 测试环境

### 1.1 环境要求

| 组件 | 用途 | 说明 |
|---|---|---|
| Windows 本机 | 运行智能体 | Python 3.9+，安装依赖 |
| 测试 MySQL（Linux） | 数据源 | 需建专用测试库，与真实测试库隔离 |
| 模拟生产 MySQL | 验证导入脚本 | 可与测试 MySQL 同一机器，不同库，模拟生产端运维操作 |

### 1.2 测试数据库初始化

在测试 MySQL 上创建专用测试库 `sync_test`，包含以下表：

| 表名 | 用途 | 行数（初始） |
|---|---|---|
| orders | 正常增量场景 | 100 |
| customers | 少量增量场景 | 20 |
| products | 无增量场景 | 50 |
| no_time_table | 无 time_field 字段 | 10 |
| big_table | 超限场景 | 初始 10 行，增量插入超过阈值即可 |

### 1.3 建表脚本

```sql
CREATE DATABASE IF NOT EXISTS sync_test CHARACTER SET utf8mb4;
USE sync_test;

-- 正常业务表（有 update_time）
CREATE TABLE orders (
    id INT PRIMARY KEY AUTO_INCREMENT,
    order_no VARCHAR(32) NOT NULL,
    amount DECIMAL(10,2),
    status TINYINT DEFAULT 1,
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_update_time (update_time)
) ENGINE=InnoDB;

CREATE TABLE customers (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(64) NOT NULL,
    phone VARCHAR(20),
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_update_time (update_time)
) ENGINE=InnoDB;

CREATE TABLE products (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(128) NOT NULL,
    price DECIMAL(10,2),
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_update_time (update_time)
) ENGINE=InnoDB;

-- 无时间字段的表（应被排除）
CREATE TABLE no_time_table (
    id INT PRIMARY KEY AUTO_INCREMENT,
    data VARCHAR(255)
) ENGINE=InnoDB;

-- 大表（超限场景，行数在测试中插入）
CREATE TABLE big_table (
    id INT PRIMARY KEY AUTO_INCREMENT,
    data VARCHAR(255),
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_update_time (update_time)
) ENGINE=InnoDB;
```

---

## 2. 测试用例

### 2.1 正常流程测试

#### TC01：完整首次同步流程

| 项目 | 内容 |
|---|---|
| **前置条件** | 测试库初始数据已就绪，last_sync_time.txt 不存在 |
| **步骤** | 1. 执行 `python main.py`（配置指向 sync_test 库） |
| **预期结果** | ① table_list.conf 自动生成，包含 orders/customers/products/big_table，不包含 no_time_table<br>② 所有表增量数据导出为 TSV<br>③ file_md5.list 生成<br>④ import_data.sql 生成<br>⑤ README_操作说明.md 生成<br>⑥ 导出报告生成<br>⑦ 打包为 tar.gz<br>⑧ last_sync_time.txt 写入当前时间 |
| **验证** | 解压 tar.gz，在模拟生产库执行 `mysql < import_data.sql`，确认数据正确导入 |

#### TC02：第二次增量同步（仅新数据）

| 项目 | 内容 |
|---|---|
| **前置条件** | TC01 已执行，last_sync_time.txt 存在 |
| **步骤** | 1. 向 orders 插入 10 条新数据（update_time = NOW()）<br>2. 向 customers 插入 3 条新数据<br>3. 执行 `python main.py` |
| **预期结果** | ① orders.tsv 含 10 行<br>② customers.tsv 含 3 行<br>③ products.tsv 空文件（空增量）<br>④ 报告标注 products 为"本周期无增量数据" |
| **验证** | 导入后 orders 新增 10 行，customers 新增 3 行，products 不变 |

#### TC03：主键冲突覆盖更新

| 项目 | 内容 |
|---|---|
| **前置条件** | TC01 已执行 |
| **步骤** | 1. 修改 orders 表中 id=1 的记录（修改 amount，update_time 自动更新）<br>2. 执行 `python main.py`<br>3. 在模拟生产库执行导入 |
| **预期结果** | ① orders.tsv 含 id=1 的修改后数据<br>② 导入后 id=1 的记录 amount 已更新 |
| **验证** | 查询生产库 orders WHERE id=1，确认 amount 为新值 |

### 2.2 异常场景测试

#### TC04：单表导出失败不影响其余表

| 项目 | 内容 |
|---|---|
| **前置条件** | 正常配置 |
| **步骤** | 1. 模拟 orders 表导出失败（如临时撤消 SELECT 权限）<br>2. 执行 `python main.py` |
| **预期结果** | ① orders 标记为失败，其余表正常导出<br>② 报告记录 orders 失败原因<br>③ 其余表 TSV 和导入脚本正常生成 |

#### TC05：测试库连接失败

| 项目 | 内容 |
|---|---|
| **前置条件** | 配置错误的 host 或关闭测试 MySQL |
| **步骤** | 执行 `python main.py` |
| **预期结果** | FATAL 级别错误，程序终止，提示连接失败 |

#### TC06：表结构字段不匹配

| 项目 | 内容 |
|---|---|
| **前置条件** | 模拟生产库 customers 表缺少 phone 字段 |
| **步骤** | 在模拟生产库执行导入 |
| **预期结果** | 导入 customers 时报错，运维人员根据操作说明排查 |

#### TC07：MD5 校验失败

| 项目 | 内容 |
|---|---|
| **前置条件** | TC01 已执行 |
| **步骤** | 1. 手动修改 orders.tsv 文件内容<br>2. 运维人员执行 `md5sum -c file_md5.list` |
| **预期结果** | orders.tsv 显示 FAILED |

### 2.3 边界条件测试

#### TC08：空增量表处理

| 项目 | 内容 |
|---|---|
| **前置条件** | 上一次同步已覆盖所有数据 |
| **步骤** | 不修改任何数据，直接执行 `python main.py` |
| **预期结果** | ① 所有表导出空 TSV 文件<br>② 报告标注"本周期无增量数据"<br>③ 不生成 INSERT 语句（仅生成 LOAD DATA 占位）<br>④ 时间戳仍更新 |

#### TC09：超限表处理

| 项目 | 内容 |
|---|---|
| **前置条件** | 临时修改 sync_config.ini 中 max_rows_per_table = 5；向 big_table 插入 10 行增量数据 |
| **步骤** | 执行 `python main.py` |
| **预期结果** | ① big_table 跳过，其余表正常导出<br>② 报告标注 big_table "增量 10 行超出阈值 5"<br>③ warning W003 记录 |
| **测试后** | 恢复 max_rows_per_table 为默认值 |

#### TC10：最后一条数据时间戳边界

| 项目 | 内容 |
|---|---|
| **前置条件** | 上次同步后 last_sync_time = '2026-07-14 10:00:00' |
| **步骤** | 1. 插入一条 update_time 恰好 = '2026-07-14 10:00:00' 的记录<br>2. 执行 `python main.py`<br>3. 再执行一次（无新数据） |
| **预期结果** | ① 第一次导出包含该条记录（>= 条件）<br>② 第二次导出不包含（时间戳已推进） |

#### TC11：特殊字符数据

| 项目 | 内容 |
|---|---|
| **前置条件** | 正常配置 |
| **步骤** | 1. 向 orders 插入含特殊字符的数据：Tab `\t`、换行 `\n`、反斜杠 `\`、NULL 值<br>2. 执行导出 → 导入 |
| **预期结果** | ① TSV 中 Tab/换行被正确转义<br>② NULL 显示为 `\N`<br>③ 导入后数据与原始完全一致 |

#### TC12：reset-time 全量导出

| 项目 | 内容 |
|---|---|
| **前置条件** | 已有增量同步历史 |
| **步骤** | 执行 `python main.py --reset-time` |
| **预期结果** | ① last_sync_time 重置为 "1970-01-01 00:00:00"<br>② 导出所有表的全部数据 |

#### TC13：discover-only 仅发现表

| 项目 | 内容 |
|---|---|
| **前置条件** | table_list.conf 不存在 |
| **步骤** | 执行 `python main.py --discover-only` |
| **预期结果** | ① 生成 table_list.conf<br>② 不执行导出<br>③ 程序正常退出 |

#### TC14：dry-run 干跑

| 项目 | 内容 |
|---|---|
| **前置条件** | 正常配置 |
| **步骤** | 执行 `python main.py --dry-run` |
| **预期结果** | ① 打印配置校验结果<br>② 打印表清单<br>③ 不执行实际导出 |

---

## 3. 数据构造脚本

```python
# tests/seed_data.py
# 用于快速构造测试数据

import pymysql
from datetime import datetime, timedelta

CONFIG = {
    'host': '192.168.1.100',
    'user': 'test_user',
    'password': 'test_pass',
    'database': 'sync_test',
    'charset': 'utf8mb4'
}

def seed_orders(conn, count=100):
    """插入初始订单数据"""
    now = datetime.now()
    with conn.cursor() as cur:
        for i in range(1, count + 1):
            t = now - timedelta(days=i % 30 + 1)  # 分布在过去30天内
            cur.execute(
                "INSERT INTO orders (order_no, amount, status, update_time) "
                "VALUES (%s, %s, %s, %s)",
                (f'ORD{i:06d}', 100.0 + i, 1, t)
            )
    conn.commit()

def add_incremental_orders(conn, count=10):
    """插入增量订单（模拟新数据）"""
    with conn.cursor() as cur:
        for i in range(1, count + 1):
            cur.execute(
                "INSERT INTO orders (order_no, amount, status, update_time) "
                "VALUES (%s, %s, %s, NOW())",
                (f'NEW{i:06d}', 200.0 + i, 1)
            )
    conn.commit()

def update_existing_order(conn, order_id, new_amount):
    """更新已有订单（模拟主键冲突覆盖）"""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE orders SET amount = %s, update_time = NOW() WHERE id = %s",
            (new_amount, order_id)
        )
    conn.commit()

def seed_special_chars(conn):
    """插入含特殊字符的数据"""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO orders (order_no, amount, status, update_time) "
            "VALUES (%s, %s, %s, NOW())",
            ("SP\tTAB\nNEWLINE\\SLASH", 999.99, 1)
        )
    conn.commit()

def seed_null_value(conn):
    """插入含 NULL 值的数据"""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO customers (name, phone, update_time) "
            "VALUES (%s, %s, NOW())",
            ("Null Customer", None)
        )
    conn.commit()

if __name__ == '__main__':
    conn = pymysql.connect(**CONFIG)
    try:
        seed_orders(conn, 100)
        seed_customers(conn, 20)
        seed_products(conn, 50)
        print("初始数据插入完成")
    finally:
        conn.close()
```

---

## 4. 验收 Checklist

### 4.1 功能验收

- [ ] TC01：首次完整同步，全流程通过
- [ ] TC02：增量同步仅导出新数据
- [ ] TC03：主键冲突正确覆盖更新
- [ ] TC04：单表失败不影响其余表
- [ ] TC05：连接失败正确处理
- [ ] TC06：表结构不匹配时导入报错可识别
- [ ] TC07：MD5 校验可检测文件篡改
- [ ] TC08：空增量正确处理
- [ ] TC09：超限表正确处理
- [ ] TC10：时间戳边界无遗漏无重复
- [ ] TC11：特殊字符数据正确导出导入
- [ ] TC12：reset-time 全量导出正常
- [ ] TC13：discover-only 仅发现表
- [ ] TC14：dry-run 干跑正常

### 4.2 非功能验收

- [ ] 100 表 × 1 万行增量，导出阶段 ≤ 5 分钟
- [ ] 单表导出失败后其余表不受影响
- [ ] 导出报告包含所有必要信息
- [ ] 操作说明文档运维人员可独立执行
- [ ] 历史文件过期自动清理

---

## 5. 测试执行顺序

```
第1轮：基础功能
  TC13 → TC01 → TC02 → TC03 → TC08

第2轮：异常场景
  TC04 → TC05 → TC06 → TC07

第3轮：边界条件
  TC10 → TC11 → TC09 → TC12 → TC14
```
*（内容由AI生成，仅供参考）*
*（内容由AI生成，仅供参考）*
