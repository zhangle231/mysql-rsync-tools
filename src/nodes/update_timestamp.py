"""节点9：更新时间戳"""

import os
from src.state import SyncState
from src.utils.file_utils import write_last_sync_time


def update_timestamp(state: SyncState) -> SyncState:
    """写入本次同步截止时间"""
    base_dir = state["config"]["paths"]["base_dir"]
    last_sync_file = os.path.join(base_dir, "last_sync_time.txt")

    # 确保目录存在
    os.makedirs(os.path.dirname(last_sync_file), exist_ok=True)

    write_last_sync_time(last_sync_file, state["current_sync_time"])
    return state
