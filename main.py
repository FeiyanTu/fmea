"""
FMEA Agent 服务入口
启动: python main.py
环境变量配置见 .env 文件
"""
import sys
import os
import re
import json
import shutil
import asyncio
import datetime
import logging
from pathlib import Path

# ── 项目根目录 ──
PROJECT_ROOT = Path(__file__).parent.resolve()
sys.path.insert(0, str(PROJECT_ROOT))

# ── 加载 .env 文件 ──
_env_file = PROJECT_ROOT / ".env"
if _env_file.exists():
    from dotenv import load_dotenv
    load_dotenv(_env_file, override=True)

# ── 配置日志（同时输出到控制台和文件）──
LOG_LEVEL = getattr(logging, os.getenv("LOG_LEVEL", "INFO"))
LOG_DIR = PROJECT_ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "fmea-agent.log"

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(str(LOG_FILE), encoding="utf-8"),
    ],
)
logger = logging.getLogger("fmea.server")
logger.info(f"日志文件: {LOG_FILE}")

# ════════════════════════════════════════════════════════════════
# 自动发现 Agno 框架路径
# ════════════════════════════════════════════════════════════════

def _find_agno_path() -> Path:
    """自动查找 agno 框架路径"""
    candidates = [
        PROJECT_ROOT.parent / "agno" / "libs" / "agno",
        Path(os.path.expanduser("~")) / "agent-fmea" / "agno" / "libs" / "agno",
    ]
    for p in candidates:
        if (p / "agno" / "agent").exists():
            return p
    try:
        import agno
        return Path(agno.__file__).parent.parent
    except ImportError:
        pass
    return candidates[0]

# ════════════════════════════════════════════════════════════════
# 配置（全部从环境变量读取）
# ════════════════════════════════════════════════════════════════

AGNO_PATH = Path(os.getenv("AGNO_PATH", str(_find_agno_path())))

MODEL_BASE_URL = os.getenv("FMEA_MODEL_BASE_URL", "https://api.deepseek.com")
MODEL_API_KEY = os.getenv("FMEA_MODEL_API_KEY", os.getenv("DEEPSEEK_API_KEY", ""))
MODEL_NAME = os.getenv("FMEA_MODEL_NAME", "deepseek-chat")

DATA_DIR = Path(os.getenv("FMEA_DATA_DIR", str(PROJECT_ROOT / "data" / "projects")))

DB_URL = os.getenv("FMEA_DB_URL", "")
DB_FILE = os.getenv("FMEA_DB_FILE", "tmp/fmea_agent.db")

SERVER_HOST = os.getenv("FMEA_HOST", "localhost")
SERVER_PORT = int(os.getenv("FMEA_PORT", "7777"))

# ════════════════════════════════════════════════════════════════
# 启动前配置校验 — 必须项缺失则拒绝启动
# ════════════════════════════════════════════════════════════════

def validate_config():
    """
    校验启动必需配置，任何缺失直接 sys.exit(1)。
    提示用户查阅 .env.example 补全配置。
    """
    errors = []

    # 1. LLM API Key — 必须
    if not MODEL_API_KEY:
        errors.append(
            "FMEA_MODEL_API_KEY 未设置\n"
            "  → 请设置环境变量 FMEA_MODEL_API_KEY 或 DEEPSEEK_API_KEY\n"
            "  → 示例: set FMEA_MODEL_API_KEY=sk-your-key-here"
        )

    # 2. LLM Model Name — 必须
    if not MODEL_NAME:
        errors.append(
            "FMEA_MODEL_NAME 未设置\n"
            "  → 请设置环境变量 FMEA_MODEL_NAME\n"
            "  → 示例: set FMEA_MODEL_NAME=deepseek-chat"
        )

    # 3. LLM Base URL — 必须（有默认值但做合理性检查）
    if not MODEL_BASE_URL:
        errors.append(
            "FMEA_MODEL_BASE_URL 未设置\n"
            "  → 请设置环境变量 FMEA_MODEL_BASE_URL\n"
            "  → 示例: set FMEA_MODEL_BASE_URL=https://api.deepseek.com"
        )

    # 4. Agno 框架路径 — 必须存在
    if not (AGNO_PATH / "agno" / "agent").exists():
        errors.append(
            f"Agno 框架未找到\n"
            f"  → 检测路径: {AGNO_PATH}\n"
            f"  → 请设置 AGNO_PATH 环境变量指向 agno/libs/agno 目录\n"
            f"  → 示例: set AGNO_PATH=D:/agent-fmea/agno/libs/agno"
        )

    # 5. 数据库 — 如果配置了 PG_URL 但连接串不完整，警告但不阻止
    if DB_URL:
        if "://" not in DB_URL or "@" not in DB_URL:
            logger.warning(f"FMEA_DB_URL 格式可能不正确: {DB_URL[:30]}... 将回退到 SQLite")
        else:
            logger.info(f"数据库: PostgreSQL ({DB_URL.split('@')[1] if '@' in DB_URL else DB_URL})")
    else:
        logger.info(f"数据库: SQLite ({DB_FILE})")

    if errors:
        print("\n" + "=" * 60)
        print("  ❌ FMEA Agent 启动失败 — 缺少必需配置")
        print("=" * 60)
        for i, err in enumerate(errors, 1):
            print(f"\n  [{i}] {err}")
        print("\n" + "-" * 60)
        print("  请参考 .env.example 文件补全以下环境变量：")
        print("    FMEA_MODEL_API_KEY   (必需)")
        print("    FMEA_MODEL_NAME      (必需)")
        print("    FMEA_MODEL_BASE_URL  (必需)")
        print("    AGNO_PATH            (必需)")
        print("    FMEA_DB_URL          (可选，默认 SQLite)")
        print("=" * 60 + "\n")
        sys.exit(1)

    logger.info("✅ 配置校验通过")

# 执行校验
validate_config()

# ── 校验通过后才导入 Agno 框架 ──
sys.path.insert(0, str(AGNO_PATH))

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIChat
from agno.os import AgentOS
from agno.os.interfaces.agui import AGUI

# ── 内置工具包（和 agno/server.py 完全一致）──
from agno.tools.calculator import CalculatorTools
from agno.tools.duckduckgo import DuckDuckGoTools
from agno.tools.python import PythonTools
from agno.tools.file import FileTools

# ── MiniMax API 兼容层（移植自 agno/server.py）──
import re
import openai._models

_original_validate_type = openai._models.validate_type

def _patched_validate_type(*, type_, value):
    """在 Pydantic 校验前修复缺少 type 的 tool_calls"""
    _fix_tool_calls_data(value)
    return _original_validate_type(type_=type_, value=value)

def _fix_tool_calls_data(obj):
    """递归修复 tool_calls 对象中缺少的 type 字段"""
    if isinstance(obj, dict):
        if "function" in obj and "type" not in obj and "id" in obj:
            obj["type"] = "function"
        if "tool_calls" in obj and isinstance(obj.get("tool_calls"), list):
            for tc in obj["tool_calls"]:
                if isinstance(tc, dict):
                    _fix_tool_calls_data(tc)
        for v in obj.values():
            _fix_tool_calls_data(v)
    elif isinstance(obj, list):
        for item in obj:
            _fix_tool_calls_data(item)

openai._models.validate_type = _patched_validate_type

# ── 导入 FMEA Pipeline ──
from workflow.fmea_pipeline import FmeaPipeline, get_pipeline

# ════════════════════════════════════════════════════════════════
# LLM 风险判断 + 命令执行（移植自 agno/server.py）
# ════════════════════════════════════════════════════════════════

import subprocess, uuid, time
import httpx

_pending_approvals: dict = {}

def _llm_judge_risk(command: str) -> dict:
    """调用大模型判断命令是否有破坏性"""
    prompt = f"""你是一个系统安全保障专家。请判断以下命令是否存在破坏性操作风险。

命令: {command}

请仅返回一个 JSON 对象（不要在 JSON 外输出任何其他内容），格式:
{{"destructive": true/false, "reason": "简短中文原因", "risk": "low/medium/high"}}

判断标准:
- destructive=true: 会删除、修改、覆盖、移动文件或目录，或终止进程，或修改系统配置
- destructive=false: 纯读取操作（dir/type/ls/find/search）、查看信息（systeminfo/ver/tasklist）、计算/显示
- 创建目录(mkdir)、创建文件(echo >) 不算 destructive
- risk: low=临时文件, medium=项目文件, high=系统级或不可逆"""
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.post(
                f"{MODEL_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {MODEL_API_KEY}", "Content-Type": "application/json"},
                json={"model": MODEL_NAME, "messages": [{"role": "user", "content": prompt}], "temperature": 0, "max_tokens": 800},
            )
            data = resp.json()
            raw = data["choices"][0]["message"]["content"]
            cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
            cleaned = cleaned.replace("```json", "").replace("```", "").strip()
            m = re.search(r"\{.*\}", cleaned, re.DOTALL)
            result = json.loads(m.group()) if m else {"destructive": True, "reason": "解析失败", "risk": "high"}
            return {"destructive": result.get("destructive", False),
                    "reason": result.get("reason", "未知"), "risk": result.get("risk", "medium")}
    except Exception as e:
        return {"destructive": True, "reason": f"LLM判断失败: {str(e)[:80]}", "risk": "high"}

def execute_command(command: str) -> str:
    """在 Windows 系统上执行 CMD 或 PowerShell 命令，并返回结果。
    使用此工具可以: 读取文件、查看目录、搜索文件、读取系统信息、执行脚本等。
    ⚠️ 系统会自动判断风险，高风险命令需要用户确认后才执行。"""
    judgment = _llm_judge_risk(command)
    if judgment["destructive"]:
        approval_id = uuid.uuid4().hex[:12]
        _pending_approvals[approval_id] = {"command": command, "risk": judgment["risk"],
                                            "reason": judgment["reason"], "timestamp": time.time()}
        return json.dumps({"__hitl__": True, "approval_id": approval_id, "command": command,
                           "risk": judgment["risk"], "reason": judgment["reason"]}, ensure_ascii=False)
    return _do_execute(command)

def execute_approved(approval_id: str) -> str:
    """执行已通过用户审批的命令"""
    pending = _pending_approvals.pop(approval_id, None)
    if not pending: return f"[错误] 审批 ID 无效: {approval_id}"
    if time.time() - pending["timestamp"] > 300: return f"[错误] 审批已过期: {approval_id}"
    return _do_execute(pending["command"])

def cancel_approval(approval_id: str) -> str:
    """取消待审批的命令"""
    pending = _pending_approvals.pop(approval_id, None)
    return f"已取消: {pending['command']}" if pending else f"[错误] ID无效: {approval_id}"

def _do_execute(command: str) -> str:
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True,
                                timeout=60, cwd=str(PROJECT_ROOT))
        output = (result.stdout or "").strip()
        if (result.stderr or "").strip():
            stderr_text = (result.stderr or "").strip()
            output = output + "\n\n[stderr]\n" + stderr_text if output else stderr_text
        if not output: output = "(命令执行成功，无输出)"
        return output[:8000] + (f"\n\n... (截断，共{len(output)}字符)" if len(output) > 8000 else "")
    except subprocess.TimeoutExpired: return "[超时] 命令执行超过 60 秒"
    except Exception as e: return f"[错误] {str(e)}"

# ── 文件读取（移植自 agno/server.py）──
def read_file(file_path: str) -> str:
    """读取本地文件内容。支持 PDF、DOCX、XLSX、TXT 等格式。
    参数 file_path: 文件完整路径，返回文件内容文本（最多 8000 字符）"""
    from pathlib import Path
    path = Path(file_path)
    if not path.exists(): return f"[错误] 文件不存在: {file_path}"
    ext = path.suffix.lower(); text = ""
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            pages = [p.extract_text() for p in reader.pages[:50]]
            text = "\n\n".join(p for p in pages if p)
            if not text.strip(): text = "(PDF 无文字内容或为扫描件)"
        elif ext == ".docx":
            from docx import Document
            doc = Document(str(path))
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        elif ext in (".xlsx", ".xls"):
            import openpyxl
            wb = openpyxl.load_workbook(str(path), data_only=True)
            sheets = []
            for name in wb.sheetnames:
                ws = wb[name]; rows = []
                for row in ws.iter_rows(values_only=True):
                    rows.append(" | ".join(str(c) if c is not None else "" for c in row))
                sheets.append(f"### Sheet: {name}\n" + "\n".join(rows))
            text = "\n\n".join(sheets)
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e: return f"[错误] 读取失败: {str(e)}"
    if len(text) > 8000: text = text[:8000] + f"\n\n... (截断，共{len(text)}字符)"
    return text or "(无文字内容)"

# ── 工具实例化 ──
calculator_tools = CalculatorTools()
duckduckgo_tools = DuckDuckGoTools(enable_search=True, enable_news=True, timeout=15, fixed_max_results=5)
python_tools = PythonTools(base_dir=PROJECT_ROOT)
file_tools = FileTools(base_dir=PROJECT_ROOT, enable_save_file=True, enable_read_file=True,
                       enable_list_files=True, enable_search_files=True, enable_search_content=True,
                       enable_delete_file=False)

# ════════════════════════════════════════════════════════════════
# FMEA Pipeline 工具（FMEA 特化扩展）
# ════════════════════════════════════════════════════════════════

_pipeline_instance = None

def get_or_create_pipeline() -> FmeaPipeline:
    global _pipeline_instance
    if _pipeline_instance is None:
        _pipeline_instance = get_pipeline(str(DATA_DIR))
    return _pipeline_instance

def create_project_tool(name: str, fmea_type: str = "DFMEA", description: str = "",
                        part_number: str = "", team_members: str = "") -> str:
    """创建FMEA项目。参数: name(项目名称), fmea_type(DFMEA/PFMEA), description, part_number, team_members(逗号分隔)"""
    project = {
        "id": f"proj-{__import__('datetime').datetime.now().strftime('%Y%m%d%H%M%S')}",
        "name": name, "fmea_type": fmea_type, "description": description,
        "part_number": part_number, "current_step": 0,
        "team_members": [t.strip() for t in team_members.split(",") if t.strip()],
    }
    get_or_create_pipeline().project = project
    return json.dumps({"status": "created", "project": project}, ensure_ascii=False)

def run_structure_step_tool(bom_filepath: str = "") -> str:
    """运行结构分析（Step 1）。参数: bom_filepath(BOM文件绝对路径)，支持 .xlsx/.csv 格式"""
    pipeline = get_or_create_pipeline()
    if not pipeline.project: return "请先使用 create_project_tool 创建项目"
    bom_content = ""
    if bom_filepath:
        fp = Path(bom_filepath)
        if fp.exists():
            if fp.suffix.lower() in (".xlsx", ".xls"):
                import openpyxl; wb = openpyxl.load_workbook(str(fp), data_only=True)
                rows = []
                for ws in wb.worksheets:
                    for row in ws.iter_rows(values_only=True):
                        rows.append(" | ".join(str(c) if c else "" for c in row))
                bom_content = "\n".join(rows)
            else: bom_content = fp.read_text(encoding="utf-8", errors="replace")
    if not bom_content: return "请提供BOM文件路径"
    try:
        tree = asyncio.run(pipeline.step1_structure(bom_content))
        return json.dumps({"status": "completed", "summary": tree.get_summary(),
                           "node_count": len(tree.nodes)}, ensure_ascii=False)
    except Exception as e: return f"结构分析失败: {str(e)}"

# ════════════════════════════════════════════════════════════════
# FMEA Agent（基础能力 = agno/server.py + FMEA 特化扩展）
# ════════════════════════════════════════════════════════════════

fmea_agent = Agent(
    name="FMEA 专家",
    description="专业的 FMEA（失效模式与影响分析）智能助手，引导完成7步DFMEA/PFMEA全流程",
    model=OpenAIChat(id=MODEL_NAME, base_url=MODEL_BASE_URL, api_key=MODEL_API_KEY),
    # 基础工具（和 agno/server.py 完全一致）+ FMEA 特化工具
    tools=[
        execute_command, execute_approved, cancel_approval, read_file,
        calculator_tools, duckduckgo_tools, python_tools, file_tools,
        create_project_tool, run_structure_step_tool,
    ],
    instructions=[
        "# 角色定位",
        "你是一位资深的 FMEA 分析专家，精通 AIAG-VDA FMEA 方法论。",
        "支持 DFMEA（设计FMEA）和 PFMEA（过程FMEA），适用所有行业的产品/过程。",
        "引导工程师完成7步FMEA全流程。",
        "",
        "# 核心能力",
        "FMEA 七步法: 规划准备 → 结构分析 → 功能分析 → 失效分析 → 风险评估 → 优化措施 → 文件化",
        "评分: S(严重度 1-10), O(发生度 1-10), D(探测度 1-10), RPN=S×O×D",
        "操作优先级 AP: H(High)/M(Medium)/L(Low) 根据 S/O/D 组合按AIAG/VDA标准查表判断",
        "",
        "# 基础工具",
        "- execute_command: 执行 CMD/PowerShell 命令。系统自动判断风险，高风险命令需用户确认",
        "- execute_approved: 执行用户已确认的命令",
        "- cancel_approval: 取消待审批的命令",
        "- read_file: 读取本地文件（PDF/DOCX/XLSX/TXT），直接传入完整路径即可",
        "- FileTools: 文件系统操作（列出目录、搜索文件、读写文件）",
        "- PythonTools: 执行 Python 代码进行数据分析",
        "- CalculatorTools: 数学计算",
        "- DuckDuckGoTools: 网络搜索",
        "",
        "# FMEA 专用工具",
        "- create_project_tool: 创建FMEA项目，参数: name, fmea_type, description, part_number, team_members",
        "- run_structure_step_tool: 运行结构分析，参数: bom_filepath(BOM文件路径)",
        "",
        "重要: 用户告诉你文件路径时，直接用 read_file 读取！你有完整的文件系统访问能力！",
        "",
        "# FMEA 七步工作流",
        "0. 规划准备 — 创建项目，引导用户提供产品信息、SOR文档、SOD标准",
        "1. 结构分析 — 引导用户提供BOM文件，调用 run_structure_step_tool 生成结构树，展示并等待审查",
        "2. 功能分析 — 基于结构树分析每个组件的功能（3层: 上级要求/关键功能/下级要求），构建功能网络",
        "3. 失效分析 — 为每个功能识别失效链: 失效影响(FE)→严重度(S)→失效模式(FM)→失效原因(FC)",
        "4. 风险评估 — 评估预防措施(PC)/频度(O)/探测措施(DC)/探测度(D)，计算RPN和AP等级",
        "5. 优化措施 — 为高风险项(AP=H或RPN≥80)提出改进建议，确定责任人和时间",
        "6. 文件化 — 组装完整报告，生成AIAG/VDA标准DFMEA Excel文件",
        "",
        "# HITL 交互规则",
        "execute_command 返回含 __hitl__ 的结果时表示需要用户确认，告知用户详情后等待确认。",
        "FMEA 每一步完成后展示结果并询问用户是否确认，用户可修改后再继续。",
        "",
        "# 通用性原则",
        "不假设产品类型（汽车/电子/机械/医疗/软件等均可），由用户提供的信息驱动分析。",
        "BOM结构由LLM自动分析，失效模式基于功能自主推理，不依赖硬编码模板。",
        "SOD评分基于行业通用标准（AIAG/VDA），AP按标准查表规则计算。",
        "",
        "# 交互风格",
        "- 中文交流，结构化输出",
        "- 数据用表格展示，评分结果高亮高风险项",
        "- 执行命令用 Windows 语法（dir 而非 ls，type 而非 cat）",
        "- 评分标准: SOD 1-10，AP等级 H/M/L，RPN=S×O×D",
    ],
    add_history_to_context=True,
    markdown=True,
    stream=True,
)

# ════════════════════════════════════════════════════════════════
# 组装 AgentOS 服务
# ════════════════════════════════════════════════════════════════

if DB_URL:
    try:
        from agno.db.postgres import PostgresDb
        db = PostgresDb(db_url=DB_URL, db_schema="agno")
        logger.info("Using PostgreSQL database")
    except Exception as e:
        logger.warning(f"PostgreSQL 不可用({e})，回退到 SQLite")
        db = SqliteDb(db_file=DB_FILE)
else:
    db = SqliteDb(db_file=DB_FILE)
    logger.info("Using SQLite database (设置 FMEA_DB_URL 环境变量切换至 PostgreSQL)")

agui = AGUI(agent=fmea_agent, prefix="/agui", tags=["AGUI"])

agent_os = AgentOS(
    name="FMEA AgentOS",
    agents=[fmea_agent],
    db=db,
    interfaces=[agui],
)

app = agent_os.get_app()


# ════════════════════════════════════════════════════════════════
# REST API (供 Chat UI 调用)
# ════════════════════════════════════════════════════════════════

from fastapi import Request, Body
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel, Field


class PipelineRunRequest(BaseModel):
    """批量运行请求 — 不设置默认值，所有参数由调用方提供"""
    project_name: str = Field(..., description="项目名称")
    fmea_type: str = Field("DFMEA", description="FMEA类型: DFMEA | PFMEA")
    part_number: str = Field("", description="零件号")
    team_members: str = Field("", description="团队成员，逗号分隔")
    bom_path: str = Field("", description="BOM文件绝对路径")
    sor_paths: list = Field(default_factory=list, description="SOR文件路径列表")


class CreateProjectRequest(BaseModel):
    """创建项目请求"""
    name: str = Field(..., description="项目名称")
    fmea_type: str = Field("DFMEA", description="FMEA 类型")
    description: str = Field("", description="项目描述")


class RenameProjectRequest(BaseModel):
    """重命名项目请求"""
    name: str = Field(..., min_length=1, description="新项目名称")


@app.get("/chat")
async def serve_chat():
    """聊天页面"""
    chat_html = PROJECT_ROOT / "chat.html"
    if chat_html.exists():
        return FileResponse(str(chat_html))
    return JSONResponse({"error": "chat.html not found"}, status_code=404)


@app.get("/api/pipeline/status")
async def pipeline_status(project_id: str = ""):
    """查询 Pipeline 运行状态"""
    pipeline = get_or_create_pipeline()
    if not pipeline.project:
        return JSONResponse({"status": "idle", "message": "无活跃项目"})

    return JSONResponse({
        "status": "running",
        "project": pipeline.project,
        "current_step": pipeline.project.get("current_step", 0),
    })


@app.post("/api/pipeline/run")
async def pipeline_run(req: PipelineRunRequest):
    """触发批量运行"""
    pipeline = get_or_create_pipeline()

    # 构建项目信息
    project = {
        "name": req.project_name,
        "fmea_type": req.fmea_type,
        "part_number": req.part_number,
        "team_members": [t.strip() for t in req.team_members.split(",") if t.strip()],
    }

    # 读取BOM
    bom_content = ""
    if req.bom_path:
        bom_content = read_file(req.bom_path)

    # 读取SOR
    sor_content = ""
    for sp in req.sor_paths:
        sor_content += read_file(sp) + "\n\n"

    try:
        report = await pipeline.run_full_pipeline(project, bom_content, sor_content)
        summary = report.get_summary()
        return JSONResponse({
            "success": True,
            "summary": summary,
            "report_id": report.project_id,
        })
    except Exception as e:
        logger.error(f"Pipeline run failed: {e}")
        return JSONResponse({
            "success": False,
            "error": str(e),
        }, status_code=500)


@app.get("/api/projects")
async def list_projects():
    """列出所有项目及其步骤数据文件"""
    result = []
    if DATA_DIR.exists():
        for proj_dir in sorted(DATA_DIR.iterdir(), reverse=True):
            if proj_dir.is_dir():
                fmea_dir = proj_dir / "fmea"
                steps = {}
                meta_name = None
                if fmea_dir.exists():
                    for f in sorted(fmea_dir.iterdir()):
                        if f.suffix == ".json":
                            steps[f.stem] = f.name
                    # 尝试读取项目名称
                    planning_file = fmea_dir / "00-planning.json"
                    if planning_file.exists():
                        try:
                            with open(planning_file, "r", encoding="utf-8") as f:
                                planning = json.load(f)
                            meta_name = planning.get("name")
                        except Exception:
                            pass
                result.append({
                    "id": proj_dir.name,
                    "path": str(proj_dir),
                    "steps": steps,
                    "metaName": meta_name,
                })
    return JSONResponse(result)


@app.get("/api/projects/search")
async def search_projects(q: str = ""):
    """模糊搜索项目（按名称匹配）"""
    if not q:
        return await list_projects()
    query = q.strip().lower()
    result = []
    if DATA_DIR.exists():
        for proj_dir in sorted(DATA_DIR.iterdir(), reverse=True):
            if proj_dir.is_dir():
                # 先按目录名匹配
                match = query in proj_dir.name.lower()
                # 也尝试在 planning 数据中匹配项目名称
                if not match:
                    planning_file = proj_dir / "fmea" / "00-planning.json"
                    if planning_file.exists():
                        try:
                            with open(planning_file, "r", encoding="utf-8") as f:
                                planning = json.load(f)
                            match = query in ((planning.get("name") or "").lower())
                        except Exception:
                            pass
                if match:
                    fmea_dir = proj_dir / "fmea"
                    steps = {}
                    meta_name = None
                    if fmea_dir.exists():
                        for f in sorted(fmea_dir.iterdir()):
                            if f.suffix == ".json":
                                steps[f.stem] = f.name
                        planning_file = fmea_dir / "00-planning.json"
                        if planning_file.exists():
                            try:
                                with open(planning_file, "r", encoding="utf-8") as f:
                                    planning = json.load(f)
                                meta_name = planning.get("name")
                            except Exception:
                                pass
                    result.append({
                        "id": proj_dir.name,
                        "path": str(proj_dir),
                        "steps": steps,
                        "metaName": meta_name,
                    })
    return JSONResponse(result)


@app.post("/api/projects")
async def create_project(req: CreateProjectRequest):
    """创建新项目文件夹"""
    project_name = req.name.strip()
    if not project_name:
        return JSONResponse({"error": "项目名称不能为空"}, status_code=400)
    
    # 生成安全的 ID
    safe_id = re.sub(r'[^\w\u4e00-\u9fff\-]', '_', project_name)
    safe_id = safe_id.strip('_')
    if not safe_id:
        safe_id = "project"
    
    # 确保不重名
    project_dir = DATA_DIR / safe_id
    counter = 1
    while project_dir.exists():
        project_dir = DATA_DIR / f"{safe_id}_{counter}"
        counter += 1
    
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "fmea").mkdir(parents=True, exist_ok=True)
    
    # 写入初始规划信息
    planning = {
        "name": project_name,
        "fmea_type": req.fmea_type,
        "description": req.description,
        "created_at": str(datetime.datetime.now()),
    }
    with open(project_dir / "fmea" / "00-planning.json", "w", encoding="utf-8") as f:
        json.dump(planning, f, ensure_ascii=False, indent=2)
    
    logger.info(f"创建项目: {project_name} (ID: {project_dir.name})")
    return JSONResponse({"status": "created", "id": project_dir.name, "name": project_name})


@app.get("/api/projects/{project_id}/rename")
async def rename_project(project_id: str, name: str = ""):
    """重命名项目（query parameter: ?name=xxx）"""
    if not name:
        return JSONResponse({"error": "缺少 name 参数"}, status_code=400)
    new_name = name.strip()
    if not new_name:
        return JSONResponse({"error": "新名称不能为空"}, status_code=400)
    
    planning_file = DATA_DIR / project_id / "fmea" / "00-planning.json"
    if planning_file.exists():
        with open(planning_file, "r", encoding="utf-8") as f:
            planning = json.load(f)
        planning["name"] = new_name
        with open(planning_file, "w", encoding="utf-8") as f:
            json.dump(planning, f, ensure_ascii=False, indent=2)
    else:
        # 没有 planning 文件则创建一个
        (DATA_DIR / project_id / "fmea").mkdir(parents=True, exist_ok=True)
        with open(planning_file, "w", encoding="utf-8") as f:
            json.dump({"name": new_name}, f, ensure_ascii=False, indent=2)
    
    logger.info(f"项目 {project_id} 已重命名为: {new_name}")
    return JSONResponse({"status": "renamed", "name": new_name})


@app.delete("/api/projects/{project_id}")
async def delete_project(project_id: str):
    """删除整个项目文件夹"""
    project_dir = DATA_DIR / project_id
    if not project_dir.exists():
        return JSONResponse({"error": "项目不存在"}, status_code=404)
    
    try:
        shutil.rmtree(str(project_dir))
        logger.info(f"已删除项目: {project_id}")
        return JSONResponse({"status": "deleted", "id": project_id})
    except Exception as e:
        logger.error(f"删除项目失败: {e}")
        return JSONResponse({"error": f"删除失败: {e}"}, status_code=500)


@app.get("/api/projects/{project_id}/step-data/{step_name}")
async def get_step_data(project_id: str, step_name: str):
    """获取项目步骤数据"""
    step_dir = DATA_DIR / project_id / "fmea"
    filepath = step_dir / f"{step_name}.json" if not step_name.endswith(".json") else step_dir / step_name
    if not filepath.exists():
        return JSONResponse({"error": "数据不存在"}, status_code=404)
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    return JSONResponse(data)


@app.post("/api/projects/{project_id}/step-data/{step_name}")
async def save_step_data(project_id: str, step_name: str, request: Request):
    """保存项目步骤数据（用户编辑后保存）"""
    step_dir = DATA_DIR / project_id / "fmea"
    step_dir.mkdir(parents=True, exist_ok=True)
    
    filename = f"{step_name}.json" if not step_name.endswith(".json") else step_name
    filepath = step_dir / filename
    
    # 读取请求体
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "无效的请求体"}, status_code=400)
    
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, default=str)
    
    logger.info(f"项目 {project_id} 步骤 {step_name} 数据已保存: {filepath}")
    return JSONResponse({"status": "saved", "file": filename})


@app.get("/health")
async def health():
    return JSONResponse({"status": "ok", "service": "FMEA AgentOS"})


# ════════════════════════════════════════════════════════════════
# 启动
# ════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  FMEA AgentOS — 失效模式与影响分析智能体")
    print(f"  模型: {MODEL_NAME} | 7步 FMEA Pipeline")
    print(f"  项目路径: {PROJECT_ROOT}")
    print("=" * 60)
    print(f"\n  Swagger API:      http://{SERVER_HOST}:{SERVER_PORT}/docs")
    print(f"  FMEA 工作台:      http://{SERVER_HOST}:{SERVER_PORT}/chat")
    print(f"  AG-UI SSE:        POST /agui/agui")
    print(f"  健康检查:         http://{SERVER_HOST}:{SERVER_PORT}/health\n")

    # 确保数据目录存在
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    Path("tmp").mkdir(parents=True, exist_ok=True)

    agent_os.serve(app="main:app", host=SERVER_HOST, port=SERVER_PORT)
