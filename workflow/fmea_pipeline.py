"""
FMEA 7-Step Pipeline Workflow

整合所有 Agent，提供统一的 Pipeline 接口
支持两种模式:
- Interactive: 每步暂停等待用户确认（HITL via Agno workflow）
- Batch: 一键运行全部步骤
"""
import json
import logging
from pathlib import Path
from typing import Optional, Callable, Awaitable

from models.project import FmeaProject
from models.structure import StructureTree
from models.function import FunctionAnalysis
from models.failure import FailureAnalysis
from models.risk import RiskAnalysis
from models.optimization import OptimizationAnalysis
from models.report import FmeaFinalReport

from agents import (
    PlanningAgent,
    StructureAgent,
    FunctionAgent,
    FailureAgent,
    RiskAgent,
    OptimizationAgent,
    DocumentAgent,
)

logger = logging.getLogger(__name__)

# Progress callback type
ProgressCallback = Callable[[str, float, str], Awaitable[None]]
# stage: str, progress: float(0-1), message: str


class FmeaPipeline:
    """FMEA 7步 Pipeline 编排器"""

    def __init__(self, data_dir: str = "data/projects"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        # 所有 Agent 实例
        self.planning_agent = PlanningAgent(str(self.data_dir))
        self.structure_agent = StructureAgent()
        self.function_agent = FunctionAgent()
        self.failure_agent = FailureAgent()
        self.risk_agent = RiskAgent()
        self.optimization_agent = OptimizationAgent()
        self.document_agent = DocumentAgent(str(self.data_dir))

        # 运行时状态
        self.project: Optional[dict] = None
        self.progress_callback: Optional[ProgressCallback] = None

    # ════════════════════════════════════════════════════════════
    # 各步骤执行方法
    # ════════════════════════════════════════════════════════════

    async def step0_planning(self, project_info: dict, sor_content: str = "") -> dict:
        """Step 0: 规划准备"""
        await self._notify_progress("规划准备", 0.0, "正在解析项目信息和SOR文档...")

        self.project = project_info

        planning_data = {}
        if sor_content:
            try:
                sor_data = await self.planning_agent.extract_from_sor(sor_content, self._get_llm())
                planning_data = await self.planning_agent.create_planning_summary(project_info, sor_data)
            except Exception as e:
                logger.warning(f"SOR extraction failed: {e}, using basic project info")
                planning_data = {
                    "product_type": project_info.get("description", ""),
                    "subsystems": [],
                    "key_specs": [],
                    "applicable_standards": ["GB 38031-2020"],
                    "boundary_conditions": {},
                }

        summary = {
            **project_info,
            **planning_data,
            "current_step": 0,
        }

        self._save_step_data("00-planning.json", summary)
        await self._notify_progress("规划准备", 1.0, f"✅ 规划准备完成：{project_info.get('name', '')}")
        return summary

    async def step1_structure(self, bom_content: str) -> StructureTree:
        """Step 1: 结构分析"""
        await self._notify_progress("结构分析", 0.0, "正在解析BOM并生成产品结构树...")

        if not bom_content:
            raise ValueError("请先上传BOM文件")

        tree = await self.structure_agent.generate_structure_tree(bom_content)
        self._save_step_data("01-structure-tree.json", tree.model_dump())

        summary = tree.get_summary()
        await self._notify_progress("结构分析", 1.0,
            f"✅ 结构分析完成：{summary['total']}个节点 "
            f"(系统{summary['系统']}/子系统{summary['子系统']}/组件{summary['组件']}/零件{summary['零件']})")
        return tree

    async def step2_function(self, tree: StructureTree) -> FunctionAnalysis:
        """Step 2: 功能分析 (8并发)"""
        await self._notify_progress("功能分析", 0.0, f"正在分析 {len(tree.nodes)} 个节点的功能 (8并发)...")

        analysis = await self.function_agent.generate_function_analysis(tree)
        self._save_step_data("02-function.json", analysis.model_dump())

        nw = analysis.function_network
        await self._notify_progress("功能分析", 1.0,
            f"✅ 功能分析完成：{len(analysis.items)}条分析, "
            f"{len(nw.relations) if nw else 0}条功能关系")
        return analysis

    async def step3_failure(self, tree: StructureTree, func_analysis: FunctionAnalysis) -> FailureAnalysis:
        """Step 3: 失效分析"""
        await self._notify_progress("失效分析", 0.0, "正在识别失效链...")

        analysis = await self.failure_agent.generate_failure_analysis(tree, func_analysis)
        self._save_step_data("03-failure.json", analysis.model_dump())

        high_sev = len(analysis.get_high_severity(7))
        await self._notify_progress("失效分析", 1.0,
            f"✅ 失效分析完成：{len(analysis.items)}条失效链, "
            f"其中{high_sev}条高严重度(S≥7)")
        return analysis

    async def step4_risk(self, failure_analysis: FailureAnalysis) -> RiskAnalysis:
        """Step 4: 风险评估"""
        await self._notify_progress("风险评估", 0.0, "正在进行SOD评分和AP等级计算...")

        analysis = await self.risk_agent.generate_risk_analysis(failure_analysis)
        self._save_step_data("04-risk.json", analysis.model_dump())

        high_risk = len(analysis.get_high_risk(80))
        await self._notify_progress("风险评估", 1.0,
            f"✅ 风险评估完成：{len(analysis.items)}条评估, "
            f"{high_risk}条高风险(RPN≥80)")
        return analysis

    async def step5_optimization(self, risk_analysis: RiskAnalysis) -> OptimizationAnalysis:
        """Step 5: 优化分析"""
        await self._notify_progress("优化分析", 0.0, "正在为高风险项生成优化建议...")

        analysis = await self.optimization_agent.generate_optimization(risk_analysis)
        self._save_step_data("05-optimization.json", analysis.model_dump())

        await self._notify_progress("优化分析", 1.0,
            f"✅ 优化分析完成：{len(analysis.items)}条措施")
        return analysis

    async def step6_document(
        self,
        structure_tree: StructureTree,
        function_analysis: FunctionAnalysis,
        failure_analysis: FailureAnalysis,
        risk_analysis: RiskAnalysis,
        optimization_analysis: OptimizationAnalysis,
    ) -> FmeaFinalReport:
        """Step 6: 文件化 — 组装报告 + 生成 Excel"""
        await self._notify_progress("文件化", 0.0, "正在组装FMEA报告...")

        report = self.document_agent.assemble_report(
            self.project or {},
            structure_tree, function_analysis,
            failure_analysis, risk_analysis, optimization_analysis,
        )

        await self._notify_progress("文件化", 0.5, "正在生成DFMEA Excel文件...")

        output_path = self.document_agent.generate_excel(report)
        self._save_step_data("06-report.json", report.model_dump())

        summary = report.get_summary()
        await self._notify_progress("文件化", 1.0,
            f"✅ DFMEA文件已生成：{output_path}\n"
            f"📊 {summary['report_rows']}行, {summary['high_risk_count']}个高风险项")
        return report

    # ════════════════════════════════════════════════════════════
    # 批量模式（一键运行全部步骤）
    # ════════════════════════════════════════════════════════════

    async def run_full_pipeline(
        self,
        project_info: dict,
        bom_content: str,
        sor_content: str = "",
    ) -> FmeaFinalReport:
        """一键运行全部 7 步 Pipeline

        Args:
            project_info: 项目基本信息
            bom_content: BOM 内容 (Markdown格式)
            sor_content: SOR 文档内容 (可选)

        Returns:
            FmeaFinalReport: 完整的FMEA报告
        """
        # Step 0
        await self.step0_planning(project_info, sor_content)

        # Step 1
        tree = await self.step1_structure(bom_content)

        # Step 2
        func = await self.step2_function(tree)

        # Step 3
        failure = await self.step3_failure(tree, func)

        # Step 4
        risk = await self.step4_risk(failure)

        # Step 5
        opt = await self.step5_optimization(risk)

        # Step 6
        report = await self.step6_document(tree, func, failure, risk, opt)

        return report

    # ════════════════════════════════════════════════════════════
    # 内部辅助方法
    # ════════════════════════════════════════════════════════════

    def _get_llm(self):
        from engine.llm_client import get_llm_client
        return get_llm_client()

    def _save_step_data(self, filename: str, data: dict):
        """保存步骤数据到磁盘"""
        if not self.project:
            return
        project_id = self.project.get("id", "temp")
        step_dir = self.data_dir / project_id / "fmea"
        step_dir.mkdir(parents=True, exist_ok=True)

        filepath = step_dir / filename
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    def _load_step_data(self, project_id: str, filename: str) -> Optional[dict]:
        """从磁盘加载步骤数据"""
        filepath = self.data_dir / project_id / "fmea" / filename
        if filepath.exists():
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        return None

    async def _notify_progress(self, stage: str, progress: float, message: str):
        """通知进度"""
        if self.progress_callback:
            await self.progress_callback(stage, progress, message)
        logger.info(f"[{stage}] {progress*100:.0f}% - {message}")


# 全局单例
_pipeline: Optional[FmeaPipeline] = None


def get_pipeline(data_dir: str = "data/projects") -> FmeaPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = FmeaPipeline(data_dir)
    return _pipeline
