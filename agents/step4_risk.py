"""Step 4 风险评估 Agent"""
import json
import logging
from typing import List

from models.failure import FailureAnalysis
from models.risk import RiskAssessment, RiskAnalysis
from engine.llm_client import get_llm_client
from engine.concurrent import get_concurrent_engine
from engine.tools import calculate_rpn, calculate_ap

logger = logging.getLogger(__name__)


class RiskAgent:
    """Step 4: 风险评估 — SOD 评分 + RPN + AP 等级"""

    def __init__(self):
        self.llm = get_llm_client()
        self.engine = get_concurrent_engine()

    async def generate_risk_analysis(self, failure_analysis: FailureAnalysis) -> RiskAnalysis:
        """基于失效分析生成风险评估"""
        from engine.prompts import RISK_ANALYSIS_SYSTEM

        if not failure_analysis.items:
            return RiskAnalysis(items=[])

        # 批量处理失效链（每批3-5条，合并为一次LLM调用）
        batch_size = 4
        batches = [
            failure_analysis.items[i:i+batch_size]
            for i in range(0, len(failure_analysis.items), batch_size)
        ]

        logger.info(f"Starting risk analysis: {len(failure_analysis.items)} items in {len(batches)} batches")

        tools = [{
            "type": "function",
            "function": {
                "name": "assess_risk",
                "description": "评估失效链的风险(SOD评分)",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "riskItems": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "failureId": {"type": "string"},
                                    "severity": {"type": "integer"},
                                    "preventionControl": {"type": "string"},
                                    "occurrence": {"type": "integer"},
                                    "occurrenceReason": {"type": "string"},
                                    "detectionControl": {"type": "string"},
                                    "detection": {"type": "integer"},
                                    "detectionReason": {"type": "string"},
                                },
                                "required": ["failureId", "severity", "occurrence", "detection"],
                            },
                        }
                    },
                    "required": ["riskItems"],
                },
            }
        }]

        async def analyze_batch(batch: list) -> List[RiskAssessment]:
            # 构建批量输入
            items_text = []
            for fm in batch:
                items_text.append(
                    f"失效链 #{fm.id}\n"
                    f"- 组件: {fm.node_name}\n"
                    f"- 失效影响(FE): {fm.failure_effect}\n"
                    f"- 失效模式(FM): {fm.failure_mode}\n"
                    f"- 失效原因(FC): {fm.failure_cause}\n"
                    f"- 严重度(S)初评: {fm.severity}\n"
                )
            user_msg = "请对以下失效链进行风险分析(SOD评分)：\n\n" + "\n---\n".join(items_text)

            result = await self.llm.safe_call(
                system_prompt=RISK_ANALYSIS_SYSTEM,
                user_message=user_msg,
                tools=tools,
                probe_key="riskItems",
            )

            data = self.llm.extract_json(result)
            risk_items = data.get("riskItems", [])

            assessments = []
            for item in risk_items:
                s = item.get("severity", 4)
                o = item.get("occurrence", 5)
                d = item.get("detection", 5)
                rpn = calculate_rpn(s, o, d)
                ap = calculate_ap(s, o, d)

                # 查找对应的 failureMode
                fm = next((f for f in batch if f.id == item.get("failureId")), None)

                assessments.append(RiskAssessment(
                    failure_id=item.get("failureId", ""),
                    failure_mode=fm.failure_mode if fm else "",
                    severity=s,
                    prevention_control=item.get("preventionControl", ""),
                    occurrence=o,
                    detection_control=item.get("detectionControl", ""),
                    detection=d,
                    rpn=rpn,
                    ap=ap,
                ))

            return assessments

        # 8 并发处理批次
        results = await self.engine.process_batch(batches, analyze_batch)

        all_items = []
        for batch_results in results:
            all_items.extend(batch_results)

        analysis = RiskAnalysis(items=all_items)
        logger.info(f"Risk analysis complete: {len(all_items)} items")
        return analysis

    def format_for_display(self, analysis: RiskAnalysis) -> str:
        """格式化风险评估用于前端展示"""
        if not analysis.items:
            return "（无风险评估数据）"

        lines = [
            f"🎯 **风险评估** (共 {len(analysis.items)} 条)",
            "",
            "| # | S | O | D | RPN | AP | 预防措施(PC) | 探测措施(DC) |",
            "|---|---|---|---|---|---|---|---|",
        ]

        for i, ra in enumerate(analysis.items[:20], 1):
            ap_icon = {"H": "🔴", "M": "🟡", "L": "🟢"}.get(ra.ap, "⚪")
            lines.append(
                f"| {i} | {ra.severity} | {ra.occurrence} | {ra.detection} | "
                f"**{ra.rpn}** | {ap_icon}{ra.ap} | "
                f"{ra.prevention_control[:25]} | {ra.detection_control[:25]} |"
            )

        if len(analysis.items) > 20:
            lines.append(f"| ... | ...共{len(analysis.items)}条 | | | | | |")

        # 高风险项
        high_risk = analysis.get_high_risk(80)
        if high_risk:
            lines.append("")
            lines.append(f"🚨 **高风险项 (RPN≥80 或 AP=H)**: {len(high_risk)} 条")
            for ra in high_risk[:5]:
                lines.append(f"- [RPN={ra.rpn}|AP={ra.ap}] {ra.failure_mode[:50]}")

        return "\n".join(lines)
