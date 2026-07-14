"""节点4：MD5 校验清单"""

import os
from src.state import SyncState
from src.utils.file_utils import calc_md5


def generate_md5(state: SyncState) -> SyncState:
    """对所有 TSV 文件生成 MD5 清单"""
    export_dir = state["export_dir"]
    export_results = state["export_results"]
    md5_file = os.path.join(export_dir, "file_md5.list")

    lines = []
    for result in export_results:
        file_path = result["file"]
        if os.path.exists(file_path):
            md5_value = calc_md5(file_path)
            file_name = os.path.basename(file_path)
            lines.append(f"{md5_value}  {file_name}")

    with open(md5_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    state["md5_file"] = md5_file
    return state
