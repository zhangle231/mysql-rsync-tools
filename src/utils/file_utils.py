"""文件操作工具"""

import os
import hashlib


def ensure_dir(path: str):
    """确保目录存在"""
    os.makedirs(path, exist_ok=True)


def calc_md5(file_path: str) -> str:
    """计算文件 MD5"""
    h = hashlib.md5()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def read_last_sync_time(file_path: str, fallback: str = None) -> str:
    """读取上次同步时间戳。
    文件不存在时，优先使用 fallback，其次使用 1970-01-01 00:00:00。
    """
    if not os.path.exists(file_path):
        return fallback or "1970-01-01 00:00:00"
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read().strip()


def write_last_sync_time(file_path: str, timestamp: str):
    """写入同步时间戳"""
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(timestamp)


def read_table_list(file_path: str) -> list[str]:
    """读取表清单文件，自动过滤注释和空行"""
    tables = []
    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            tables.append(line)
    return tables
