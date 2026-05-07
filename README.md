# 轻量级多智能体 Coding Agent CLI

一个基于 Planner / Executor / Reviewer 三类 Agent 协作的本地 Coding Agent，
支持任何 OpenAI 兼容格式的模型（DeepSeek、Qwen、GLM、GPT-4o 等）。

## 项目结构

```
coding_agent/
├── main.py               # CLI 入口
├── requirements.txt
├── .env.example          # 配置模板
├── agent/
│   ├── loop.py           # 核心 Agent Loop（单 Agent 对话循环）
│   └── pipeline.py       # 三阶段 Pipeline + 失败重试逻辑
├── tools/
│   └── registry.py       # 工具定义 + 执行分发（6 个工具）
└── harness/
    └── recorder.py       # 调用日志记录 + 评测报告
```

## 快速开始

### 1. 安装依赖

```bash
cd coding_agent
pip install -r requirements.txt
```

### 2. 配置 API

```bash
cp .env.example .env
# 编辑 .env，填入你的 API Key 和 Base URL
```

**常用配置示例：**

```env
# DeepSeek
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://api.deepseek.com/v1
MODEL=deepseek-chat

# 阿里云 Qwen
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
MODEL=qwen-plus

# 本地 Ollama
OPENAI_API_KEY=ollama
OPENAI_BASE_URL=http://localhost:11434/v1
MODEL=qwen2.5-coder:7b
```

### 3. 运行

```bash
# 交互模式（推荐）
python main.py

# 单次任务
python main.py "帮我写一个 Python 快速排序，并附上单元测试"

# 只看 Planner 规划，不执行（安全）
python main.py --plan-only "重构 app.py 的错误处理逻辑"

# 跳过 shell 命令确认（CI 场景）
python main.py --no-safe "运行 pytest 并修复失败的测试"
```

## Agent 分工

| Agent | 权限 | 职责 |
|-------|------|------|
| **Planner** | 无工具 | 任务拆解、制定步骤计划 |
| **Executor** | 全部工具 | 按计划调用工具执行操作 |
| **Reviewer** | 只读工具 | 检查结果、给出 PASS/FAIL 评分 |

## 内置工具

| 工具 | 说明 |
|------|------|
| `read_file` | 读取文件内容 |
| `write_file` | 写入/创建文件 |
| `str_replace` | 精确替换（要求唯一匹配，避免误改） |
| `list_dir` | 列出目录 |
| `grep_search` | 代码关键词搜索 |
| `shell_exec` | 执行 shell 命令（默认需确认） |

## Harness 评测报告

每次任务完成后，自动生成：
- 终端彩色表格（工具调用次数、成功率、平均耗时）
- `harness_report.json`（完整调用链路记录）

## 扩展方向

- 新增工具：在 `tools/registry.py` 中添加函数和对应的 schema
- 调整 Agent 行为：修改 `agent/pipeline.py` 中的 System Prompt
- 并行工具执行：将只读工具调用改为 `asyncio.gather`
- 持久化会话：将 messages 历史存入 SQLite
