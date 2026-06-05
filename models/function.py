"""Function Analysis Models - maps to Java FmeaModels.FunctionAnalysisItem etc."""
from typing import List, Optional
from pydantic import BaseModel, Field


class FunctionAnalysisItem(BaseModel):
    """单个功能分析条目"""
    node_id: str
    node_name: str
    upper_level_function: str = ""  # 上一较高级别功能及要求
    key_element_function: str = ""  # 关注要素功能及要求
    lower_level_function: str = ""  # 下一较低级别功能及要求/特性
    llm_generated: bool = True
    user_modified: bool = False


class FunctionRelation(BaseModel):
    """功能网络中的一条边"""
    id: str
    source_node_id: str
    target_node_id: str
    relation_type: str  # "功能要求" / "功能支撑" / "间接功能要求"
    description: str
    source_label: str = ""
    target_label: str = ""


class FunctionNetwork(BaseModel):
    """功能网络"""
    relations: List[FunctionRelation] = Field(default_factory=list)
    generated_at: str = ""


class FunctionAnalysis(BaseModel):
    """完整功能分析"""
    items: List[FunctionAnalysisItem] = Field(default_factory=list)
    function_network: Optional[FunctionNetwork] = None
    llm_raw_output: str = ""
    user_edited: bool = False
