"""单元测试 - 配置加载"""

import sys
import os
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.state import SyncState
from src.nodes.load_config import load_config


class TestLoadConfig(unittest.TestCase):

    def _make_initial_state(self):
        return SyncState(
            config={},
            tables=[],
            skipped_tables=[],
            export_results=[],
            last_sync_time="",
            current_sync_time="",
            export_dir="",
            md5_file="",
            import_script="",
            readme_file="",
            report_file="",
            package_file="",
            errors=[],
            warnings=[],
        )

    def test_load_valid_config(self):
        config_content = """[test_db]
host = 127.0.0.1
port = 3306
user = root
password = test
database = test_db

[export]
time_field = update_time

[paths]

[package]
format = tar.gz

[cleanup]
enabled = true
retention_days = 90
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".ini", delete=False,
                                          encoding="utf-8") as f:
            f.write(config_content)
            f.flush()
            state = load_config(self._make_initial_state(), f.name)

        os.unlink(f.name)

        self.assertEqual(len(state["errors"]), 0)
        self.assertEqual(state["config"]["test_db"]["host"], "127.0.0.1")
        self.assertEqual(state["config"]["export"]["time_field"], "update_time")
        self.assertEqual(state["config"]["export"]["max_rows_per_table"], 5000000)

    def test_config_not_found(self):
        state = load_config(self._make_initial_state(), "/nonexistent/config.ini")
        self.assertTrue(len(state["errors"]) > 0)
        self.assertIn("load_config", state["errors"][0]["node"])

    def test_missing_required_field(self):
        config_content = """[test_db]
host = 127.0.0.1

[export]

[paths]
"""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".ini", delete=False,
                                          encoding="utf-8") as f:
            f.write(config_content)
            f.flush()
            state = load_config(self._make_initial_state(), f.name)

        os.unlink(f.name)

        self.assertTrue(len(state["errors"]) > 0)


if __name__ == "__main__":
    unittest.main()
