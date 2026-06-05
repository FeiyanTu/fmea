"""Step 1 结构分析 Agent"""
import json
import logging
from typing import List, Optional
from models.structure import StructureTreeNode, StructureTree
from engine.llm_client import get_llm_client

logger = logging.getLogger(__name__)


class StructureAgent:
    """Step 1: 结构分析 — BOM 解析 → 结构树生成"""

    def __init__(self):
        self.llm = get_llm_client()

    async def generate_structure_tree(self, bom_content: str) -> StructureTree:
        """从 BOM 内容生成产品结构树

        Args:
            bom_content: Markdown 格式的 BOM 内容

        Returns:
            StructureTree: 包含完整节点列表的结构树

        Raises:
            RuntimeError: LLM调用失败或解析失败
        """
        from engine.prompts import STRUCTURE_TREE_SYSTEM

        tools = [{
            "type": "function",
            "function": {
                "name": "extract_structure_tree",
                "description": "从BOM表中提取产品结构树",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "nodes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string", "description": "节点唯一标识，格式: node-001"},
                                    "name": {"type": "string", "description": "部件名称"},
                                    "partNumber": {"type": "string", "description": "物料号"},
                                    "level": {"type": "string", "description": "层级: 系统/子系统/组件/零件"},
                                    "parentId": {"type": "string", "description": "父节点ID，根节点为空字符串"},
                                    "quantity": {"type": "integer", "description": "数量"},
                                    "material": {"type": "string", "description": "材料"},
                                    "specification": {"type": "string", "description": "规格"},
                                },
                                "required": ["id", "name", "level"],
                            },
                        }
                    },
                    "required": ["nodes"],
                },
            }
        }]

        user_msg = f"---\nBOM内容 ---\n\n{bom_content[:12000]}"

        result = await self.llm.safe_call(
            system_prompt=STRUCTURE_TREE_SYSTEM,
            user_message=user_msg,
            tools=tools,
            probe_key="nodes",
        )

        # 解析结果
        data = self.llm.extract_json(result)
        nodes_raw = data.get("nodes", [])

        if not nodes_raw:
            raise RuntimeError("结构树解析失败：LLM未返回有效节点数据，请检查BOM格式或重试")

        nodes = []
        for n in nodes_raw:
            nodes.append(StructureTreeNode(
                id=n.get("id", ""),
                name=n.get("name", ""),
                part_number=n.get("partNumber", n.get("part_number", "")),
                level=n.get("level", "零件"),
                parent_id=n.get("parentId", n.get("parent_id", "")),
                quantity=n.get("quantity", 1),
                material=n.get("material", ""),
                specification=n.get("specification", ""),
                llm_generated=True,
            ))

        tree = StructureTree(
            nodes=nodes,
            llm_raw_output=result,
            user_edited=False,
        )

        logger.info(f"Structure tree generated: {len(nodes)} nodes")
        return tree

    def format_tree_for_display(self, tree: StructureTree) -> str:
        """格式化结构树用于前端展示"""
        if not tree.nodes:
            return "（空结构树）"

        # 构建层级显示
        def render_node(node_id: str, indent: int = 0) -> str:
            node = next((n for n in tree.nodes if n.id == node_id), None)
            if not node:
                return ""

            prefix = "  " * indent
            icon = {"系统": "🏭", "子系统": "🧩", "组件": "📦", "零件": "🔩"}.get(node.level, "📄")
            line = f"{prefix}{icon} **{node.name}** ({node.level})"
            if node.part_number:
                line += f" `{node.part_number}`"
            if node.quantity > 1:
                line += f" ×{node.quantity}"

            lines = [line]

            # 递归渲染子节点
            children = [n for n in tree.nodes if n.parent_id == node_id]
            for child in children:
                lines.append(render_node(child.id, indent + 1))

            return "\n".join(lines)

        # 找到根节点
        roots = [n for n in tree.nodes if not n.parent_id]
        if not roots:
            # 如果所有节点都有 parentId，取第一个
            roots = [tree.nodes[0]]

        result_lines = []
        for root in roots:
            result_lines.append(render_node(root.id))

        summary = tree.get_summary()
        summary_text = f"\n\n📊 共 **{summary['total']}** 个节点：系统{summary['系统']} / 子系统{summary['子系统']} / 组件{summary['组件']} / 零件{summary['零件']}"

        return "\n".join(result_lines) + summary_text

    # ── 编辑工具 ──

    def add_node(self, tree: StructureTree, name: str, level: str, parent_id: str = "",
                 part_number: str = "", quantity: int = 1) -> StructureTreeNode:
        """新增节点"""
        new_id = f"node-{len(tree.nodes)+1:04d}"
        node = StructureTreeNode(
            id=new_id, name=name, level=level, parent_id=parent_id,
            part_number=part_number, quantity=quantity,
            llm_generated=False, user_modified=True,
        )
        tree.nodes.append(node)
        tree.user_edited = True
        return node

    def remove_node(self, tree: StructureTree, node_id: str) -> bool:
        """删除节点（及其子节点）"""
        to_remove = {node_id}
        # 找到所有子节点
        for node in tree.nodes:
            if node.parent_id in to_remove:
                to_remove.add(node.id)

        tree.nodes = [n for n in tree.nodes if n.id not in to_remove]
        tree.user_edited = True
        return True

    def edit_node(self, tree: StructureTree, node_id: str, field: str, value: any) -> bool:
        """编辑节点属性"""
        for node in tree.nodes:
            if node.id == node_id:
                setattr(node, field, value)
                node.user_modified = True
                tree.user_edited = True
                return True
        return False
