<div align="center">

# Bunny Byte

[中文](README.md) | [English](README.EN.md)

[![CI](https://github.com/LISAooo1234/Bunny-Byte/actions/workflows/ci.yml/badge.svg)](https://github.com/LISAooo1234/Bunny-Byte/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LISAooo1234/Bunny-Byte)](https://github.com/LISAooo1234/Bunny-Byte/releases)

**A local coding agent for your terminal, built around trust: you can see what it changed, and "done" has to come with evidence**

</div>

<p align="center">
  <img src="assets/screenshots/bunnybyte-tui-theme-dark.png" alt="Bunny Byte TUI" width="820">
</p>

> Bunny Byte is AI and can make mistakes. Please double-check its changes.

## Why another one

Most coding agents let the model decide when something is "done". Bunny Byte leaves that to the runtime:

- **Verify before finishing**: it actually runs your project's tests before handing back. Failures go back to the model to fix; you get a ✓/✗ receipt.
- **Reconcile claims**: "changed a.py", "tests pass" — at the end of a turn these are checked against the turn's own records, and mismatches are flagged.
- **Every turn is undoable**: `/undo` reverts the last turn, `/diff` shows exactly which lines it touched, `bunny replay` plays the whole run back.
- **Cheap models stop spinning**: re-reading the same file doesn't eat the step budget; long tasks that don't fit in one turn continue automatically with `/goal` until a check command passes.

Works with OpenAI-compatible and Anthropic-compatible endpoints. DeepSeek works out of the box; any gateway or local model will do.

## Install

You need Python 3.10+, git, and an API key for a model provider.

```bash
pipx install git+https://github.com/LISAooo1234/Bunny-Byte.git
# or
uv tool install git+https://github.com/LISAooo1234/Bunny-Byte.git
```

Then:

```bash
bunny setup      # write your provider and key
bunny doctor     # check config, connectivity, git and sandbox; every failure comes with a fix
bunny            # start the TUI
```

From source:

```bash
git clone https://github.com/LISAooo1234/Bunny-Byte.git
cd Bunny-Byte
uv sync --dev
uv run bunny
```

## Usage

```bash
bunny                                   # TUI (default)
bunny --repl                            # plain-text REPL
bunny "Find the root cause of the failing tests"
bunny --resume latest                   # continue the last session
bunny --provider deepseek --approval ask --max-steps 80
```

In scripts and CI:

```bash
bunny -p "fix the failing tests" --approval auto --require-verified --output-format json
```

stdout holds only the result object; the exit code tells apart done / error / not finished / not verified / blocked by a hook. `--require-verified` means a passing test receipt the runtime ran itself against the current file contents; the model's word doesn't count.

Common TUI commands:

| Command | What it does |
| --- | --- |
| `/undo` `/diff` `/rollback` `/fork` | revert, show the diff, roll back, branch from a past point |
| `/goal --check "pytest -q" <goal>` | keep going across turns until the check command passes |
| `/plan <topic>` `/plan-exit` | plan mode |
| `/hooks` `/mcp` | hooks and MCP servers (ones shipped in the repo need `trust` first) |
| `/theme` `/banner` | colors, banner; `Ctrl+O` expands all tool cards |
| `/memory` `/remember` `/dream` `/skills` | memory and skills |

## Architecture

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

See the full version in [Architecture](https://github.com/LISAooo1234/Bunny-Byte/blob/main/docs/architecture.md).

<details>
<summary>Expand architecture preview</summary>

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

Rough code mapping:

- [`bunnybyte/tui/`](https://github.com/LISAooo1234/Bunny-Byte/blob/main/bunnybyte/tui/): Textual terminal interface
- [`bunnybyte/core/`](https://github.com/LISAooo1234/Bunny-Byte/blob/main/bunnybyte/core/): runtime, engine, context, session, checkpoints, workers
- [`bunnybyte/tools/`](https://github.com/LISAooo1234/Bunny-Byte/blob/main/bunnybyte/tools/): tool registry, schemas, execution entrypoints
- [`bunnybyte/features/`](https://github.com/LISAooo1234/Bunny-Byte/blob/main/bunnybyte/features/): memory, skills, sandbox
- [`bunnybyte/providers/`](https://github.com/LISAooo1234/Bunny-Byte/blob/main/bunnybyte/providers/): model provider clients
- [`bunnybyte/evaluation/`](https://github.com/LISAooo1234/Bunny-Byte/blob/main/bunnybyte/evaluation/): evaluation and run evidence

## Safety

- **Secret masking**: keys read from `.env`, command output or pasted text become placeholders before they reach the model or `.bunnybyte/`.
- **Control-plane guard**: when the model wants to edit files that steer the agent itself (`AGENTS.md`, `.bunnybyte.toml`, `.git/hooks`, `~/.zshrc`), you confirm even under `--approval auto`.
- **Dependency guard**: a package one character off a popular one (`reqeusts`), or registered less than 30 days ago, needs a human.
- A **cloned repo** can't redirect your API key to another host or grant itself trust through rule files.
- **Test-tamper guard**: a pass bought by deleting tests or adding `skip` doesn't count.
- Forged `[user]` lines are escaped; bubblewrap sandbox; per-turn cost cap with `--max-cost`.

## Benchmark

`bunny bench` scores a real model on fixed tasks: fix a bug, implement from a docstring, rename across files, recover from a failed patch, change one thing without breaking another. Hidden tests grade the result; scores are committed in [`benchmarks/results/`](benchmarks/results/).

Details and score history: [docs/benchmark.md](docs/benchmark.md) (Chinese).

## Documentation

- [Feature details and measurements](docs/features.md) (Chinese)
- [Configuration](docs/configuration.md) · [Architecture](docs/architecture.md) · [Hooks](docs/hooks.md) · [Benchmark](docs/benchmark.md)
- [Memory](docs/memory.md) · [Skills](docs/skills.md) · [Sandbox](docs/sandbox.md)
- Per-version changes: [CHANGELOG.md](CHANGELOG.md) (Chinese)

## Development

```bash
pytest tests/ -q
ruff check .
```

`tests/test_architecture_boundaries.py` caps the line count of core modules. Put large changes in new, focused modules instead of growing `runtime.py`, the engine, `tool_executor` or the registry.

## License

[MIT](LICENSE)
