"""节点10：清理历史导出"""

import os
import time
import shutil
from src.state import SyncState


def cleanup(state: SyncState) -> SyncState:
    """删除超过保留天数的历史导出目录"""
    config = state["config"]
    if not config["cleanup"].get("enabled", True):
        return state

    base_dir = config["paths"]["base_dir"]
    retention_days = config["cleanup"]["retention_days"]
    cutoff = time.time() - retention_days * 86400

    if not os.path.exists(base_dir):
        return state

    removed = 0
    for entry in os.listdir(base_dir):
        entry_path = os.path.join(base_dir, entry)
        if os.path.isdir(entry_path) and entry.startswith("export_"):
            mtime = os.path.getmtime(entry_path)
            if mtime < cutoff:
                shutil.rmtree(entry_path, ignore_errors=True)
                removed += 1

    if removed > 0:
        state.setdefault("warnings", []).append(
            f"已清理 {removed} 个历史导出目录"
        )

    return state
