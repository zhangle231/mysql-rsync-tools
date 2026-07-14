"""节点8：打包"""

import os
import shutil
from src.state import SyncState


def package(state: SyncState) -> SyncState:
    """将导出文件打包为 tar.gz"""
    export_dir = state["export_dir"]
    fmt = state["config"]["package"].get("format", "tar.gz")
    base_name = os.path.basename(export_dir)

    package_file = shutil.make_archive(
        base_name=export_dir,
        format="gztar" if fmt == "tar.gz" else fmt,
        root_dir=os.path.dirname(export_dir),
        base_dir=base_name,
    )

    state["package_file"] = package_file
    return state
