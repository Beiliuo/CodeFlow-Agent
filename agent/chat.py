"""
对话式 Agent：维护跨轮次的完整对话历史，支持多轮连续交互。
这是对话模式的核心，取代单次 pipeline。
"""

import json
import re
import os
import copy
from openai import OpenAI
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule

from tools.registry import execute_tool, TOOLS_SCHEMA

console = Console()

CHAT_SYSTEM = """\
你是一个专业的 Coding Agent，可以帮助用户完成各种编程任务。

你的能力：
- 读写文件、编辑代码（str_replace 精确修改）
- 执行 shell 命令（如运行测试）
- 搜索代码内容（grep_search）
- 列出目录结构（list_dir）

工作原则：
1. 每次修改前先用 read_file 了解现有内容，不要凭空假设
2. 修改已有文件优先用 str_replace，不要整个覆盖
3. 写大文件（>150行）时分批写：先写骨架，再用 str_replace 填充
4. 禁止执行持续运行的命令（如 http.server、npm start 等）
5. 完成操作后简要告知用户做了什么

你记得整个对话历史，用户说"刚才那个文件"、"把颜色改成红色"你都能理解上下文。
"""


def _safe_parse_args(raw: str) -> tuple:
    if not raw or not raw.strip():
        return {}, False
    try:
        result = json.loads(raw)
        return (result if isinstance(result, dict) else {}), True
    except json.JSONDecodeError:
        pass
    m = re.search(r'\{.*\}', raw, re.DOTALL)
    if m:
        try:
            result = json.loads(m.group())
            return (result if isinstance(result, dict) else {}), True
        except json.JSONDecodeError:
            pass
    return {}, False


def _sanitize_msg(msg_dict: dict) -> dict:
    msg = copy.deepcopy(msg_dict)
    for tc in (msg.get("tool_calls") or []):
        fn = tc.get("function", {})
        try:
            json.loads(fn.get("arguments", "{}"))
        except (json.JSONDecodeError, TypeError):
            fn["arguments"] = "{}"
    return msg


class ChatAgent:
    """
    持久对话 Agent。
    self.history 保存完整的多轮对话，跨用户输入一直存在。
    """

    def __init__(self, safe_mode: bool = True, harness=None):
        self.client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY", "sk-xxx"),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        )
        self.model = os.getenv("MODEL", "gpt-4o")
        self.safe_mode = safe_mode
        self.harness = harness
        self.history = []          # ← 跨轮次持久保存
        self.turn_count = 0

    def _call_model(self):
        return self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": CHAT_SYSTEM}] + self.history,
            tools=TOOLS_SCHEMA,
            tool_choice="auto",
            max_tokens=8192,
            temperature=0.2,
        )

    def chat(self, user_input: str) -> str:
        """
        处理一条用户输入，返回 Agent 的最终文字回复。
        内部自动处理多次工具调用循环，直到 Agent 准备好回复用户。
        """
        self.turn_count += 1
        self.history.append({"role": "user", "content": user_input})

        max_tool_rounds = 20
        for _ in range(max_tool_rounds):
            response = self._call_model()
            msg = response.choices[0].message
            finish_reason = response.choices[0].finish_reason

            # 存入历史（清理截断的 arguments）
            self.history.append(_sanitize_msg(msg.model_dump(exclude_unset=True)))

            # 打印 Agent 的文字输出
            if msg.content:
                console.print(f"\n[bold cyan]Agent[/bold cyan] {msg.content}")

            # 没有工具调用 → 这轮结束，等待用户下一条输入
            if finish_reason == "stop" or not msg.tool_calls:
                return msg.content or ""

            # 执行工具调用
            tool_results = []
            for tc in msg.tool_calls:
                tool_name = tc.function.name
                raw_args = tc.function.arguments or ""
                tool_args, is_valid = _safe_parse_args(raw_args)

                console.print(f"  [yellow]→ {tool_name}[/yellow] "
                              f"{json.dumps(tool_args, ensure_ascii=False)[:120]}")

                if not is_valid or not tool_args:
                    result_text = (
                        f"ERROR: 工具 '{tool_name}' 参数被截断。\n"
                        f"片段：{raw_args[:200]}\n"
                        f"请重新调用，如内容较长请分批写入。"
                    )
                    success, duration_ms = False, 0
                    console.print(f"    [red]✗[/red] 参数截断，通知模型重试")
                else:
                    result_text, success, duration_ms = execute_tool(
                        tool_name, tool_args, safe_mode=self.safe_mode
                    )

                if self.harness:
                    self.harness.record(
                        agent="ChatAgent",
                        tool=tool_name,
                        input=tool_args,
                        output=result_text,
                        success=success,
                        duration_ms=duration_ms,
                    )

                status = "[green]✓[/green]" if success else "[red]✗[/red]"
                console.print(f"    {status} {result_text[:200]}")

                tool_results.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result_text,
                })

            self.history.extend(tool_results)

        return "（已达到最大工具调用次数）"

    def reset(self):
        """清空对话历史，开始全新会话"""
        self.history = []
        self.turn_count = 0
        console.print("[dim]对话历史已清空[/dim]")

    def show_history(self):
        """打印对话轮次摘要"""
        console.print(f"\n[dim]当前对话共 {len(self.history)} 条消息，{self.turn_count} 轮交互[/dim]")
