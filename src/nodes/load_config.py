"""节点1：配置加载"""

import os
import configparser
from src.state import SyncState


def load_config(state: SyncState, config_path: str = None) -> SyncState:
    """读取并校验配置文件"""
    errors = []
    warnings = []

    # 默认路径
    if config_path is None:
        config_path = os.path.join(os.path.dirname(__file__), "..", "..", "sync_config.ini")
        config_path = os.path.abspath(config_path)

    if not os.path.exists(config_path):
        errors.append({"node": "load_config", "error": f"配置文件不存在: {config_path}"})
        state["errors"] = errors
        return state

    # 项目根目录（配置文件所在目录），所有相对路径均基于此解析
    project_root = os.path.dirname(os.path.abspath(config_path))

    cfg = configparser.ConfigParser()
    cfg.read(config_path, encoding="utf-8")

    # 必填项校验
    required_sections = {
        "test_db": ["host", "user", "password", "database"],
        "export": ["time_field"],
        "paths": [],
    }

    for section, keys in required_sections.items():
        if section not in cfg:
            errors.append({"node": "load_config", "error": f"配置文件缺少 [{section}] 段"})
            continue
        for key in keys:
            if key not in cfg[section] or not cfg[section][key]:
                errors.append({"node": "load_config", "error": f"[{section}] 缺少必填项: {key}"})

    if errors:
        state["errors"] = errors
        return state

    # 构造配置字典（含默认值）
    config = {
        "test_db": {
            "host": cfg["test_db"]["host"],
            "port": cfg["test_db"].getint("port", 3306),
            "user": cfg["test_db"]["user"],
            "password": cfg["test_db"]["password"],
            "database": cfg["test_db"]["database"],
            "charset": cfg["test_db"].get("charset", "utf8mb4"),
            "connect_timeout": cfg["test_db"].getint("connect_timeout", 10),
        },
        "export": {
            "time_field": cfg["export"]["time_field"],
            "start_time": cfg["export"].get("start_time", "").strip() or None,
            "batch_size": cfg["export"].getint("batch_size", 5000),
            "max_rows_per_table": cfg["export"].getint("max_rows_per_table", 5000000),
        },
        "paths": {
            "base_dir": os.path.normpath(os.path.join(project_root, cfg["paths"].get("base_dir", "sync_data"))),
            "table_list": os.path.normpath(os.path.join(project_root, cfg["paths"].get("table_list", "sync_data/table_list.conf"))),
        },
        "cleanup": {
            "retention_days": cfg["cleanup"].getint("retention_days", 90),
            "enabled": cfg["cleanup"].getboolean("enabled", True),
        },
        "package": {
            "format": cfg["package"].get("format", "tar.gz"),
        },
    }

    state["config"] = config
    state["errors"] = errors
    state["warnings"] = warnings
    return state
