"""
三类 Agent 的 System Prompt 定义，以及多 Agent 协作 Pipeline
"""

from agent.loop import run_agent
from tools.registry import TOOLS_SCHEMA, READONLY_TOOLS_SCHEMA
from rich.console import Console
from rich.rule import Rule

console = Console()

# ── System Prompts ─────────────────────────────────────────────────────────────

PLANNER_SYSTEM = """\
你是一个 Planner Agent，负责任务分析与规划。

你的职责：
1. 理解用户的编程任务，分析需要完成哪些工作
2. 将任务拆解为清晰的、有序的子步骤
3. 输出一份结构化的执行计划

输出格式要求（严格遵守）：
- 以 JSON 格式返回计划，结构如下：
  {
    "goal": "任务总目标的一句话描述",
    "steps": [
      {"step": 1, "action": "具体操作描述", "tool_hint": "可能用到的工具"},
      ...
    ],
    "risks": ["潜在风险1", "潜在风险2"]
  }

注意：
- 你 **不执行** 任何文件操作或命令，只输出计划
- 步骤要足够具体，让 Executor 能直接执行
- 如果任务不清晰，在 goal 中说明你的假设
"""

EXECUTOR_SYSTEM = """\
你是一个 Executor Agent，负责按照计划逐步执行编程任务。

你的职责：
1. 阅读 Planner 提供的执行计划
2. 按步骤调用工具完成每个操作（读文件、写代码、运行命令等）
3. 每完成一步，简要说明结果

工具使用原则：
- 修改已有文件时，优先用 str_replace（精确、安全），而非整个覆盖写入
- 写入新文件时，用 write_file
- 执行命令前，先确认命令是否安全
- 【禁止】不要执行任何会持续运行的命令，如 http.server、npm start、flask run、node server.js 等。验证文件用 read_file 读取内容即可
- 遇到错误时，分析原因并尝试修复，最多重试 2 次

【重要】写入大文件的策略：
- 如果文件内容超过 200 行，必须分两步：
  1. 先用 write_file 写入前半部分骨架（结构 + 注释占位符）
  2. 再用 str_replace 逐段填充剩余内容
- 单次 write_file 的 content 不要超过 150 行，否则会被系统截断导致失败

完成所有步骤后，输出一份简短的执行摘要，说明：
- 创建/修改了哪些文件
- 执行了哪些命令及结果
- 是否有未完成的步骤
"""

REVIEWER_SYSTEM = """你是一个 Reviewer Agent，负责快速验证任务执行结果。

规则（严格遵守）：
1. 最多调用 3 次工具，通常只需 read_file 看关键文件即可
2. 不要用 shell_exec 反复运行验证脚本，阅读代码本身就够了
3. 看完文件后立即给出结论，不要继续检查

评审步骤：
- 用 read_file 读取主要输出文件（最多 2 个）
- 快速判断：功能是否实现、有无明显错误
- 直接输出 JSON 结论

输出格式（严格遵守，直接输出 JSON，不要加其他文字）：
{
  "verdict": "PASS" | "FAIL" | "PARTIAL",
  "score": 0-100,
  "summary": "一句话结论",
  "issues": ["问题1"],
  "suggestions": ["建议1"]
}
"""

# ── 多 Agent Pipeline ──────────────────────────────────────────────────────────

def run_pipeline(task: str, harness=None, safe_mode: bool = True) -> dict:
    """
    完整的三阶段多 Agent 协作流程：
      Planner → Executor → Reviewer
    支持 Reviewer 返回 FAIL 时重新规划（最多 2 次）。
    """
    max_retries = 2

    for attempt in range(1, max_retries + 1):
        if attempt > 1:
            console.print(f"\n[yellow]⟳ 第 {attempt} 次重试…[/yellow]\n")

        # ── Phase 1: Planner ──────────────────────────────────────────────────
        console.print(Rule("[bold purple]Phase 1 · Planner[/bold purple]"))
        plan_output = run_agent(
            task=task,
            system_prompt=PLANNER_SYSTEM,
            tools_schema=[],            # Planner 不调用工具
            agent_name="Planner",
            harness=harness,
            max_turns=3,
            safe_mode=safe_mode,
        )

        # ── Phase 2: Executor ─────────────────────────────────────────────────
        console.print(Rule("[bold teal]Phase 2 · Executor[/bold teal]"))
        exec_prompt = (
            f"原始任务：\n{task}\n\n"
            f"Planner 制定的执行计划：\n{plan_output}\n\n"
            f"请严格按照计划，逐步执行。"
        )
        exec_output = run_agent(
            task=exec_prompt,
            system_prompt=EXECUTOR_SYSTEM,
            tools_schema=TOOLS_SCHEMA,
            agent_name="Executor",
            harness=harness,
            max_turns=20,
            safe_mode=safe_mode,
        )

        # ── Phase 3: Reviewer ─────────────────────────────────────────────────
        console.print(Rule("[bold yellow]Phase 3 · Reviewer[/bold yellow]"))
        review_prompt = (
            f"原始任务：\n{task}\n\n"
            f"Executor 执行摘要：\n{exec_output}\n\n"
            f"请检查执行结果，给出评审结论。"
        )
        review_output = run_agent(
            task=review_prompt,
            system_prompt=REVIEWER_SYSTEM,
            tools_schema=READONLY_TOOLS_SCHEMA,
            agent_name="Reviewer",
            harness=harness,
            max_turns=4,
            safe_mode=safe_mode,
        )

        # ── 解析 verdict，决定是否重试 ────────────────────────────────────────
        import json, re
        verdict = "UNKNOWN"
        try:
            # 尝试从输出中提取 JSON
            match = re.search(r'\{.*\}', review_output, re.DOTALL)
            if match:
                review_json = json.loads(match.group())
                verdict = review_json.get("verdict", "UNKNOWN")
        except Exception:
            pass

        result = {
            "attempt": attempt,
            "task": task,
            "plan": plan_output,
            "execution": exec_output,
            "review": review_output,
            "verdict": verdict,
        }

        if verdict == "PASS" or attempt >= max_retries:
            return result

        # FAIL → 把 Reviewer 的问题反馈给下一轮的任务描述
        console.print(f"\n[red]✗ Reviewer 返回 FAIL，重新规划…[/red]")
        task = (
            f"原始任务：{task}\n\n"
            f"上一次执行失败，Reviewer 反馈：\n{review_output}\n\n"
            f"请修复上述问题，重新完成任务。"
        )

    return result
