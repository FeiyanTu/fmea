"""Step 0 规划准备 Agent"""
import json
import logging
from typing import Optional
from pathlib import Path

logger = logging.getLogger(__name__)


class PlanningAgent:
    """Step 0: 规划准备 — 项目创建、SOR文档解析、知识注入"""

    def __init__(self, project_path: str = "data/projects"):
        self.project_path = Path(project_path)

    async def extract_from_sor(self, sor_content: str, llm_client) -> dict:
        """从SOR文档中提取项目规划信息"""
        from engine.prompts import PLANNING_SYSTEM

        user_msg = f"请分析以下SOR文档，提取FMEA项目规划所需的关键信息：\n\n{sor_content[:8000]}"

        result = await llm_client.safe_call(
            system_prompt=PLANNING_SYSTEM,
            user_message=user_msg,
            fallback_to_complete=True,
        )

        try:
            data = llm_client.extract_json(result)
        except Exception:
            data = {"raw": result}

        return data

    async def create_planning_summary(self, project: dict, sor_data: dict) -> dict:
        """生成规划摘要"""
        return {
            "project_name": project.get("name", ""),
            "fmea_type": project.get("fmea_type", "DFMEA"),
            "part_number": project.get("part_number", ""),
            "product_type": sor_data.get("product_type", ""),
            "subsystems": sor_data.get("subsystems", []),
            "key_specs": sor_data.get("key_specifications", []),
            "applicable_standards": sor_data.get("applicable_standards", []),
            "boundary_conditions": sor_data.get("boundary_conditions", {}),
            "team_roles": sor_data.get("suggested_team_roles", []),
        }

    def format_summary_for_display(self, summary: dict) -> str:
        """格式化规划摘要用于用户界面展示"""
        lines = ["📋 **规划摘要**", ""]

        lines.append(f"| 项目 | 内容 |")
        lines.append(f"|---|---|")
        lines.append(f"| 产品类型 | {summary.get('product_type', '待补充')} |")
        lines.append(f"| FMEA 类型 | {summary['fmea_type']} |")
        lines.append(f"| 零件号 | {summary.get('part_number', '待补充')} |")

        subsystems = summary.get("subsystems", [])
        if subsystems:
            lines.append(f"| 涉及子系统 | {', '.join(subsystems[:5])} |")

        key_specs = summary.get("key_specs", [])
        if key_specs:
            lines.append("")
            lines.append("**关键指标**：")
            for spec in key_specs[:8]:
                if isinstance(spec, dict):
                    lines.append(f"- {spec.get('name', '')}: {spec.get('value', '')}")
                else:
                    lines.append(f"- {spec}")

        standards = summary.get("applicable_standards", [])
        if standards:
            lines.append("")
            lines.append(f"**适用标准**: {', '.join(standards)}")

        conditions = summary.get("boundary_conditions", {})
        if conditions:
            lines.append("")
            lines.append("**边界条件**：")
            for k, v in conditions.items():
                lines.append(f"- {k}: {v}")

        lines.append("")
        lines.append("---")
        lines.append("⚠️ 请确认以上信息，或补充以下内容：")
        lines.append("1. 跨职能团队成员名单")
        lines.append("2. SOD 评分标准（使用默认AIAG/VDA标准，或上传自定义标准）")
        lines.append("3. 确认后进入下一步：结构分析")

        return "\n".join(lines)
