"""
核心 Agent Loop：驱动单个 Agent 与模型交互，直到任务完成
"""

import json
import re
import os
import copy
from openai import OpenAI
from rich.console import Console
from rich.panel import Panel

from tools.registry import execute_tool

console = Console()


def get_client() -> OpenAI:
    return OpenAI(
        api_key=os.getenv("OPENAI_API_KEY", "sk-xxx"),
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
    )


def _safe_parse_args(raw: str) -> tuple:
    """
    解析工具参数 JSON。
    返回 (args_dict, is_valid)。
    is_valid=False 表示 JSON 不完整（被截断）。
    """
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


def _sanitize_assistant_message(msg_dict: dict) -> dict:
    """
    存入历史前，确保所有 tool_call 的 arguments 是合法 JSON。
    被截断的替换为 "{}" 防止下一轮 API 400。
    """
    msg = copy.deepcopy(msg_dict)
    for tc in (msg.get("tool_calls") or []):
        fn = tc.get("function", {})
        try:
            json.loads(fn.get("arguments", "{}"))
        except (json.JSONDecodeError, TypeError):
            fn["arguments"] = "{}"
    return msg


def run_agent(
    task: str,
    system_prompt: str,
    tools_schema: list,
    agent_name: str,
    harness=None,
    max_turns: int = 20,
    safe_mode: bool = True,
) -> str:
    """
    运行单个 Agent 的完整对话循环。
    返回最终的文本输出。
    """
    client = get_client()
    model = os.getenv("MODEL", "gpt-4o")

    messages = [{"role": "user", "content": task}]

    console.print(Panel(
        f"[bold]{agent_name}[/bold] 开始处理任务…",
        border_style="blue", expand=False
    ))

    for turn in range(max_turns):
        # ── 调用模型 ──────────────────────────────────────────────────────────
        kwargs = dict(
            model=model,
            messages=[{"role": "system", "content": system_prompt}] + messages,
            max_tokens=8192,
            temperature=0.2,
        )
        if tools_schema:
            kwargs["tools"] = tools_schema
            kwargs["tool_choice"] = "auto"

        response = client.chat.completions.create(**kwargs)
        msg = response.choices[0].message
        finish_reason = response.choices[0].finish_reason

        # ── 存入历史前先清理截断的 arguments ─────────────────────────────────
        raw_msg_dict = msg.model_dump(exclude_unset=True)
        safe_msg_dict = _sanitize_assistant_message(raw_msg_dict)
        messages.append(safe_msg_dict)

        # ── 打印 assistant 文本输出 ───────────────────────────────────────────
        if msg.content:
            console.print(f"[cyan][{agent_name}][/cyan] {msg.content}")

        # ── 没有工具调用 → 任务完成 ───────────────────────────────────────────
        if finish_reason == "stop" or not msg.tool_calls:
            console.print(f"[green]✓ {agent_name} 完成[/green]\n")
            return msg.content or ""

        # ── 执行工具调用 ─────────────────────────────────────────────────────
        tool_results = []
        for tc in msg.tool_calls:
            tool_name = tc.function.name
            raw_args = tc.function.arguments or ""

            tool_args, is_valid = _safe_parse_args(raw_args)

            console.print(f"  [yellow]→ {tool_name}[/yellow] "
                          f"{json.dumps(tool_args, ensure_ascii=False)[:120]}")

            # 参数被截断：让模型重新生成完整参数
            if not is_valid or not tool_args:
                hint = raw_args[:200] if raw_args else "(空)"
                result_text = (
                    f"ERROR: 工具 '{tool_name}' 的参数 JSON 不完整或为空。\n"
                    f"收到的片段：{hint}…\n"
                    f"请重新调用该工具，提供完整参数。\n"
                    f"提示：如果文件内容很长，请先用 write_file 写入基础骨架，再用 str_replace 分段填充细节。"
                )
                success, duration_ms = False, 0
                console.print(f"    [red]✗[/red] 参数被截断，已通知模型重试")
            else:
                result_text, success, duration_ms = execute_tool(
                    tool_name, tool_args, safe_mode=safe_mode
                )

            if harness:
                harness.record(
                    agent=agent_name,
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

        messages.extend(tool_results)

    console.print(f"[red]⚠ {agent_name} 达到最大轮次 {max_turns}，强制结束[/red]")
    last = messages[-1]
    return last.get("content", "") if isinstance(last, dict) else ""
