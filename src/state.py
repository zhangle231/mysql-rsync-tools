"""全局状态对象定义"""

from typing import TypedDict


class SyncState(TypedDict):
    """LangGraph 全局状态 Schema"""

    # === 输入配置 ===
    config: dict

    # === 表发现结果 ===
    tables: list[str]
    skipped_tables: list[dict]

    # === 导出结果 ===
    export_results: list[dict]
    last_sync_time: str
    current_sync_time: str

    # === 生成物路径 ===
    export_dir: str
    md5_file: str
    import_script: str
    readme_file: str
    report_file: str
    package_file: str

    # === 状态 ===
    errors: list[dict]
    warnings: list[str]
