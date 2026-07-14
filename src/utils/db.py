"""数据库连接工具"""

import pymysql
import time


def get_connection(config: dict):
    """根据配置创建数据库连接"""
    db = config["test_db"]
    return pymysql.connect(
        host=db["host"],
        port=db.get("port", 3306),
        user=db["user"],
        password=db["password"],
        database=db["database"],
        charset=db.get("charset", "utf8mb4"),
        connect_timeout=db.get("connect_timeout", 10),
    )


def connect_with_retry(config: dict, max_retries: int = 3, delay: int = 5):
    """带重试的数据库连接"""
    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            return get_connection(config)
        except Exception as e:
            last_error = e
            if attempt < max_retries:
                time.sleep(delay)
    raise ConnectionError(f"连接测试库失败（重试 {max_retries} 次）: {last_error}")
