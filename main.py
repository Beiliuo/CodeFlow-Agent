#!/usr/bin/env python3
"""
轻量级多智能体 Coding Agent CLI

python main.py                  # 智能模式（自动判断用对话还是流水线）
python main.py --pipeline "任务" # 强制流水线
python main.py --chat "任务"     # 强制对话
python main.py --plan-only "任务"# 只看规划
python main.py --no-safe        # 跳过 shell 确认
"""

import sys
import os
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule

load_dotenv()
console = Console()

BANNER = """\
[bold cyan]╔══════════════════════════════════════════╗
║   轻量级多智能体 Coding Agent CLI       ║
╚══════════════════════════════════════════╝[/bold cyan]
[dim]Agent 会自动判断任务复杂度，简单任务直接回答，复杂任务走三阶段流水线。
特殊命令：[bold]reset[/bold] 清空历史  [bold]report[/bold] 查看评测报告  [bold]exit[/bold] 退出[/dim]
"""

MODE_LABELS = {
    "CHAT":     "[bold green]对话模式[/bold green]",
    "PIPELINE": "[bold magenta]流水线模式[/bold magenta]",
}


def setup_workspace():
    workspace = os.path.abspath(os.getenv("WORKSPACE", "../workspace"))
    os.makedirs(workspace, exist_ok=True)
    os.chdir(workspace)
    console.print(f"[dim]📁 工作目录：{workspace}[/dim]\n")


def check_api_key():
    if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") == "sk-xxx":
        console.print("[red]⚠ 请先在 .env 中填写 OPENAI_API_KEY[/red]")
        sys.exit(1)


def run_interactive(safe_mode: bool):
    """智能交互模式：每条消息自动路由到对话 or 流水线"""
    from agent.chat import ChatAgent
    from agent.router import classify_task
    from agent.pipeline import run_pipeline
    from harness.recorder import HarnessRecorder

    harness = HarnessRecorder(task="会话")
    chat_agent = ChatAgent(safe_mode=safe_mode, harness=harness)

    console.print("[bold]已就绪，请输入任务：[/bold]\n")

    while True:
        try:
            user_input = input("你: ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Bye![/dim]")
            break

        if not user_input:
            continue

        # ── 特殊命令 ──────────────────────────────────────────────
        if user_input.lower() in {"exit", "quit", "q"}:
            console.print("[dim]Bye![/dim]")
            break
        if user_input.lower() == "reset":
            chat_agent.reset()
            harness = HarnessRecorder(task="会话")
            chat_agent.harness = harness
            console.print("[dim]✓ 已开始新会话[/dim]\n")
            continue
        if user_input.lower() == "history":
            chat_agent.show_history()
            continue
        if user_input.lower() == "report":
            harness.print_report()
            continue

        # ── 自动路由 ──────────────────────────────────────────────
        # 如果对话已有历史（追问阶段），直接走对话，不再分类
        if chat_agent.history:
            mode, reason = "CHAT", "延续上下文"
        else:
            mode, reason = classify_task(user_input)

        console.print(f"[dim]→ {MODE_LABELS[mode]}  {reason}[/dim]")

        if mode == "PIPELINE":
            # 流水线结束后，把结果摘要注入对话历史，后续追问能衔接
            result = run_pipeline(task=user_input, harness=harness, safe_mode=safe_mode)
            verdict = result.get("verdict", "?")
            summary = f"[流水线完成，结果：{verdict}]\n执行摘要：{result.get('execution', '')[:600]}"
            # 把任务和结果作为一轮对话记录，方便后续追问
            chat_agent.history.append({"role": "user", "content": user_input})
            chat_agent.history.append({"role": "assistant", "content": summary})
            color = {"PASS": "green", "FAIL": "red", "PARTIAL": "yellow"}.get(verdict, "white")
            console.print(Rule(f"[{color}]流水线结果：{verdict}[/{color}]"))
        else:
            chat_agent.chat(user_input)

        print()


def main():
    console.print(BANNER)
    check_api_key()
    setup_workspace()

    args = sys.argv[1:]
    force_pipeline = "--pipeline" in args
    force_chat = "--chat" in args
    plan_only = "--plan-only" in args
    safe_mode = "--no-safe" not in args
    args = [a for a in args if not a.startswith("--")]
    task = " ".join(args).strip()

    if plan_only and task:
        from agent.loop import run_agent
        from agent.pipeline import PLANNER_SYSTEM
        result = run_agent(task=task, system_prompt=PLANNER_SYSTEM,
                           tools_schema=[], agent_name="Planner",
                           max_turns=3, safe_mode=safe_mode)
        console.print(Panel(result, title="执行计划", border_style="purple"))

    elif force_pipeline and task:
        from agent.pipeline import run_pipeline
        from harness.recorder import HarnessRecorder
        harness = HarnessRecorder(task=task)
        run_pipeline(task=task, harness=harness, safe_mode=safe_mode)
        harness.print_report()

    elif force_chat and task:
        from agent.chat import ChatAgent
        agent = ChatAgent(safe_mode=safe_mode)
        agent.chat(task)

    else:
        run_interactive(safe_mode)


if __name__ == "__main__":
    main()
