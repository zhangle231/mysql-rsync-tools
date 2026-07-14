# MySQL 隔离环境离线增量同步系统

将测试环境 MySQL 的增量数据导出为离线文件包，供运维人员手动导入到生产环境。

## 架构

```
测试 MySQL → 智能体导出 → TSV + MD5 + import.sql + README → 运维手动导入生产
```

智能体仅连接测试库，不接触生产环境。

## 快速开始

### 1. 配置

```bash
cp sync_config.ini.example sync_config.ini
# 编辑 sync_config.ini，填写测试数据库连接信息
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 运行

```bash
# 完整流程（发现表 → 导出 → 打包）
python main.py

# 仅初始化（生成 table_list.conf）
python main.py --init

# 指定配置文件
python main.py -c /path/to/sync_config.ini
```

## 产出物

每次运行在 `sync_data/export_YYYYMMDD_HHMMSS/` 目录生成：

| 文件 | 用途 |
|------|------|
| `*.tsv` | 增量数据文件 |
| `file_md5.list` | MD5 校验清单 |
| `import_data.sql` | 导入脚本（INSERT / LOAD DATA） |
| `README_操作说明.md` | 运维操作手册 |
| `export_report.json` | 导出报告 |

自动打包为 `export_*.tar.gz`。

## 工作流

```
load_config → discover_tables → export_tables → generate_md5
                                                    ↓
                                            generate_import_script
                                                    ↓
                                            generate_readme
                                                    ↓
                                            generate_report → package → update_timestamp → cleanup
```

## 项目结构

```
├── main.py                 # CLI 入口
├── sync_config.ini.example # 配置文件模板
├── requirements.txt        # 依赖清单
├── src/
│   ├── state.py            # 全局状态 Schema
│   ├── graph.py            # LangGraph 工作流编排
│   ├── nodes/              # 10 个处理节点
│   └── utils/              # 工具模块
└── tests/                  # 单元测试
```
