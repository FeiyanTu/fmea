"""
FMEA LLM Client — 三层 fallback 安全调用机制
等价于 Java FmeaPipelineService.safeLLMCall()

层级1: Tool Calling (结构化输出)
层级2: Complete + JSON 强约束  
层级3: 抛出异常交由 Agent 处理
"""
import json
import re
import logging
from typing import Optional, Any, Dict

logger = logging.getLogger(__name__)


class LLMClient:
    """LLM 调用客户端，封装三层 fallback 机制"""

    def __init__(self, model_id: str = None,
                 base_url: str = None,
                 api_key: str = None,
                 max_tokens: int = 8192):
        import os
        self.model_id = model_id or os.getenv("FMEA_MODEL_NAME", "deepseek-chat")
        self.base_url = base_url or os.getenv("FMEA_MODEL_BASE_URL", "https://api.deepseek.com")
        self.api_key = api_key or os.getenv("FMEA_MODEL_API_KEY", os.getenv("DEEPSEEK_API_KEY", ""))
        self.max_tokens = max_tokens

    async def call_tool(
        self,
        system_prompt: str,
        user_message: str,
        tools: list,
        tool_choice: str = "auto"
    ) -> Optional[str]:
        """层级1: 使用 tool calling 获取结构化输出"""
        import httpx

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_message})

        payload = {
            "model": self.model_id,
            "messages": messages,
            "tools": tools,
            "tool_choice": tool_choice,
            "max_tokens": self.max_tokens,
            "temperature": 0.1,
        }

        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            data = resp.json()

            choice = data["choices"][0]
            msg = choice.get("message", {})

            # Check for tool calls
            tool_calls = msg.get("tool_calls", [])
            if tool_calls:
                func = tool_calls[0].get("function", {})
                args_str = func.get("arguments", "{}")
                return args_str

            # Check for direct content (some models return JSON directly)
            content = msg.get("content", "")
            if content:
                return content

            return None

    async def call_complete(
        self,
        system_prompt: str,
        user_message: str,
        force_json: bool = True
    ) -> Optional[str]:
        """层级2: 使用 complete 模式 + JSON 强约束"""
        import httpx

        full_system = system_prompt
        if force_json:
            full_system += "\n\n重要：你必须以纯JSON格式输出，不要加任何markdown代码块标记（不要```json```）。"

        messages = [
            {"role": "system", "content": full_system},
            {"role": "user", "content": user_message},
        ]

        payload = {
            "model": self.model_id,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }

        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            data = resp.json()
            return data["choices"][0]["message"]["content"]

    async def safe_call(
        self,
        system_prompt: str,
        user_message: str,
        tools: Optional[list] = None,
        probe_key: Optional[str] = None,
        fallback_to_complete: bool = True
    ) -> str:
        """
        安全 LLM 调用：三层 fallback

        Args:
            system_prompt: 系统提示词
            user_message: 用户消息
            tools: tool calling 工具定义（可选）
            probe_key: 探测关键字，用于判断 tool calling 结果是否有效
            fallback_to_complete: 是否在 tool call 失败后回退到 complete

        Returns:
            LLM 返回的原始文本

        Raises:
            RuntimeError: 三层调用均失败
        """
        # 层级1: Tool Calling
        if tools:
            try:
                result = await self.call_tool(system_prompt, user_message, tools)
                if result and (probe_key is None or probe_key in result):
                    logger.info(f"[LLM] Tool call success, length={len(result)}")
                    return result
                logger.warning(f"[LLM] Tool call returned empty or invalid result")
            except Exception as e:
                logger.warning(f"[LLM] Tool call failed: {e}")

        # 层级2: Complete + JSON 强约束
        if fallback_to_complete:
            try:
                result = await self.call_complete(system_prompt, user_message, force_json=True)
                if result:
                    logger.info(f"[LLM] Fallback complete success, length={len(result)}")
                    return result
            except Exception as e:
                logger.warning(f"[LLM] Fallback complete failed: {e}")

        # 层级3: 抛出异常
        raise RuntimeError("LLM调用失败(toolCall+complete)，请检查LLM服务或重试")

    def extract_json(self, text: str) -> dict:
        """从LLM输出中提取JSON对象"""
        # 去除markdown代码块
        text = re.sub(r"```(?:json)?\s*", "", text)
        text = re.sub(r"```\s*$", "", text)
        text = text.strip()

        # 尝试直接解析
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 用正则提取第一个JSON对象/数组
        # 先尝试提取数组
        array_match = re.search(r"\[.*\]", text, re.DOTALL)
        if array_match:
            try:
                return json.loads(array_match.group())
            except json.JSONDecodeError:
                pass

        # 再尝试提取对象
        obj_match = re.search(r"\{.*\}", text, re.DOTALL)
        if obj_match:
            try:
                return json.loads(obj_match.group())
            except json.JSONDecodeError:
                pass

        raise ValueError(f"无法从LLM输出中提取JSON: {text[:200]}...")


# 全局单例
_default_client: Optional[LLMClient] = None


def get_llm_client() -> LLMClient:
    global _default_client
    if _default_client is None:
        _default_client = LLMClient()
    return _default_client
