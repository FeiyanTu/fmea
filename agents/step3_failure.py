"""Step 3 失效分析 Agent"""
import json
import logging
from typing import List

from models.function import FunctionAnalysis, FunctionAnalysisItem
from models.structure import StructureTree
from models.failure import FailureMode, FailureAnalysis
from engine.llm_client import get_llm_client
from engine.concurrent import get_concurrent_engine
from engine.tools import build_node_context

logger = logging.getLogger(__name__)


class FailureAgent:
    """Step 3: 失效分析 — 为每个功能识别失效链 (FE → FM → FC)"""

    def __init__(self):
        self.llm = get_llm_client()
        self.engine = get_concurrent_engine()

    async def generate_failure_analysis(
        self, tree: StructureTree, func_analysis: FunctionAnalysis
    ) -> FailureAnalysis:
        """基于功能分析生成失效分析"""
        from engine.prompts import FAILURE_ANALYSIS_SYSTEM

        if not func_analysis.items:
            return FailureAnalysis(items=[])

        nodes = [n.model_dump() for n in tree.nodes]
        func_map = {item.node_id: item for item in func_analysis.items}

        # 为每个有功能的节点生成失效分析
        analysis_targets = []
        for func_item in func_analysis.items:
            node = next((n for n in nodes if n.get("id") == func_item.node_id), None)
            if node:
                analysis_targets.append((node, func_item))

        logger.info(f"Starting failure analysis for {len(analysis_targets)} items")

        tools = [{
            "type": "function",
            "function": {
                "name": "analyze_failure",
                "description": "分析单个功能的失效模式",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "failureModes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "nodeId": {"type": "string"},
                                    "failureEffect": {"type": "string"},
                                    "severity": {"type": "integer", "minimum": 1, "maximum": 10},
                                    "failureMode": {"type": "string"},
                                    "failureCause": {"type": "string"},
                                },
                                "required": ["nodeId", "failureEffect", "severity", "failureMode"],
                            },
                        }
                    },
                    "required": ["failureModes"],
                },
            }
        }]

        async def analyze_single(target: tuple) -> List[FailureMode]:
            node, func_item = target
            context = build_node_context(node, nodes)
            user_msg = (
                f"分析以下组件的失效模式：\n\n{context}\n\n"
                f"该组件的功能分析：\n"
                f"- 上级功能要求: {func_item.upper_level_function}\n"
                f"- 关键功能: {func_item.key_element_function}\n"
                f"- 下级功能要求: {func_item.lower_level_function}"
            )

            result = await self.llm.safe_call(
                system_prompt=FAILURE_ANALYSIS_SYSTEM,
                user_message=user_msg,
                tools=tools,
                probe_key="failureModes",
            )

            data = self.llm.extract_json(result)
            modes = data.get("failureModes", [])

            if not modes:
                logger.warning(f"No failure modes found for node {node.get('name')}")
                return []

            return [
                FailureMode(
                    id=f"fm-{node.get('id', 'unknown')}-{i+1:02d}",
                    node_id=node.get("id", ""),
                    node_name=node.get("name", ""),
                    failure_effect=m.get("failureEffect", ""),
                    severity=m.get("severity", 4),
                    failure_mode=m.get("failureMode", ""),
                    failure_cause=m.get("failureCause", ""),
                )
                for i, m in enumerate(modes)
            ]

        # 8 并发处理
        results = await self.engine.process_batch(analysis_targets, analyze_single)
        all_modes = []
        for mode_list in results:
            all_modes.extend(mode_list)

        analysis = FailureAnalysis(items=all_modes)
        logger.info(f"Failure analysis complete: {len(all_modes)} failure chains")
        return analysis

    def format_for_display(self, analysis: FailureAnalysis) -> str:
        """格式化失效分析用于前端展示"""
        if not analysis.items:
            return "（无失效分析数据）"

        lines = [
            f"⚠️ **失效分析** (共 {len(analysis.items)} 条失效链)",
            "",
            "| # | 失效影响(FE) | S | 失效模式(FM) | 失效原因(FC) |",
            "|---|---|---|---|---|",
        ]

        for i, fm in enumerate(analysis.items[:20], 1):
            lines.append(
                f"| {i} | {fm.failure_effect[:40]} | "
                f"**{fm.severity}** | "
                f"{fm.failure_mode[:35]} | "
                f"{fm.failure_cause[:35]} |"
            )

        if len(analysis.items) > 20:
            lines.append(f"| ... | ...共{len(analysis.items)}条 | | | |")

        # 高严重度警告
        high_sev = analysis.get_high_severity(7)
        if high_sev:
            lines.append("")
            lines.append(f"🚨 **高严重度项(S≥7)**: {len(high_sev)} 条")
            for fm in high_sev[:5]:
                lines.append(f"- [S={fm.severity}] {fm.node_name}: {fm.failure_mode[:50]}")

        return "\n".join(lines)
