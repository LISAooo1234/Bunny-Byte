<div align="center">

# Bunny Byte

[中文](README.md) | [English](README.EN.md)

[![CI](https://github.com/LISAooo1234/Bunny-Byte/actions/workflows/ci.yml/badge.svg)](https://github.com/LISAooo1234/Bunny-Byte/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LISAooo1234/Bunny-Byte)](https://github.com/LISAooo1234/Bunny-Byte/releases)

**跑在终端里的本地 coding agent，重点在“可信”：改了什么看得见，说做完得有证据**

</div>

<p align="center">
  <img src="assets/screenshots/bunnybyte-tui-theme-dark.png" alt="Bunny Byte TUI" width="820">
</p>

> Bunny Byte 是 AI，会犯错，请复核它的改动。

## 为什么再写一个

大多数 coding agent 把“做完了”交给模型自己说。Bunny Byte 把这句话交给运行时：

- **改完要验证**：交卷前真的跑一遍项目自己的测试，失败就把输出塞回去让模型修，最后给出 ✓/✗ 回执。
- **说了要对账**：回答里“改了 a.py”“测试通过了”这类话，回合结束时和本回合的记录逐条核对，对不上会标出来。
- **每一轮都能撤**：`/undo` 还原最近一轮的改动，`/diff` 先看它到底动了哪些行，`bunny replay` 把整次运行重放一遍。
- **不让便宜的模型空转**：重复读同一个文件不占步数；长任务一轮做不完，`/goal` 自动接着做，直到检查命令通过。

支持 OpenAI 兼容和 Anthropic 兼容两种接口，DeepSeek 开箱即用，也可以接任何网关或本地模型。

## 安装

需要 Python 3.10+、git，和一个模型 provider 的 API key。

```bash
pipx install git+https://github.com/LISAooo1234/Bunny-Byte.git
# 或
uv tool install git+https://github.com/LISAooo1234/Bunny-Byte.git
```

装好后：

```bash
bunny setup      # 写入 provider 和 key
bunny doctor     # 自检：配置、连通性、git、sandbox，每项失败都给修复建议
bunny            # 进入 TUI
```

从源码运行：

```bash
git clone https://github.com/LISAooo1234/Bunny-Byte.git
cd Bunny-Byte
uv sync --dev
uv run bunny
```

## 用法

```bash
bunny                                   # TUI，默认
bunny --repl                            # 纯文本 REPL
bunny "找出测试失败的根因"                # 一次性任务
bunny --resume latest                   # 接着上一次会话
bunny --provider deepseek --approval ask --max-steps 80
```

放进脚本和 CI：

```bash
bunny -p "修好失败的测试" --approval auto --require-verified --output-format json
```

stdout 只有结果对象，退出码区分做完 / 出错 / 没做完 / 没验证通过 / 被钩子拦下。`--require-verified` 的意思是：运行时真的跑过、并且覆盖当前文件内容的测试回执才算通过，模型自己说的不算。

常用的 TUI 命令：

| 命令 | 作用 |
| --- | --- |
| `/undo` `/diff` `/rollback` `/fork` | 撤销、看 diff、回滚、从历史节点分叉 |
| `/goal --check "pytest -q" <目标>` | 一轮做不完就自动接着做，检查命令通过才算达成 |
| `/plan <topic>` `/plan-exit` | 计划模式 |
| `/hooks` `/mcp` | 钩子与 MCP 服务器（仓库自带的需要先 `trust`） |
| `/theme` `/banner` | 配色、横幅；`Ctrl+O` 展开全部工具卡片 |
| `/memory` `/remember` `/dream` `/skills` | 记忆与技能 |

## 架构

```mermaid
flowchart TB
    U["User"] --> UI["TUI / REPL / CLI"]
    UI --> E["Runtime Engine"]
    E --> C["Context Manager"]
    C --> P["Prompt Assembly"]
    E --> M["Model Client"]
    M --> PV["OpenAI-compatible / Anthropic-compatible Providers"]
    E --> T["Tool Registry"]
    T --> W["Workspace / Git / Files"]
    E --> S["Session Store"]
    E --> R["Run Store"]
    S --> SE["session.json / events.jsonl"]
    R --> RE["trace / task_state / report / checkpoints"]
```

完整版本见 [Architecture](docs/architecture.md)。

<details>
<summary>展开查看完整架构图预览</summary>

```text
┌────────────────────────────────────────────────────────────────────────────────────┐
│                              ENTRY LAYER (入口层)                                    │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────────────────┐ │
│  │  bunny   │  │bunnybyte │  │   bb     │  │bunnybyte │  │  bunny "one-shot"    │ │
│  │  (TUI)   │  │  (TUI)   │  │  (TUI)   │  │  --repl  │  │  --resume latest     │ │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘  └──────────┬───────────┘ │
│       └──────────────┴─────────────┴─────────────┘                │              │
│                              │                                     │              │
│                     bunnybyte.cli:main()                            │              │
│                     argparse → runtime.init →                      │              │
│                     TUI / REPL / one-shot 分支                      │              │
└──────────────────────────────────┬─────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────────────────┐
│                              CORE RUNTIME (核心运行时)                               │
│                                                                                     │
│  ┌─────────────────────────────────────────────────────────────────────────────┐   │
│  │                          BunnyByte (core/runtime.py)                         │   │
│  │                                                                              │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐ │   │
│  │  │ SessionState │  │ WorkspaceCtx │  │  Permission  │  │  Tool Profiles   │ │   │
│  │  │   Mixin      │  │  (git snapshot│  │   Checker    │  │  (default/plan/  │ │   │
│  │  │              │  │   +docs)     │  │              │  │   readonly/worker)│ │   │
│  │  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────┘ │   │
│  │                                                                              │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐ │   │
│  │  │  CompactMgr  │  │ ContextMgr   │  │  PlanMode    │  │   WorkerManager  │ │   │
│  │  │  (history    │  │  (prompt     │  │  Controller  │  │   (subagent      │ │   │
│  │  │   compaction)│  │   assembly)  │  │              │  │    lifecycle)    │ │   │
│  │  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────┘ │   │
│  │                                                                              │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐ │   │
│  │  │  ReadLedger  │  │  TodoLedger  │  │  RunStore    │  │  SessionEventBus │ │   │
│  │  │  (file read  │  │  (task todo  │  │  (evidence   │  │  (event stream   │ │   │
│  │  │   dedup)     │  │   tracking)  │  │   persistence)│  │   persistence)  │ │   │
│  │  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────┘ │   │
│  │                                                                              │   │
│  │  ┌──────────────────────────────────────────────────────────────────────┐   │   │
│  │  │                    Engine (core/engine.py)                            │   │   │
│  │  │                                                                       │   │   │
│  │  │   run_turn() ─── 生成器，每次 yield 一个事件                           │   │   │
│  │  │                                                                       │   │   │
│  │  │   ┌──────────────────────────────────────────────────────────────┐   │   │   │
│  │  │   │                  TURN CONTROL LOOP                           │   │   │   │
│  │  │   │                                                              │   │   │   │
│  │  │   │   1. ContextManager 组装 prompt                              │   │   │   │
│  │  │   │   2. Provider Client 发起请求 (流式)                          │   │   │   │
│  │  │   │   3. 解析返回 (原生 tool call / 文本 <tool>/<final>)          │   │   │   │
│  │  │   │   4. ToolExecutor 执行工具 (含 policy + permission 检查)      │   │   │   │
│  │  │   │   5. 结果追加到 history，循环直到 <final> 或达到步数上限      │   │   │   │
│  │  │   │                                                              │   │   │   │
│  │  │   └──────────────────────────────────────────────────────────────┘   │   │   │
│  │  └──────────────────────────────────────────────────────────────────────┘   │   │
│  └─────────────────────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────────────────┐
│                              INFRASTRUCTURE (基础设施层)                             │
│                                                                                     │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐   │
│  │  Providers   │  │    Tools     │  │   Memory     │  │      Skills          │   │
│  │  (API适配)   │  │  (工具系统)   │  │  (记忆系统)   │  │     (技能系统)        │   │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────────┘   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐   │
│  │   Sandbox    │  │  Evaluation  │  │   Testing    │  │    Evidence          │   │
│  │  (安全隔离)   │  │  (评估系统)   │  │  (脚本化测试) │  │   (审计证据)          │   │
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────────────┘   │
└────────────────────────────────────────────────────────────────────────────────────┘
```

</details>

代码结构大致对应：

- [`bunnybyte/tui/`](bunnybyte/tui/)：Textual 终端界面
- [`bunnybyte/core/`](bunnybyte/core/)：runtime、engine、context、session、checkpoint、worker
- [`bunnybyte/tools/`](bunnybyte/tools/)：工具注册、schema、执行入口
- [`bunnybyte/features/`](bunnybyte/features/)：memory、skills、sandbox
- [`bunnybyte/providers/`](bunnybyte/providers/)：模型 provider client
- [`bunnybyte/evaluation/`](bunnybyte/evaluation/)：评估与运行证据

## 安全边界

- **密钥遮蔽**：读到的 `.env`、命令输出、粘贴进来的 key，发给模型和写进 `.bunnybyte/` 之前换成占位符。
- **控制面守卫**：模型要改 `AGENTS.md`、`.bunnybyte.toml`、`.git/hooks`、`~/.zshrc` 这类会改变 agent 自己行为的文件时，`--approval auto` 下也要你确认。
- **依赖守卫**：模型要装的包名和热门包只差一个字符（`reqeusts`）或刚注册不到 30 天，必须有人确认。
- **克隆来的仓库**不能把你的 API key 引到别的主机，不能借规则文件给自己授信。
- **测试篡改守卫**：删测试、加 skip 换来的通过不算数。
- 防伪造的 `[user]` 消息、sandbox（bubblewrap）、每轮花费上限 `--max-cost`。

## 跑分

`bunny bench` 用真实模型在固定任务上打分：修 bug、按 docstring 写功能、跨文件重命名、补丁失败后恢复、改一处不能弄坏别处等，由隐藏测试判分，结果提交在 [`benchmarks/results/`](benchmarks/results/)。

细节和历史分数见 [docs/benchmark.md](docs/benchmark.md)。

## 文档

- [功能详解与实测数据](docs/features.md)
- [配置](docs/configuration.md) · [架构](docs/architecture.md) · [钩子](docs/hooks.md) · [跑分基准](docs/benchmark.md)
- [记忆](docs/memory.md) · [技能](docs/skills.md) · [Sandbox](docs/sandbox.md)
- 各版本的改动见 [CHANGELOG.md](CHANGELOG.md)

## 开发

```bash
pytest tests/ -q
ruff check .
```

`tests/test_architecture_boundaries.py` 限制了核心模块的行数，大改动请拆成新的小模块，不要往 `runtime.py`、`engine`、`tool_executor`、`registry` 里堆。

## License

[MIT](LICENSE)
