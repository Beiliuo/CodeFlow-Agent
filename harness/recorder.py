"""
Agent Harness 评测层：记录所有工具调用，生成分析报告
"""

import json
import time
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import List
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

console = Console()


@dataclass
class ToolCall:
    timestamp: float
    agent: str
    tool: str
    input: dict
    output: str
    success: bool
    duration_ms: int


@dataclass
class HarnessRecorder:
    task: str = ""
    start_time: float = field(default_factory=time.time)
    calls: List[ToolCall] = field(default_factory=list)

    def record(self, agent: str, tool: str, input: dict,
               output: str, success: bool, duration_ms: int):
        self.calls.append(ToolCall(
            timestamp=time.time(),
            agent=agent,
            tool=tool,
            input=input,
            output=output[:500],
            success=success,
            duration_ms=duration_ms,
        ))

    def summary(self) -> dict:
        total = len(self.calls)
        if total == 0:
            return {"total_calls": 0}

        success_count = sum(1 for c in self.calls if c.success)

        # 按工具统计
        tool_stats = defaultdict(lambda: {"calls": 0, "failures": 0, "avg_ms": []})
        for c in self.calls:
            s = tool_stats[c.tool]
            s["calls"] += 1
            if not c.success:
                s["failures"] += 1
            s["avg_ms"].append(c.duration_ms)

        for t in tool_stats.values():
            ms = t["avg_ms"]
            t["avg_ms"] = round(sum(ms) / len(ms)) if ms else 0

        # 按 Agent 统计
        agent_stats = defaultdict(lambda: {"calls": 0, "failures": 0})
        for c in self.calls:
            s = agent_stats[c.agent]
            s["calls"] += 1
            if not c.success:
                s["failures"] += 1

        total_duration_s = round(time.time() - self.start_time, 1)

        return {
            "task": self.task,
            "total_calls": total,
            "success_rate": round(success_count / total * 100, 1),
            "total_duration_s": total_duration_s,
            "tool_breakdown": dict(tool_stats),
            "agent_breakdown": dict(agent_stats),
            "call_log": [asdict(c) for c in self.calls],
        }

    def print_report(self):
        """在终端打印彩色评测报告"""
        s = self.summary()
        if s["total_calls"] == 0:
            console.print("[dim]（无工具调用记录）[/dim]")
            return

        console.print(Panel(
            f"[bold]任务：[/bold]{s['task']}\n"
            f"[bold]总调用次数：[/bold]{s['total_calls']}  "
            f"[bold]成功率：[/bold]{s['success_rate']}%  "
            f"[bold]耗时：[/bold]{s['total_duration_s']}s",
            title="[bold cyan]Agent Harness 评测报告[/bold cyan]",
            border_style="cyan"
        ))

        # 工具调用明细表
        table = Table(title="工具调用统计", show_header=True, header_style="bold")
        table.add_column("工具", style="cyan")
        table.add_column("调用次数", justify="right")
        table.add_column("失败次数", justify="right")
        table.add_column("成功率", justify="right")
        table.add_column("平均耗时(ms)", justify="right")

        for tool_name, stat in s["tool_breakdown"].items():
            calls = stat["calls"]
            failures = stat["failures"]
            rate = round((calls - failures) / calls * 100) if calls else 0
            color = "green" if rate == 100 else "yellow" if rate >= 50 else "red"
            table.add_row(
                tool_name,
                str(calls),
                str(failures),
                f"[{color}]{rate}%[/{color}]",
                str(stat["avg_ms"]),
            )

        console.print(table)

        # Agent 分工统计
        agent_table = Table(title="Agent 分工统计", show_header=True, header_style="bold")
        agent_table.add_column("Agent", style="magenta")
        agent_table.add_column("工具调用次数", justify="right")
        agent_table.add_column("失败次数", justify="right")

        for agent_name, stat in s["agent_breakdown"].items():
            agent_table.add_row(
                agent_name,
                str(stat["calls"]),
                str(stat["failures"]),
            )

        console.print(agent_table)

    def save_json(self, path: str = "harness_report.json"):
        """保存完整报告到 JSON 文件"""
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.summary(), f, ensure_ascii=False, indent=2)
        console.print(f"[dim]报告已保存至 {path}[/dim]")
