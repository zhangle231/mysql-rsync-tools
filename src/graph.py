"""LangGraph 工作流编排"""

from langgraph.graph import StateGraph, END
from src.state import SyncState
from src.nodes.load_config import load_config
from src.nodes.discover_tables import discover_tables
from src.nodes.export_tables import export_tables
from src.nodes.generate_md5 import generate_md5
from src.nodes.generate_import import generate_import_script
from src.nodes.generate_readme import generate_readme
from src.nodes.generate_report import generate_report
from src.nodes.package import package
from src.nodes.update_timestamp import update_timestamp
from src.nodes.cleanup import cleanup


def build_graph() -> StateGraph:
    """构建工作流图"""
    graph = StateGraph(SyncState)

    # 添加节点
    graph.add_node("load_config", load_config)
    graph.add_node("discover_tables", discover_tables)
    graph.add_node("export_tables", export_tables)
    graph.add_node("generate_md5", generate_md5)
    graph.add_node("generate_import_script", generate_import_script)
    graph.add_node("generate_readme", generate_readme)
    graph.add_node("generate_report", generate_report)
    graph.add_node("package", package)
    graph.add_node("update_timestamp", update_timestamp)
    graph.add_node("cleanup", cleanup)

    # 设置入口
    graph.set_entry_point("load_config")

    # 定义边 - 顺序执行（避免 TypedDict 并行合并冲突）
    graph.add_edge("load_config", "discover_tables")
    graph.add_edge("discover_tables", "export_tables")
    graph.add_edge("export_tables", "generate_md5")
    graph.add_edge("generate_md5", "generate_import_script")
    graph.add_edge("generate_import_script", "generate_readme")
    graph.add_edge("generate_readme", "generate_report")
    graph.add_edge("generate_report", "package")
    graph.add_edge("package", "update_timestamp")
    graph.add_edge("update_timestamp", "cleanup")
    graph.add_edge("cleanup", END)

    return graph.compile()
