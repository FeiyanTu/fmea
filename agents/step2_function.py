"""Step 2 功能分析 Agent — 8并发"""
import json
import logging
from typing import List

from models.structure import StructureTree
from models.function import (
    FunctionAnalysisItem, FunctionAnalysis,
    FunctionNetwork, FunctionRelation,
)
from engine.llm_client import get_llm_client
from engine.concurrent import get_concurrent_engine
from engine.tools import filter_analysis_nodes, build_node_context

logger = logging.getLogger(__name__)


class FunctionAgent:
    """Step 2: 功能分析 — 8 并发处理每个节点，构建功能网络"""

    def __init__(self):
        self.llm = get_llm_client()
        self.engine = get_concurrent_engine()

    async def generate_function_analysis(self, tree: StructureTree) -> FunctionAnalysis:
        """为结构树中的所有节点生成功能分析

        使用 8 并发处理，自动过滤纯标准件
        """
        from engine.prompts import FUNCTION_ANALYSIS_SYSTEM

        # 过滤节点
        nodes = [n.model_dump() for n in tree.nodes]
        significant_nodes = filter_analysis_nodes(nodes)

        if not significant_nodes:
            logger.warning("No significant nodes to analyze (all filtered out)")
            return FunctionAnalysis(items=[])

        logger.info(f"Starting function analysis for {len(significant_nodes)} nodes")

        # 工具定义
        tools = [{
            "type": "function",
            "function": {
                "name": "analyze_function",
                "description": "分析单个组件的功能（三层结构）",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "nodeId": {"type": "string"},
                        "upperLevelFunction": {"type": "string"},
                        "keyElementFunction": {"type": "string"},
                        "lowerLevelFunction": {"type": "string"},
                    },
                    "required": ["nodeId", "keyElementFunction"],
                },
            }
        }]

        # 并发处理器
        async def analyze_node(node: dict) -> FunctionAnalysisItem:
            context = build_node_context(node, nodes)
            user_msg = f"分析以下组件的功能：\n\n{context}"

            result = await self.llm.safe_call(
                system_prompt=FUNCTION_ANALYSIS_SYSTEM,
                user_message=user_msg,
                tools=tools,
                probe_key="nodeId",
            )

            data = self.llm.extract_json(result)
            return FunctionAnalysisItem(
                node_id=data.get("nodeId", node.get("id", "")),
                node_name=node.get("name", ""),
                upper_level_function=data.get("upperLevelFunction", ""),
                key_element_function=data.get("keyElementFunction", ""),
                lower_level_function=data.get("lowerLevelFunction", ""),
                llm_generated=True,
            )

        # 8 并发处理
        items = await self.engine.process_batch(significant_nodes, analyze_node)

        # 构建功能网络
        network = self.build_function_network(tree, items)

        analysis = FunctionAnalysis(
            items=items,
            function_network=network,
            user_edited=False,
        )

        logger.info(f"Function analysis complete: {len(items)} items, "
                     f"{len(network.relations)} relations")
        return analysis

    def build_function_network(
        self, tree: StructureTree, func_items: List[FunctionAnalysisItem]
    ) -> FunctionNetwork:
        """基于结构树父子关系和功能分析数据，自动构建功能网络

        等价于 Java FmeaPipelineService.buildFunctionNetwork()
        """
        network = FunctionNetwork()
        import datetime
        network.generated_at = datetime.datetime.now().isoformat()

        func_map = {item.node_id: item for item in func_items}
        node_map = {n.id: n for n in tree.nodes}

        rel_idx = 0

        for node in tree.nodes:
            if not node.parent_id:
                continue

            parent = node_map.get(node.parent_id)
            if not parent:
                continue

            parent_func = func_map.get(parent.id)
            child_func = func_map.get(node.id)

            # 边1: 父 → 子 (功能要求传递)
            if parent_func and parent_func.lower_level_function:
                rel_idx += 1
                network.relations.append(FunctionRelation(
                    id=f"fn-rel-{rel_idx:04d}",
                    source_node_id=parent.id,
                    target_node_id=node.id,
                    relation_type="功能要求",
                    description=self._extract_key_req(parent_func.lower_level_function, node.name),
                    source_label=f"{parent.name}: {parent_func.key_element_function[:40]}...",
                    target_label=f"{node.name}: {child_func.key_element_function[:40] if child_func else '待分析'}...",
                ))

            # 边2: 子 → 父 (功能支撑)
            if child_func and child_func.upper_level_function:
                rel_idx += 1
                network.relations.append(FunctionRelation(
                    id=f"fn-rel-{rel_idx:04d}",
                    source_node_id=node.id,
                    target_node_id=parent.id,
                    relation_type="功能支撑",
                    description=self._extract_key_req(child_func.upper_level_function, parent.name),
                    source_label=f"{node.name}: {child_func.key_element_function[:40]}...",
                    target_label=f"{parent.name}: {parent_func.key_element_function[:40] if parent_func else '待分析'}...",
                ))

        return network

    @staticmethod
    def _extract_key_req(full_text: str, target_name: str) -> str:
        """从功能文本中提取与目标节点相关的关键要求片段"""
        if not full_text:
            return ""
        sentences = full_text.replace("；", ";").replace("。", "\n").split("\n")
        for s in sentences:
            if target_name in s:
                return s.strip()[:120]
        return full_text[:120]

    def format_for_display(self, analysis: FunctionAnalysis) -> str:
        """格式化功能分析结果用于前端展示"""
        if not analysis.items:
            return "（无功能分析数据）"

        lines = [
            f"📊 **功能分析表** (共 {len(analysis.items)} 条)",
            "",
            "| # | 关注要素 | 上级功能要求 | 关键功能 | 下级功能要求 |",
            "|---|---|---|---|---|",
        ]

        for i, item in enumerate(analysis.items[:30], 1):
            lines.append(
                f"| {i} | {item.node_name} | "
                f"{item.upper_level_function[:30]} | "
                f"{item.key_element_function[:30]} | "
                f"{item.lower_level_function[:30]} |"
            )

        if len(analysis.items) > 30:
            lines.append(f"| ... | ...共{len(analysis.items)}条 | | | |")

        # 功能网络统计
        if analysis.function_network:
            lines.append("")
            lines.append(f"🔗 **功能网络**: {len(analysis.function_network.relations)} 条关系边")

        return "\n".join(lines)
