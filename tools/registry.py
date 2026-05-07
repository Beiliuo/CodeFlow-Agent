"""
工具注册表：定义所有工具的 schema 和执行函数
"""

import os
import subprocess
import time
from pathlib import Path

# ── 工具执行函数 ────────────────────────────────────────────────────────────────

def _read_file(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except Exception as e:
        return f"ERROR: {e}"


def _write_file(path: str, content: str) -> str:
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"OK: wrote {len(content)} chars to {path}"
    except Exception as e:
        return f"ERROR: {e}"


def _str_replace(path: str, old_str: str, new_str: str) -> str:
    try:
        content = Path(path).read_text(encoding="utf-8")
        count = content.count(old_str)
        if count == 0:
            return "ERROR: old_str not found in file"
        if count > 1:
            return f"ERROR: old_str found {count} times, must be unique"
        Path(path).write_text(content.replace(old_str, new_str, 1), encoding="utf-8")
        return f"OK: replaced 1 occurrence in {path}"
    except Exception as e:
        return f"ERROR: {e}"


def _list_dir(path: str = ".") -> str:
    try:
        entries = []
        for p in sorted(Path(path).iterdir()):
            prefix = "📁" if p.is_dir() else "📄"
            entries.append(f"{prefix} {p.name}")
        return "\n".join(entries) if entries else "(empty directory)"
    except Exception as e:
        return f"ERROR: {e}"


def _grep_search(pattern: str, path: str = ".", file_glob: str = "*.py") -> str:
    try:
        result = subprocess.run(
            ["grep", "-rn", "--include", file_glob, pattern, path],
            capture_output=True, text=True, timeout=10
        )
        out = result.stdout.strip()
        return out[:3000] if out else "No matches found"
    except Exception as e:
        return f"ERROR: {e}"


def _shell_exec(command: str, safe_mode: bool = True) -> str:
    if safe_mode:
        answer = input(f"\n[CONFIRM] Run command: {command}\n  Proceed? (y/n): ").strip().lower()
        if answer != "y":
            return "CANCELLED by user"
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=30
        )
        output = (result.stdout + result.stderr).strip()
        return output[:3000] if output else "(no output)"
    except subprocess.TimeoutExpired:
        return "ERROR: command timed out (30s)"
    except Exception as e:
        return f"ERROR: {e}"


# ── 工具 Schema（OpenAI function calling 格式）─────────────────────────────────

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取文件内容",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径"}
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "写入或创建文件（覆盖全部内容）",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径"},
                    "content": {"type": "string", "description": "写入内容"}
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "str_replace",
            "description": "精确替换文件中唯一出现的字符串片段，适合代码编辑",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径"},
                    "old_str": {"type": "string", "description": "要替换的原始字符串（必须在文件中唯一存在）"},
                    "new_str": {"type": "string", "description": "替换后的新字符串"}
                },
                "required": ["path", "old_str", "new_str"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "列出目录内容",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "目录路径，默认当前目录"}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "grep_search",
            "description": "在目录中搜索匹配的代码内容",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "搜索的正则或关键词"},
                    "path": {"type": "string", "description": "搜索目录，默认当前目录"},
                    "file_glob": {"type": "string", "description": "文件过滤，如 *.py，默认 *.py"}
                },
                "required": ["pattern"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "shell_exec",
            "description": "执行 shell 命令，如运行测试、安装依赖、编译代码",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的 shell 命令"}
                },
                "required": ["command"]
            }
        }
    }
]

# 只读工具（Reviewer 可用）
READONLY_TOOLS_SCHEMA = [s for s in TOOLS_SCHEMA if s["function"]["name"] in
                         {"read_file", "list_dir", "grep_search", "shell_exec"}]

# ── 工具分发器 ─────────────────────────────────────────────────────────────────

def execute_tool(name: str, args: dict, safe_mode: bool = True) -> str:
    """根据工具名称分发执行"""
    start = time.time()
    try:
        if name == "read_file":
            result = _read_file(**args)
        elif name == "write_file":
            result = _write_file(**args)
        elif name == "str_replace":
            result = _str_replace(**args)
        elif name == "list_dir":
            result = _list_dir(**args)
        elif name == "grep_search":
            result = _grep_search(**args)
        elif name == "shell_exec":
            result = _shell_exec(**args, safe_mode=safe_mode)
        else:
            result = f"ERROR: unknown tool '{name}'"
    except Exception as e:
        result = f"ERROR: {e}"

    duration_ms = int((time.time() - start) * 1000)
    success = not result.startswith("ERROR") and not result.startswith("CANCELLED")
    return result, success, duration_ms
