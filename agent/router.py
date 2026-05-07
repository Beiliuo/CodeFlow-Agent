"""
任务路由器：自动判断任务复杂度，决定走对话模式还是三阶段流水线。

CHAT     - 简单问答、单文件修改、解释说明
PIPELINE - 新建完整项目、多文件重构、需要严格验证的任务
"""

import os
import json
from openai import OpenAI

CLASSIFIER_PROMPT = """\
你是一个任务分类器。判断用户的编程任务应该走哪种执行模式。

CHAT 模式（简单任务）：
- 回答问题、解释代码
- 修改单个文件的某个细节（改颜色、改文字、加一个按钮）
- 查看文件内容
- 简单的单文件创建

PIPELINE 模式（复杂任务）：
- 从零创建一个完整项目（多个文件）
- 重构多个文件
- 需要严格测试和验证的功能
- 任务描述中有"完整"、"项目"、"系统"、"从头"等关键词

只输出一个 JSON，不要任何其他内容：
{"mode": "CHAT", "reason": "一句话理由"}
或
{"mode": "PIPELINE", "reason": "一句话理由"}
"""


def classify_task(task: str) -> tuple[str, str]:
    """
    返回 (mode, reason)
    mode: "CHAT" | "PIPELINE"
    """
    try:
        client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY", "sk-xxx"),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        )
        response = client.chat.completions.create(
            model=os.getenv("MODEL", "gpt-4o"),
            messages=[
                {"role": "system", "content": CLASSIFIER_PROMPT},
                {"role": "user", "content": task},
            ],
            max_tokens=100,
            temperature=0,
        )
        text = response.choices[0].message.content or ""
        # 提取 JSON
        import re
        m = re.search(r'\{.*\}', text, re.DOTALL)
        if m:
            data = json.loads(m.group())
            return data.get("mode", "CHAT"), data.get("reason", "")
    except Exception:
        pass
    # 解析失败则默认走对话模式
    return "CHAT", "分类失败，默认对话模式"
