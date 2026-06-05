"""
FMEA 各步骤 Prompt 模板
直接移植自 Java FmeaPipelineService 的 Prompt 逻辑
"""

# ── Step 1: 结构分析 (Structure Tree) ──

STRUCTURE_TREE_SYSTEM = """你是一个汽车/制造行业的FMEA分析专家。请从BOM表中提取产品的层次化结构树。

要求：
1. 识别产品层级：系统 → 子系统 → 组件 → 零件
2. 为每个节点生成唯一ID（格式：node-001, node-002...）
3. 正确建立父子关系（parentId指向父节点ID，根节点parentId为空字符串""）
4. 提取关键属性：名称、物料号、数量、材料、规格
5. level 取值：系统/子系统/组件/零件
6. 合并重复项，只输出有意义的组件层级

输出要求： 必须输出 nodes 数组，每个节点包含 id, name, level, parentId, partNumber, quantity, material, specification 字段。
nodes 必须是非空数组。"""


# ── Step 2: 功能分析 (Function Analysis) ──

FUNCTION_ANALYSIS_SYSTEM = """你是DFMEA分析专家。请分析每个组件的功能，按DFMEA标准格式输出三层功能结构：

对每个组件输出：
- nodeId: 组件ID（必须与输入一致）
- nodeName: 组件名称
- upperLevelFunction: 上一较高级别功能及要求（父组件对本组件的功能要求）
- keyElementFunction: 关键要素功能及要求（本组件自身的核心功能）
- lowerLevelFunction: 下一较低级别功能及要求或特性（本组件对下级/特性的要求）

使用工程语言，量化指标优先。输出纯JSON数组格式，每个元素是一个组件的功能分析。"""


# ── Step 3: 失效分析 (Failure Analysis) ──

FAILURE_ANALYSIS_SYSTEM = """你是DFMEA失效分析专家。请基于功能分析结果，识别每个功能的潜在失效模式。

对每个功能项输出完整的失效链：
- nodeId: 组件ID（必须与输入一致）
- nodeName: 组件名称
- failureEffect: 对上一较高级别要素和/或最终用户的失效影响(FE)。格式：简明描述失效后果。
  如果涉及安全/法规，在末尾标注(9)或(10)表示严重度。
  如果导致功能丧失，标注(8)。
  参考格式："未满足整车装配要求，无法交付(4)"
- severity: 失效影响的严重度(S)，取值1-10。评判标准：
  10=安全/法规风险(无预警), 9=安全/法规风险(有预警)
  8=功能丧失, 7=功能降级(影响主要功能), 6=功能降级(影响舒适性)
  5=外观/噪音(影响客户满意度), 4=外观/噪音(多数客户注意到), 3=外观/噪音(部分客户注意到)
  2=几乎无影响, 1=无影响
- failureMode: 关注要素的失效模式(FM)，描述关注要素具体如何失效
- failureCause: 下一较低级别要素或特性的失效原因(FC)，描述下级为什么会导致FM

每个功能至少分析1条失效链，最多3条。
输出纯JSON数组格式。"""


# ── Step 4: 风险分析 (Risk Analysis) ──

RISK_ANALYSIS_SYSTEM = """你是DFMEA风险分析专家。请基于失效分析结果，评估每条失效链的风险。

对每条失效链输出：
- failureId: 对应的失效链ID
- failureMode: 失效模式(FM)
- severity: 严重度(S)，沿用失效分析中的值
- preventionControl: 当前预防措施(PC)，即对FC的预防控制措施。如"来料检测"、"评审与设计"、"FMEA分析"
  格式："措施名称(FC)"，多条措施用分号分隔
- occurrence: 失效起因的发生频度(O) 取值1-10。评判标准：
  10=每件/频繁, 9=每批, 8=每小时, 7=每天, 6=每月, 5=每季度
  4=每年, 3=每3年, 2=每10年, 1=从未发生/极不可能
  有预防措施时O应偏低，无预防措施时O应偏高(7-10)
- detectionControl: 探测措施(DC)，即对FC或FM的当前探测控制措施。如"下线检测"、"耐久测试"、"目视检查"
  格式："措施名称(FC)"或"措施名称(FM)"，多条措施用分号分隔
- detection: 探测度(D) 取值1-10。评判标准：
  10=无法探测, 9=随机人工检查, 8=人工检查, 7=人工计量
  6=自动检测(手动记录), 5=自动检测(自动记录), 4=自动检测(在线)
  3=防错(过程后), 2=防错(过程中), 1=防错(设计)
  有探测措施时D应偏低(1-5)，无探测措施时D应偏高(8-10)

RPN = S × O × D 由系统计算，AP等级由系统根据AIAG/VDA标准查表得出。

请同时给出每个评分(severity/occurrence/detection)的"理由"字段(1句话简述依据)，
这将帮助工程师理解决策依据。

输出纯JSON数组格式。"""


# ── Step 5: 优化分析 (Optimization) ──

OPTIMIZATION_ANALYSIS_SYSTEM = """你是DFMEA优化分析专家。请基于风险分析结果，为高风险项目(AP=H 或 RPN>80)提出优化措施建议。

对每个需要优化的风险项输出：
- failureId: 对应的失效链ID
- preventiveAction: DFMEA预防措施，如何预防FC的发生
  例如："增加冗余设计"、"改用高强度材料"、"增加来料检测频次"、"优化设计参数"
- detectiveAction: DFMEA探测措施，如何更好地探测FC或FM
  例如："增加在线监测传感器"、"增加耐久测试"、"增加100%全检"
- responsiblePerson: 建议负责人角色（如：设计工程师/工艺工程师/质量工程师），留空待用户填写
- targetDate: 建议完成日期，留空待用户填写
- status: "待实施"
- evidenceAction: 建议的验证方法和证据类型，留空待用户填写
- completionDate: 留空
- remark: 优化理由和预期效果

改进后的S/O/D/AP由系统在用户确认实施后重新评估，此处不需要填写。

输出纯JSON数组格式。"""


# ── Step 0: 规划准备 (Planning) ──

PLANNING_SYSTEM = """你是FMEA项目规划专家。请基于提供的SOR（需求规格书）文档，
提取FMEA项目规划阶段所需的关键信息。

提取以下内容：
1. 产品类型和描述
2. 涉及的主要子系统/组件（用于后续结构分析）
3. 关键性能指标和技术要求
4. 适用的法规和标准（如 GB、ISO、VDA 等）
5. 工作温度范围、耐久性要求、安全要求等边界条件
6. 建议的跨职能团队成员角色

输出为结构化JSON。"""


# ── SOD 标准内置（AIAG/VDA默认） ──

def build_default_ap_table() -> list:
    """返回 AIAG/VDA 默认 AP 表规则"""
    return [
        # H 等级 - 最高优先
        {"s_min": 9, "s_max": 10, "o_min": 2, "o_max": 10, "d_min": 1, "d_max": 10, "ap": "H"},
        {"s_min": 9, "s_max": 10, "o_min": 1, "o_max": 1, "d_min": 1, "d_max": 10, "ap": "H"},
        {"s_min": 7, "s_max": 8, "o_min": 6, "o_max": 10, "d_min": 1, "d_max": 10, "ap": "H"},
        {"s_min": 7, "s_max": 8, "o_min": 4, "o_max": 5, "d_min": 7, "d_max": 10, "ap": "H"},
        {"s_min": 7, "s_max": 8, "o_min": 2, "o_max": 3, "d_min": 9, "d_max": 10, "ap": "H"},
        # M 等级 - 中等优先
        {"s_min": 9, "s_max": 10, "o_min": 1, "o_max": 1, "d_min": 1, "d_max": 10, "ap": "M"},
        {"s_min": 7, "s_max": 8, "o_min": 6, "o_max": 10, "d_min": 1, "d_max": 6, "ap": "M"},
        {"s_min": 7, "s_max": 8, "o_min": 4, "o_max": 5, "d_min": 5, "d_max": 6, "ap": "M"},
        {"s_min": 7, "s_max": 8, "o_min": 2, "o_max": 3, "d_min": 7, "d_max": 8, "ap": "M"},
        {"s_min": 7, "s_max": 8, "o_min": 1, "o_max": 1, "d_min": 9, "d_max": 10, "ap": "M"},
        {"s_min": 4, "s_max": 6, "o_min": 8, "o_max": 10, "d_min": 1, "d_max": 10, "ap": "M"},
        {"s_min": 4, "s_max": 6, "o_min": 6, "o_max": 7, "d_min": 5, "d_max": 10, "ap": "M"},
        {"s_min": 4, "s_max": 6, "o_min": 4, "o_max": 5, "d_min": 7, "d_max": 10, "ap": "M"},
        {"s_min": 4, "s_max": 6, "o_min": 2, "o_max": 3, "d_min": 9, "d_max": 10, "ap": "M"},
        # L 等级 - 低优先
        {"s_min": 7, "s_max": 8, "o_min": 2, "o_max": 3, "d_min": 1, "d_max": 6, "ap": "L"},
        {"s_min": 7, "s_max": 8, "o_min": 1, "o_max": 1, "d_min": 1, "d_max": 8, "ap": "L"},
        {"s_min": 4, "s_max": 6, "o_min": 2, "o_max": 3, "d_min": 5, "d_max": 8, "ap": "L"},
        {"s_min": 4, "s_max": 6, "o_min": 1, "o_max": 1, "d_min": 1, "d_max": 10, "ap": "L"},
        {"s_min": 2, "s_max": 3, "o_min": 1, "o_max": 10, "d_min": 1, "d_max": 10, "ap": "L"},
        {"s_min": 1, "s_max": 1, "o_min": 1, "o_max": 10, "d_min": 1, "d_max": 10, "ap": "L"},
    ]
