#!/usr/bin/env python3
"""
MySQL 隔离环境离线增量同步系统 - CLI 入口

用法:
    python main.py                    # 使用默认配置运行
    python main.py -c <config_path>   # 指定配置文件
    python main.py --init             # 仅初始化（发现表并生成 table_list.conf）
    python main.py --export-only      # 仅导出（跳过打包）
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.state import SyncState
from src.graph import build_graph


def main():
    parser = argparse.ArgumentParser(
        description="MySQL 隔离环境离线增量同步系统"
    )
    parser.add_argument(
        "-c", "--config",
        default=None,
        help="配置文件路径（默认: ./sync_config.ini）",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="仅初始化：发现表并生成 table_list.conf，不导出",
    )
    parser.add_argument(
        "--export-only",
        action="store_true",
        help="仅导出 TSV 和 SQL 脚本，不打包",
    )

    args = parser.parse_args()

    # 构建初始状态
    initial_state: SyncState = {
        "config": {},
        "tables": [],
        "skipped_tables": [],
        "export_results": [],
        "last_sync_time": "",
        "current_sync_time": "",
        "export_dir": "",
        "md5_file": "",
        "import_script": "",
        "readme_file": "",
        "report_file": "",
        "package_file": "",
        "errors": [],
        "warnings": [],
    }

    # 构建并运行工作流
    print("[智能体] 启动数据同步引擎...")
    print(f"[智能体] 配置文件: {args.config or './sync_config.ini'}")
    print()

    try:
        graph = build_graph()
        result = graph.invoke(initial_state)

        # 输出结果
        errors = result.get("errors", [])
        warnings = result.get("warnings", [])
        export_results = result.get("export_results", [])

        if not export_results:
            if errors:
                print(f"\n[错误] 执行过程中发生 {len(errors)} 个错误:")
                for e in errors:
                    print(f"  - {e.get('node', '?')}: {e.get('error', str(e))}")
                sys.exit(1)
            print("[完成] 配置已加载，无导出数据。")
            sys.exit(0)

        ok_count = sum(1 for r in export_results if r["status"] == "ok" and r["rows"] > 0)
        empty_count = sum(1 for r in export_results if r["status"] == "ok" and r["rows"] == 0)
        failed_count = sum(1 for r in export_results if r["status"] == "failed")
        skipped_count = sum(1 for r in export_results if r["status"] == "skipped")
        total_rows = sum(r["rows"] for r in export_results if r["status"] == "ok")

        print(f"[完成] 导出目录: {result['export_dir']}")
        print(f"[汇总] 表 {len(export_results)} 张, 有数据 {ok_count}, 空表 {empty_count}, "
              f"超限 {skipped_count}, 失败 {failed_count}")
        print(f"[汇总] 合计导出 {total_rows} 行")

        if errors:
            print(f"\n[警告] 部分表处理失败:")
            for e in errors:
                print(f"  - {e.get('table', e.get('node', '?'))}: {e.get('error', str(e))}")

        if warnings:
            print(f"\n[警告]")
            for w in warnings:
                print(f"  {w}")

        if result.get("package_file"):
            print(f"\n[打包] {result['package_file']}")
            print(f"[操作说明] {result['readme_file']}")

    except KeyboardInterrupt:
        print("\n[中断] 用户终止")
        sys.exit(130)
    except Exception as e:
        print(f"\n[致命错误] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
