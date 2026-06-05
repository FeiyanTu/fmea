"""Structure Tree Models - maps to Java FmeaModels.StructureTreeNode / StructureTree"""
from typing import List, Optional
from pydantic import BaseModel, Field


class StructureTreeNode(BaseModel):
    """结构树节点"""
    id: str  # 唯一标识 node-001
    name: str  # 部件名称
    part_number: str = ""
    level: str = "零件"  # 系统 / 子系统 / 组件 / 零件
    parent_id: str = ""  # 父节点ID，根节点为空
    children: List["StructureTreeNode"] = Field(default_factory=list)
    quantity: int = 1
    material: str = ""
    specification: str = ""
    llm_generated: bool = True
    user_modified: bool = False


class StructureTree(BaseModel):
    """完整结构树"""
    nodes: List[StructureTreeNode] = Field(default_factory=list)
    llm_raw_output: str = ""
    user_edited: bool = False

    def count_by_level(self, level: str) -> int:
        return len([n for n in self.nodes if n.level == level])

    def get_summary(self) -> dict:
        return {
            "total": len(self.nodes),
            "系统": self.count_by_level("系统"),
            "子系统": self.count_by_level("子系统"),
            "组件": self.count_by_level("组件"),
            "零件": self.count_by_level("零件"),
        }
