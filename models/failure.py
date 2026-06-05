"""Failure Analysis Models - maps to Java FmeaModels.FailureMode / FailureAnalysis"""
from typing import List, Optional
from pydantic import BaseModel, Field


class FailureMode(BaseModel):
    """单条失效链 (FE → S → FM → FC)"""
    id: str = ""
    node_id: str
    node_name: str
    failure_effect: str = ""  # 对上一级/最终用户的失效影响(FE)
    severity: int = 4  # 严重度 S (1-10)
    failure_mode: str = ""  # 关注要素的失效模式(FM)
    failure_cause: str = ""  # 下一级要素的失效原因(FC)
    llm_generated: bool = True
    user_modified: bool = False


class FailureAnalysis(BaseModel):
    """完整失效分析"""
    items: List[FailureMode] = Field(default_factory=list)
    llm_raw_output: str = ""
    user_edited: bool = False

    def get_high_severity(self, threshold: int = 7) -> List[FailureMode]:
        return [f for f in self.items if f.severity >= threshold]
