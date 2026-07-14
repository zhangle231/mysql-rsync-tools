"""节点7：生成导出报告"""

import json
import os
from src.state import SyncState


def generate_report(state: SyncState) -> SyncState:
    """汇总导出报告 JSON"""
    export_dir = state["export_dir"]
    export_results = state["export_results"]

    ok_count = sum(1 for r in export_results if r["status"] == "ok" and r["rows"] > 0)
    empty_count = sum(1 for r in export_results if r["status"] == "ok" and r["rows"] == 0)
    failed_count = sum(1 for r in export_results if r["status"] == "failed")
    skipped_count = sum(1 for r in export_results if r["status"] == "skipped")
    total_rows = sum(r["rows"] for r in export_results if r["status"] == "ok")
    error_count = len(state.get("errors", []))

    report = {
        "export_time": state["current_sync_time"],
        "time_range": {
            "from": state["last_sync_time"],
            "to": state["current_sync_time"],
        },
        "summary": {
            "total_tables": len(export_results),
            "tables_with_data": ok_count,
            "tables_empty": empty_count,
            "tables_failed": failed_count,
            "tables_skipped": skipped_count,
            "total_rows_exported": total_rows,
            "errors": error_count,
        },
        "tables": [
            {
                "table": r["table"],
                "status": r["status"],
                "rows": r["rows"],
                "reason": r.get("reason", ""),
                "note": r.get("note", ""),
            }
            for r in export_results
        ],
        "errors": state.get("errors", []),
        "warnings": state.get("warnings", []),
    }

    report_file = os.path.join(export_dir, "export_report.json")
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    state["report_file"] = report_file
    return state
