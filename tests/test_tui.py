import pytest
from rich.text import Text

from bunnybyte import BunnyByte, SessionStore, WorkspaceContext
from bunnybyte.testing import ScriptedModelClient


def build_agent(tmp_path, outputs, approval_policy="auto", **kwargs):
    (tmp_path / "README.md").write_text("demo\n", encoding="utf-8")
    workspace = WorkspaceContext.build(tmp_path)
    return BunnyByte(
        model_client=ScriptedModelClient(outputs),
        workspace=workspace,
        session_store=SessionStore(tmp_path / ".bunnybyte" / "sessions"),
        approval_policy=approval_policy,
        **kwargs,
    )


def assistant_contents(app):
    from bunnybyte.tui.widgets import AssistantMessage

    return [message.content for message in app.query(AssistantMessage)]


def rendered_text(widget) -> str:
    rendered = widget.render()
    return getattr(rendered, "plain", str(rendered))


async def wait_until(pilot, condition, timeout=10.0):
    """Poll instead of sleeping a fixed time: slow CI runners need longer for a turn's worker thread."""
    import time

    deadline = time.monotonic() + timeout
    while True:
        try:
            if condition():
                return
        except Exception:
            pass
        if time.monotonic() >= deadline:
            raise AssertionError(f"condition not met within {timeout}s")
        await pilot.pause(delay=0.05)


async def mounted_input_bar(pilot, app):
    """慢的 CI 机器上 run_test 交回控制时默认 screen 可能还没挂上组件：等 InputBar 出现再取。
    用 app.query() 而不是 query_one()：查到之后组件列表还可能在换，query_one 会抛 NoMatches。"""
    from bunnybyte.tui.widgets import InputBar

    found = []
    await wait_until(pilot, lambda: found.extend(app.query(InputBar)) or found)
    return found[0]


def has_widget(app, widget_type) -> bool:
    return bool(list(app.query(widget_type)))


def test_assistant_message_stores_fork_target():
    from bunnybyte.tui.widgets import AssistantMessage

    message = AssistantMessage("done", fork_target="event_000123")

    assert message.fork_target == "event_000123"


def test_tui_recognizes_fork_as_session_switching_command(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp

    app = BunnyByteTuiApp(build_agent(tmp_path, []))

    assert app._command_switched_session("/fork latest", "parent", "child") is True
    assert app._command_switched_session("/rollback latest", "parent", "child") is True


def test_tui_runs_long_commands_in_executor(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)
    assert app._command_should_run_in_executor("/compact") is True
    assert app._command_should_run_in_executor("/dream") is True
    assert app._command_should_run_in_executor("/review") is True
    assert app._command_should_run_in_executor("/skill review focus auth") is True
    assert app._command_should_run_in_executor("/provider") is False
    assert app._command_should_run_in_executor("/session") is False


def test_read_only_tool_cards_are_compact_by_default():
    from bunnybyte.tui.widgets import ToolCard

    read_card = ToolCard("read_file", "runtime.py · lines 1-80")
    shell_card = ToolCard("run_shell", "pytest -q")

    assert read_card.compact is True
    assert read_card.has_class("compact")
    assert shell_card.compact is False
    assert not shell_card.has_class("compact")


def test_compact_tool_card_success_label_is_one_line():
    from bunnybyte.tui.widgets import ToolCard

    card = ToolCard("search", "Engine in bunnybyte/core")
    card.set_success("bunnybyte/core/engine.py:27:class Engine:")

    assert card._label() == "✓ 搜索 Engine in bunnybyte/core · 1 处匹配"


def test_compact_tool_card_summarizes_read_metadata():
    from bunnybyte.tui.widgets import ToolCard

    card = ToolCard("read_file", "runtime.py · lines 1-80")
    card.set_success('# bunnybyte/core/runtime.py\n   1: hello\n<read_file_meta path="bunnybyte/core/runtime.py" start="1" end="80" returned_lines="80" total_lines="980" eof="false" />')

    assert card._label() == "✓ 读取 runtime.py · lines 1-80 · 80 行 / 共 980 行"


def test_read_only_tool_card_error_expands():
    from bunnybyte.tui.widgets import ToolCard

    card = ToolCard("read_file", "missing.txt:1-1")
    card.set_error("error: path is not a file")

    assert card.compact is False
    assert not card.has_class("compact")
    assert card._label().startswith("✗ 读取 missing.txt:1-1 · error: path is not a file")


def test_compact_tool_card_output_remains_expandable():
    from bunnybyte.tui.widgets import ToolCard

    card = ToolCard("read_file", "bunnybyte/core/runtime.py:1-2")
    output = '# bunnybyte/core/runtime.py\n   1: hello\n   2: world\n<read_file_meta path="bunnybyte/core/runtime.py" start="1" end="2" returned_lines="2" total_lines="2" eof="true" />'
    card.set_success(output)

    assert card.compact is True
    assert card.output == output
    assert "ToolCard.compact .tool-output {\n        display: none;" not in ToolCard.DEFAULT_CSS


def test_slash_suggestions_include_direct_skills(tmp_path):
    from bunnybyte.tui.widgets import InputBar

    agent = build_agent(tmp_path, [])
    bar = InputBar()
    bar.set_skills(agent.skills)

    suggestions = bar._skill_suggestions("/re")

    assert any(command.name == "review" for command in suggestions)


def test_skill_command_suggests_skill_names(tmp_path):
    from bunnybyte.tui.widgets import InputBar

    agent = build_agent(tmp_path, [])
    bar = InputBar()
    bar.set_skills(agent.skills)

    suggestions = bar._skill_suggestions("/skill re")

    assert suggestions
    assert suggestions[0].name == "skill review"


def test_progress_panel_shows_tasks_and_workers(tmp_path):
    from bunnybyte.tui.widgets import ProgressPanel

    agent = build_agent(tmp_path, [])
    agent.session["todos"] = {
        "items": [
            {"content": "检查脚本", "status": "done", "priority": "high"},
            {"content": "实施优化", "status": "in_progress", "note": "按优先级"},
        ]
    }
    agent.session["workers"] = {
        "items": [
            {"id": "agent_1", "subagent_type": "Explore", "status": "running", "description": "扫描文件", "tool_steps": 2}
        ]
    }
    panel = ProgressPanel()
    panel.update_agent(agent)

    text = str(panel.render())
    assert "tasks 1/2 done, 1 active" in text
    assert "agent_1 (Explore) running, tools 2" in text


def test_status_bar_shows_agent_counts(tmp_path):
    from bunnybyte.tui.widgets import StatusBar

    agent = build_agent(tmp_path, [])
    agent.session["workers"] = {"items": [{"status": "running"}, {"status": "completed"}]}
    bar = StatusBar()
    bar.update_agent(agent)

    assert "agents 1/2" in str(bar.render())


def test_status_and_welcome_clip_long_session_topic(tmp_path):
    from bunnybyte.tui.widgets import StatusBar, WelcomeBanner

    agent = build_agent(tmp_path, [])
    long_topic = "你是 BunnyByte 的 worker 子代理。你的任务是对 /Users/zly/Desktop/脚本/nn_gold_box_auto.mjs 做代码审查。"
    agent.session["topic"] = long_topic
    banner = WelcomeBanner()
    banner.update_agent(agent)
    bar = StatusBar()
    bar.update_agent(agent)

    # 按显示宽度截断：中文占 2 格，整体不超过 34 格。
    assert banner.session.endswith("…")
    assert Text(banner.session).cell_len <= 34
    # 会话名现在只在横幅/一行标题里出现，状态栏不再重复它。
    assert long_topic not in rendered_text(bar)
    banner.set_collapsed(True)
    header = rendered_text(banner)
    assert long_topic not in header
    assert banner.session in header


def test_cli_defaults_interactive_tty_mode_to_tui(monkeypatch):
    from bunnybyte.cli import build_arg_parser, interaction_mode

    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdin", type("Stdin", (), {"isatty": lambda self: True})()
    )
    args = build_arg_parser().parse_args(["--cwd", "/tmp/workspace"])

    assert interaction_mode(args) == "tui"


def test_cli_keeps_prompt_as_one_shot_mode():
    from bunnybyte.cli import build_arg_parser, interaction_mode

    args = build_arg_parser().parse_args(["inspect", "tests"])

    assert interaction_mode(args) == "one_shot"


def test_cli_repl_flag_restores_plain_repl():
    from bunnybyte.cli import build_arg_parser, interaction_mode

    args = build_arg_parser().parse_args(["--repl", "--cwd", "/tmp/workspace"])

    assert interaction_mode(args) == "repl"


def test_cli_uses_plain_repl_for_piped_stdin(monkeypatch):
    from bunnybyte.cli import build_arg_parser, interaction_mode

    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdin", type("Stdin", (), {"isatty": lambda self: False})()
    )
    args = build_arg_parser().parse_args(["--cwd", "/tmp/workspace"])

    assert interaction_mode(args) == "repl"


def test_cli_accepts_explicit_tui_flag():
    from bunnybyte.cli import build_arg_parser, interaction_mode

    args = build_arg_parser().parse_args(["--tui", "--cwd", "/tmp/workspace"])

    assert args.tui is True
    assert interaction_mode(args) == "tui"
    assert args.cwd == "/tmp/workspace"


def test_prepare_tui_terminal_environment_clears_no_color_in_capable_terminal(monkeypatch):
    import os

    from bunnybyte.cli import prepare_tui_terminal_environment

    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("COLORTERM", raising=False)
    monkeypatch.delenv("BUNNYBYTE_RESPECT_NO_COLOR", raising=False)
    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdin", type("Stdin", (), {"isatty": lambda self: True})()
    )
    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdout", type("Stdout", (), {"isatty": lambda self: True})()
    )

    prepare_tui_terminal_environment()

    assert "NO_COLOR" not in os.environ
    assert os.environ["TERM"] == "xterm-256color"


def test_prepare_tui_terminal_environment_keeps_dumb_terminal_untouched(monkeypatch):
    import os

    from bunnybyte.cli import prepare_tui_terminal_environment

    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "dumb")
    monkeypatch.delenv("COLORTERM", raising=False)
    monkeypatch.delenv("BUNNYBYTE_RESPECT_NO_COLOR", raising=False)
    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdin", type("Stdin", (), {"isatty": lambda self: True})()
    )
    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdout", type("Stdout", (), {"isatty": lambda self: True})()
    )

    prepare_tui_terminal_environment()

    assert os.environ["NO_COLOR"] == "1"
    assert os.environ["TERM"] == "dumb"
    assert "COLORTERM" not in os.environ


def test_prepare_tui_terminal_environment_respects_explicit_no_color_opt_out(monkeypatch):
    import os

    from bunnybyte.cli import prepare_tui_terminal_environment

    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("BUNNYBYTE_RESPECT_NO_COLOR", "1")
    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdin", type("Stdin", (), {"isatty": lambda self: True})()
    )
    monkeypatch.setattr(
        "bunnybyte.cli.sys.stdout", type("Stdout", (), {"isatty": lambda self: True})()
    )

    prepare_tui_terminal_environment()

    assert os.environ["NO_COLOR"] == "1"


def test_cli_build_agent_defers_new_session_until_first_request(tmp_path, monkeypatch):
    import json

    from bunnybyte.cli import build_agent, build_arg_parser

    class DummyModelClient:
        provider = "openai"
        protocol = "openai"
        supports_prompt_cache = False

        def __init__(self, model="", base_url="", **_kwargs):
            self.model = model
            self.base_url = base_url

        def complete(self, _prompt, _max_new_tokens, **_kwargs):
            return "<final>Done.</final>"

    (tmp_path / "README.md").write_text("demo\n", encoding="utf-8")
    empty_config = tmp_path / "empty-config.toml"
    empty_config.write_text("", encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr("bunnybyte.cli.OpenAICompatibleModelClient", DummyModelClient)
    args = build_arg_parser().parse_args(
        [
            "--cwd",
            str(tmp_path),
            "--config",
            str(empty_config),
            "--approval",
            "auto",
        ]
    )

    agent = build_agent(args)

    sessions_dir = tmp_path / ".bunnybyte" / "sessions"
    assert agent.is_pending_session is True
    assert not list(sessions_dir.glob("*.json"))
    assert not list(sessions_dir.glob("*.events.jsonl"))

    assert agent.ask("hello") == "Done."

    events = [
        json.loads(line)
        for line in agent.session_event_bus.path.read_text(encoding="utf-8").splitlines()
    ]
    assert agent.is_pending_session is False
    assert agent.session_path.exists()
    assert agent.session_topic == "hello"
    assert [event["event"] for event in events[:2]] == ["session_started", "turn_started"]
    assert any(
        event["event"] == "session_topic_changed"
        and event["payload"].get("topic") == "hello"
        for event in events
    )


def test_pending_cli_resume_latest_does_not_create_empty_session(tmp_path, monkeypatch):
    from bunnybyte.cli import build_agent as build_cli_agent
    from bunnybyte.cli import build_arg_parser, handle_repl_command

    class DummyModelClient:
        provider = "openai"
        protocol = "openai"
        supports_prompt_cache = False

        def __init__(self, model="", base_url="", **_kwargs):
            self.model = model
            self.base_url = base_url

        def complete(self, _prompt, _max_new_tokens, **_kwargs):
            return "<final>Resumed.</final>"

    first = build_agent(tmp_path, ["<final>First.</final>"])
    assert first.ask("first request") == "First."
    first_id = first.session["id"]
    first.session_store.save(
        {
            "id": "empty-latest",
            "created_at": "2026-06-06T00:00:00+00:00",
            "workspace_root": str(tmp_path),
            "history": [],
        }
    )

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr("bunnybyte.cli.OpenAICompatibleModelClient", DummyModelClient)
    args = build_arg_parser().parse_args(["--cwd", str(tmp_path), "--approval", "auto"])
    pending_agent = build_cli_agent(args)
    pending_path = pending_agent.session_path
    session_files_before = {path.name for path in (tmp_path / ".bunnybyte" / "sessions").glob("*.json")}

    handled, _, output = handle_repl_command(pending_agent, "/history")
    assert handled is True
    assert first_id in output
    assert "## Session History" in output
    assert "| # | Topic | ID | Mode | Turns | Updated | Last answer |" in output
    assert not pending_path.exists()

    handled, _, output = handle_repl_command(pending_agent, "/resume latest")

    session_files_after = {path.name for path in (tmp_path / ".bunnybyte" / "sessions").glob("*.json")}
    assert handled is True
    assert first_id in output
    assert pending_agent.session["id"] == first_id
    assert session_files_after == session_files_before


def test_resume_latest_and_history_ignore_internal_dream_sessions(tmp_path):
    from bunnybyte.cli import handle_repl_command

    first = build_agent(tmp_path, ["<final>User answer.</final>"])
    assert first.ask("real user request") == "User answer."
    first_id = first.session["id"]
    first.session_store.save(
        {
            "id": "dream-internal",
            "created_at": "2026-06-07T00:00:00+00:00",
            "topic": "# Dream: Memory Consolidation",
            "workspace_root": str(tmp_path),
            "history": [
                {"role": "user", "content": "# Dream: Memory Consolidation\ninternal"},
                {"role": "assistant", "content": "Dream consolidation complete."},
            ],
            "kind": "internal_dream",
        }
    )

    second = build_agent(tmp_path, [])

    handled, _, output = handle_repl_command(second, "/history")
    assert handled is True
    assert first_id in output
    assert "dream-internal" not in output

    handled, _, output = handle_repl_command(second, "/resume latest")
    assert handled is True
    assert first_id in output
    assert second.session["id"] == first_id


def test_cli_stream_print_emits_full_text(monkeypatch, capsys):
    from bunnybyte.cli import _stream_print

    monkeypatch.setattr("bunnybyte.cli.time.sleep", lambda _seconds: None)

    _stream_print("stream me", chunk_size=3, delay=0)

    assert capsys.readouterr().out == "stream me\n"


def test_status_bar_shows_runtime_identity(tmp_path):
    from bunnybyte.tui.widgets import StatusBar

    agent = build_agent(tmp_path, [])
    status = StatusBar()

    status.update_agent(agent)

    text = rendered_text(status)
    assert "mode default" in text
    assert "● 就绪" in text
    assert "/help" in text


def test_welcome_banner_shows_runtime_hints_and_activity(tmp_path):
    from bunnybyte.tui.widgets import WelcomeBanner

    agent = build_agent(tmp_path, [])
    agent.model_client.provider = "openai"
    agent.model_client.model = "gpt-test"
    banner = WelcomeBanner()

    banner.update_agent(agent)
    ready_text = rendered_text(banner)
    assert "status 就绪" in ready_text
    assert "provider openai" in ready_text
    assert "model gpt-test" in ready_text
    assert "context -" in ready_text

    banner.set_activity(True, "running tests")
    busy_text = rendered_text(banner)
    assert "status running tests" in busy_text

    banner.advance_activity()
    assert banner.activity_frame == 1
    assert len(banner._mascot_rows()[0].plain) == len(banner._mascot_rows()[3].plain)


def test_welcome_banner_collapses_mascot_and_truncates_for_narrow_width(tmp_path):
    from textual.geometry import Size

    from bunnybyte.tui.widgets import WelcomeBanner

    agent = build_agent(tmp_path, [])
    agent.model_client.provider = "openai"
    agent.model_client.model = "gpt-test"
    banner = WelcomeBanner()
    banner.styles.width = 30
    banner._size = Size(30, 10)
    banner.update_agent(agent)

    text = rendered_text(banner)
    lines = text.splitlines()

    assert "provider" in text
    assert "█" not in text
    assert all(len(line) <= 24 for line in lines)


def test_tool_output_plain_text_is_wrapped_as_markdown_code_block():
    from bunnybyte.tui.widgets import _format_tool_output

    output = _format_tool_output("first line\nsecond line")

    assert output.startswith("```text\n")
    assert output.endswith("\n```")
    assert "first line\nsecond line" in output


def test_tool_output_keeps_markdown_tables_renderable():
    from bunnybyte.tui.widgets import _format_tool_output

    table = "| Name | Value |\n| --- | --- |\n| mode | default |"

    assert _format_tool_output(table) == table


def test_read_file_tool_output_gets_clean_preview_without_metadata():
    from bunnybyte.tui.widgets import _format_tool_output

    raw = '# bunnybyte/core/runtime.py\n   1: hello\n   2: world\n<read_file_meta path="bunnybyte/core/runtime.py" start="1" end="2" returned_lines="2" total_lines="2" eof="true" />'

    output = _format_tool_output(raw, "read_file")

    assert output.startswith("### runtime.py")
    assert "```text\n   1: hello\n   2: world\n```" in output
    assert "read_file_meta" not in output


def test_read_file_tool_output_no_longer_limits_preview_to_120_lines():
    from bunnybyte.tui.widgets import _format_tool_output

    body = "\n".join(f"{index:>4}: line {index}" for index in range(1, 151))
    raw = f'# long.txt\n{body}\n<read_file_meta path="long.txt" start="1" end="150" returned_lines="150" total_lines="150" eof="true" />'

    output = _format_tool_output(raw, "read_file")

    assert " 150: line 150" in output
    assert "more lines" not in output


def test_status_bar_reads_context_usage_governance_fields():
    from bunnybyte.tui.widgets import StatusBar

    status = StatusBar()

    status.update_context_usage(
        {
            "total_estimated_tokens": 1234,
            "context_window": 200000,
            "free_tokens": 198766,
        }
    )

    assert "context 0% ░░░░░░░░ 1.2k/200k" in rendered_text(status)

    status.update_context_usage(
        {
            "display_tokens": 1200,
            "display_source": "provider",
            "total_estimated_tokens": 1234,
            "context_window": 200000,
        }
    )

    text = rendered_text(status)
    assert "1.2k/200k" in text
    assert "display_source" not in text and "1200" not in text


def test_cli_plan_mode_and_session_commands_expose_runtime_state(tmp_path):
    from bunnybyte.cli import handle_repl_command

    agent = build_agent(tmp_path, [])

    handled, should_exit, output = handle_repl_command(agent, "/plan refactor-auth")

    assert handled is True
    assert should_exit is False
    assert "## Plan Mode" in output
    assert "| Runtime mode | `plan` |" in output
    assert ".bunnybyte/plans/refactor-auth-plan.md" in output
    assert agent.runtime_mode == "plan"

    handled, _, output = handle_repl_command(agent, "/mode")
    assert handled is True
    assert "## Runtime Mode" in output
    assert "| Runtime mode | `plan` |" in output
    assert "| Plan path | `.bunnybyte/plans/refactor-auth-plan.md` |" in output

    handled, _, output = handle_repl_command(agent, "/session")
    assert handled is True
    assert "## Session Status" in output
    assert "| Session id |" in output
    assert "| Events path |" in output
    assert "| Runtime mode | `plan` |" in output
    assert "| Worker summary |" in output

    handled, _, output = handle_repl_command(agent, "/plan-exit")
    assert handled is True
    assert "## Runtime Mode" in output
    assert "| Runtime mode | `default` |" in output
    assert agent.runtime_mode == "default"


def test_slash_command_registry_suggests_and_parses_subagent():
    from bunnybyte.commands.slash import (
        command_help_text,
        parse_subagent_args,
        resolve_command,
        suggest_commands,
    )

    suggestions = suggest_commands("/sub")

    assert suggestions[0].name == "subagent"
    assert resolve_command("sub").name == "subagent"
    assert resolve_command("provider").name == "provider"
    assert resolve_command("tools").name == "tool"

    payload, error = parse_subagent_args("worker --scope README.md,src update docs")

    assert error == ""
    assert payload["subagent_type"] == "worker"
    assert payload["write_scope"] == ["README.md", "src"]
    assert payload["prompt"] == "update docs"

    skill_suggestions = [command.name for command in suggest_commands("/sk")]
    assert "skills" in skill_suggestions
    assert "skill" in skill_suggestions

    tool_suggestions = [command.name for command in suggest_commands("/too")]
    assert "tool" in tool_suggestions

    help_text = command_help_text()
    assert "## 命令" in help_text
    assert "### 会话" in help_text
    assert "| 命令 | 说明 |" in help_text
    assert "`/resume <id|index|latest>`" in help_text
    assert "`/provider [name]`" in help_text
    assert "`/tool [name]`" in help_text


def test_tool_command_lists_tools_and_details(tmp_path):
    from bunnybyte.cli import handle_repl_command

    agent = build_agent(tmp_path, [])

    handled, should_exit, output = handle_repl_command(agent, "/tool")

    assert handled is True
    assert should_exit is False
    assert "## Tools" in output
    assert "`read_file`" in output
    assert "`remember`" in output
    assert "使用 `/tool <name>`" in output

    handled, _, output = handle_repl_command(agent, "/tool remember")
    assert handled is True
    assert "## Tool" in output
    assert "| 名称 | `remember` |" in output
    assert "保存一条长期记忆" in output
    assert "preference" in output


@pytest.mark.asyncio
async def test_tui_hides_tool_protocol_from_model_stream_preview():
    from bunnybyte.tui.app import _model_stream_preview

    assert _model_stream_preview("我先查阅一下\n<tool", legacy=True) == ""
    assert _model_stream_preview("<final>Done</final>", legacy=True) == "Done"
    assert _model_stream_preview("<final>Done</final>") == "<final>Done</final>"


@pytest.mark.asyncio
async def test_tui_ctrl_c_copies_selected_text_before_input_handles_key(tmp_path, monkeypatch):
    from textual.geometry import Offset
    from textual.selection import Selection

    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import ChatLog, InputBar

    copied = []
    monkeypatch.setattr("bunnybyte.tui.app._copy_to_system_clipboard", copied.append)
    app = BunnyByteTuiApp(build_agent(tmp_path, []))

    async with app.run_test() as pilot:
        chat = app.query_one(ChatLog)
        message = chat.add_message("user", "copy me")
        await pilot.pause(delay=0.1)

        app.screen.selections[message] = Selection(Offset(2, 0), Offset(9, 0))
        app.query_one(InputBar).focus_input()

        await pilot.press("ctrl+c")
        await pilot.pause(delay=0.1)

        assert app._clipboard == "copy me"
        assert copied == ["copy me"]


@pytest.mark.asyncio
async def test_tui_slash_suggestions_complete_partial_command(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import SlashSuggestions

    app = BunnyByteTuiApp(build_agent(tmp_path, []))

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/sub"
        bar.update_slash_suggestions()

        suggestions = app.query_one(SlashSuggestions)
        assert suggestions.visible is True
        assert "/subagent" in rendered_text(suggestions)

        await pilot.press("tab")
        await pilot.pause(delay=0.1)

        assert bar.input.value == "/subagent "
        assert suggestions.visible is False


@pytest.mark.asyncio
async def test_tui_provider_profile_suggestions_complete_profile(tmp_path):
    from bunnybyte.config import ProviderConfig
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import SlashSuggestions

    agent = build_agent(tmp_path, [])
    agent.provider_profiles_factory = lambda: [
        ProviderConfig(
            name="deepseek",
            protocol="anthropic",
            api_key="",
            base_url="https://api.deepseek.com/anthropic",
            model="deepseek-v4-flash",
        ),
        ProviderConfig(
            name="deepseek-pro",
            protocol="anthropic",
            api_key="",
            base_url="https://api.deepseek.com/anthropic",
            model="deepseek-v4-pro",
        ),
    ]
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/provider deepseek-"
        bar.update_slash_suggestions()

        suggestions = app.query_one(SlashSuggestions)
        assert suggestions.visible is True
        assert "/provider deepseek-pro" in rendered_text(suggestions)

        await pilot.press("tab")
        await pilot.pause(delay=0.1)

        assert bar.input.value == "/provider deepseek-pro "
        assert suggestions.visible is False


@pytest.mark.asyncio
async def test_tui_enter_executes_provider_profile_suggestion(tmp_path):
    from bunnybyte.config import ProviderConfig
    from bunnybyte.tui.app import BunnyByteTuiApp

    class ProviderClient:
        provider = "deepseek-pro"
        protocol = "anthropic"
        model = "deepseek-v4-pro"
        base_url = "https://api.deepseek.com/anthropic"
        supports_prompt_cache = False
        last_completion_metadata = {}

    agent = build_agent(tmp_path, [])
    profile = ProviderConfig(
        name="deepseek-pro",
        protocol="anthropic",
        api_key="",
        base_url="https://api.deepseek.com/anthropic",
        model="deepseek-v4-pro",
    )
    agent.provider_profiles_factory = lambda: [profile]
    agent.provider_switch_factory = lambda provider: (ProviderClient(), profile)
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/provider deepseek-"
        bar.update_slash_suggestions()

        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert bar.input.value == ""
        assert agent.model_client.provider == "deepseek-pro"
        assert "deepseek-v4-pro" in "\n".join(assistant_contents(app))


def test_agents_slash_command_shows_worker_status(tmp_path):
    from bunnybyte.cli import handle_repl_command

    agent = build_agent(tmp_path, [])

    handled, should_exit, output = handle_repl_command(agent, "/agents")

    assert handled is True
    assert should_exit is False
    assert "## Subagents" in output
    assert "**Worker summary:**" in output
    assert "| Tool | Purpose |" in output


def test_skills_command_renders_readable_markdown_table(tmp_path):
    from bunnybyte.cli import handle_repl_command

    skill_dir = tmp_path / ".bunnybyte" / "skills" / "deploy"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        """---
name: deploy
description: Deploy | checklist
argument-hint: target
---
Deploy $ARGUMENTS.
""",
        encoding="utf-8",
    )
    agent = build_agent(tmp_path, [])

    handled, should_exit, output = handle_repl_command(agent, "/skills")

    assert handled is True
    assert should_exit is False
    assert "## Skills" in output
    assert "| Skill | Arguments | Source | Description |" in output
    assert "`/deploy`" in output
    assert "Deploy \\| checklist" in output


def test_history_command_renders_readable_markdown_table(tmp_path):
    from bunnybyte.cli import handle_repl_command

    agent = build_agent(tmp_path, ["<final>Line one.\n\nLine two | with pipe and extra spacing.</final>"])
    assert agent.ask("format history output") == "Line one.\n\nLine two | with pipe and extra spacing."

    handled, should_exit, output = handle_repl_command(agent, "/history")

    assert handled is True
    assert should_exit is False
    assert "## Session History" in output
    assert "| # | Topic | ID | Mode | Turns | Updated | Last answer |" in output
    assert "Line one. Line two \\| with pipe and extra spacing." in output


def test_subagent_slash_command_launches_explore_worker(tmp_path):
    from bunnybyte.cli import handle_repl_command

    agent = build_agent(tmp_path, ["<final>Subagent checked README.</final>"])

    handled, should_exit, output = handle_repl_command(
        agent, "/subagent explore inspect README"
    )

    assert handled is True
    assert should_exit is False
    assert "agent_1" in output
    assert "completed" in output or "started" in output


@pytest.mark.asyncio
async def test_tui_help_command_uses_existing_repl_commands(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/help"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        text = "\n".join(assistant_contents(app))
        assert "## 命令" in text
        assert "/memory" in text


@pytest.mark.asyncio
async def test_tui_dream_command_runs_without_blocking_event_loop(tmp_path, monkeypatch):
    import threading
    import time

    from bunnybyte.tui.app import BunnyByteTuiApp

    started = threading.Event()
    release = threading.Event()

    def slow_command(_agent, text):
        assert text == "/dream"
        started.set()
        assert release.wait(timeout=2)
        return True, False, "Dream consolidation complete."

    monkeypatch.setattr("bunnybyte.tui.app.handle_repl_command", slow_command)
    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/dream"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert started.wait(timeout=1)
        assert bar.input.disabled is True
        assert app._command_task_handle is not None
        assert not app._command_task_handle.done()
        assert bar.stop_button.has_class("stoppable")

        ticked = False

        def mark_tick():
            nonlocal ticked
            ticked = True

        app.call_later(mark_tick)
        await pilot.pause(delay=0.1)
        assert ticked is True

        release.set()
        deadline = time.time() + 2
        while bar.input.disabled and time.time() < deadline:
            await pilot.pause(delay=0.05)

        assert bar.input.disabled is False
        assert "Dream consolidation complete." in "\n".join(assistant_contents(app))


@pytest.mark.asyncio
async def test_tui_enter_executes_selected_slash_suggestion(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/"
        bar.update_slash_suggestions()

        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert bar.input.value == ""
        text = "\n".join(assistant_contents(app))
        assert "## 命令" in text
        assert "/help" in text


@pytest.mark.asyncio
async def test_tui_enter_only_completes_argument_commands(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/pl"
        bar.update_slash_suggestions()

        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert bar.input.value == "/plan "
        text = "\n".join(assistant_contents(app))
        assert "mode: plan" not in text


@pytest.mark.asyncio
async def test_tui_resume_command_renders_loaded_session_history(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import UserMessage

    first = build_agent(tmp_path, ["<final>Previous answer.</final>"])
    assert first.ask("previous question") == "Previous answer."
    first_id = first.session["id"]

    second = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(second)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = f"/resume {first_id}"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        text = "\n".join(assistant_contents(app))
        assert "Previous answer." in text
        assert f"已恢复会话 {first_id}" in text
        assert any("previous question" in child.content for child in app.query(UserMessage))
        assert second.session["id"] == first_id


@pytest.mark.asyncio
async def test_final_assistant_message_renders_immediately(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import AssistantMessage

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)
    long_text = "hello " * 300

    async with app.run_test() as pilot:
        app._queue_assistant_stream(long_text)
        await pilot.pause(delay=0.05)

        messages = list(app.query(AssistantMessage))
        assert messages[-1].content == long_text
        assert app._assistant_stream_task is None


@pytest.mark.asyncio
async def test_model_delta_preview_is_throttled(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import AssistantMessage

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)

    async with app.run_test():
        app._append_model_stream_delta("a")
        first = list(app.query(AssistantMessage))[-1].content
        app._append_model_stream_delta("b")
        second = list(app.query(AssistantMessage))[-1].content
        app._append_model_stream_delta("\n")
        third = list(app.query(AssistantMessage))[-1].content

        assert first == "a"
        assert second == "a"
        assert third == "ab\n"


@pytest.mark.asyncio
async def test_retry_notices_are_coalesced(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import AssistantMessage

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)
    notice = "Your previous response could not be executed. Problem: missing leading tag."

    async with app.run_test():
        app._handle_runtime_event({"type": "retry", "content": notice})
        app._handle_runtime_event({"type": "retry", "content": notice})

        messages = list(app.query(AssistantMessage))
        assert len(messages) == 1
        assert "（重复 2 次）" in messages[0].content


@pytest.mark.asyncio
async def test_retry_notices_with_different_previews_are_coalesced_by_problem(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import AssistantMessage

    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)
    first = (
        "Your previous response could not be executed. Problem: tool payload must be valid JSON or supported XML. "
        "Offending output preview: '<'. Return one or more valid <tool> calls, or one <final> answer."
    )
    second = (
        "Your previous response could not be executed. Problem: tool payload must be valid JSON or supported XML. "
        "Offending output preview: '{\"name\":\"agent\",...'. Return one or more valid <tool> calls, or one <final> answer."
    )

    async with app.run_test():
        app._handle_runtime_event({"type": "retry", "content": first})
        app._handle_runtime_event({"type": "retry", "content": second})

        messages = list(app.query(AssistantMessage))
        assert len(messages) == 1
        assert "（重复 2 次）" in messages[0].content
        assert "'{\"name\":\"agent\",...'" in messages[0].content


@pytest.mark.asyncio
async def test_tui_resume_command_renders_tool_history(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import ToolCard

    first = build_agent(tmp_path, [])
    first.record({"role": "user", "content": "inspect files"})
    first.record(
        {
            "role": "tool",
            "name": "list_files",
            "args": {"path": "."},
            "content": "README.md\n",
        }
    )
    first.record({"role": "assistant", "content": "Found README."})
    first_id = first.session["id"]

    second = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(second)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = f"/resume {first_id}"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        cards = list(app.query(ToolCard))
        assert cards
        assert cards[-1].tool_name == "list_files"
        assert cards[-1].args_summary == "."
        assert cards[-1].result_summary == "README.md"


def test_read_file_tool_card_summary_includes_line_range():
    from bunnybyte.tui.widgets import format_tool_args

    summary = format_tool_args("read_file", {"path": "bunnybyte/core/compact.py", "start": 20, "end": 80})

    assert summary == "compact.py · lines 20-80"


@pytest.mark.asyncio
async def test_tui_provider_command_refreshes_welcome_banner(tmp_path):
    from bunnybyte.cli import handle_repl_command
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import InputBar, StatusBar, WelcomeBanner

    agent = build_agent(tmp_path, [])
    agent.model_client.provider = "openai"
    agent.model_client.protocol = "openai"
    agent.model_client.model = "gpt-test"

    class DeepSeekClient:
        provider = "deepseek"
        protocol = "anthropic"
        model = "deepseek-test"
        base_url = "https://api.deepseek.com/anthropic"
        supports_prompt_cache = False

        def complete(self, _prompt, _max_new_tokens, **_kwargs):
            return "<final>ok</final>"

    def switcher(provider):
        assert provider == "deepseek"
        config = type(
            "Config",
            (),
            {
                "name": "deepseek",
                "protocol": "anthropic",
                "model": "deepseek-test",
                "base_url": "https://api.deepseek.com/anthropic",
            },
        )()
        return DeepSeekClient(), config

    agent.provider_switch_factory = switcher
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        assert "gpt-test" in rendered_text(app.query_one(WelcomeBanner))

        bar = app.query_one(InputBar)
        bar.input.value = "/provider deepseek"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert "deepseek-test" in rendered_text(app.query_one(WelcomeBanner))
        assert "model deepseek-test" in rendered_text(app.query_one(StatusBar))
        handled, _, output = handle_repl_command(agent, "/provider")
        assert handled is True
        assert "## Provider" in output
        assert "| Model | `deepseek-test` |" in output


@pytest.mark.asyncio
async def test_tui_stop_button_aborts_running_agent_turn(tmp_path):
    import threading

    from bunnybyte.tui.app import BunnyByteTuiApp

    class BlockingClient:
        provider = "test"
        protocol = "test"
        model = "blocking"

        def __init__(self):
            self.started = threading.Event()
            self.release = threading.Event()
            self.abort_called = False

        def complete(self, messages, max_new_tokens=None, **kwargs):
            self.started.set()
            self.release.wait(timeout=2)
            return "<final>late</final>"

        def abort(self):
            self.abort_called = True
            self.release.set()

    client = BlockingClient()
    agent = build_agent(tmp_path, [])
    agent.model_client = client
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "stop me"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert client.started.wait(timeout=1)
        assert bar.input.disabled is False  # 运行中还能输入补充要求
        assert bar.accepting_steers is True
        assert bar.stop_button.has_class("stoppable")

        await pilot.click("#stop-turn")
        await pilot.pause(delay=0.1)

        assert client.abort_called is True
        assert app._stop_requested is True


@pytest.mark.asyncio
async def test_tui_stop_button_sets_stopping_state_while_agent_turn_is_still_running(tmp_path):
    import threading

    from bunnybyte.tui.app import BunnyByteTuiApp

    class StickyAbortClient:
        provider = "test"
        protocol = "test"
        model = "blocking"

        def __init__(self):
            self.started = threading.Event()
            self.release = threading.Event()
            self.abort_called = False

        def complete(self, messages, max_new_tokens=None, **kwargs):
            self.started.set()
            # 一直卡到测试点完“停止”并检查完状态；固定 1 秒在慢的 CI runner 上会先自己结束
            self.release.wait(timeout=10)
            return "<final>late</final>"

        def abort(self):
            self.abort_called = True

    client = StickyAbortClient()
    agent = build_agent(tmp_path, [])
    agent.model_client = client
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "stop me"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert client.started.wait(timeout=5)
        await pilot.click("#stop-turn")
        await pilot.pause(delay=0.1)

        assert client.abort_called is True
        assert bar.stop_button.disabled is True
        assert bar.stop_button.has_class("stopping")
        client.release.set()


@pytest.mark.asyncio
async def test_tui_stop_button_cancels_running_command_task(tmp_path, monkeypatch):
    import threading

    from bunnybyte.tui.app import BunnyByteTuiApp

    started = threading.Event()
    release = threading.Event()

    def slow_command(_agent, text):
        started.set()
        release.wait(timeout=2)
        return True, False, "finished"

    monkeypatch.setattr("bunnybyte.tui.app.handle_repl_command", slow_command)
    agent = build_agent(tmp_path, [])
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "/dream"
        await pilot.press("enter")
        await pilot.pause(delay=0.1)

        assert started.wait(timeout=1)
        assert app._is_command_running() is True

        await pilot.click("#stop-turn")
        await pilot.pause(delay=0.1)

        assert app._is_command_running() is False
        assert "已请求停止当前命令" in "\n".join(assistant_contents(app))
        release.set()

    from bunnybyte.tui.app import BunnyByteTuiApp

    agent = build_agent(tmp_path, ["<final>Done from TUI.</final>"])
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "ship it"
        await pilot.press("enter")
        await wait_until(pilot, lambda: "Done from TUI." in "\n".join(assistant_contents(app)))


@pytest.mark.asyncio
async def test_tui_renders_tool_card_result(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import ToolCard

    agent = build_agent(
        tmp_path,
        [
            '<tool name="write_file" path="notes/result.txt"><content>ok\n</content></tool>',
            "<final>Wrote it.</final>",
        ],
    )
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "write a file"
        await pilot.press("enter")
        await wait_until(pilot, lambda: "Wrote it." in "\n".join(assistant_contents(app)))

        cards = list(app.query(ToolCard))
        assert cards
        assert cards[-1].status == "success"
        assert (tmp_path / "notes" / "result.txt").read_text(encoding="utf-8") == "ok\n"


@pytest.mark.asyncio
async def test_tui_approval_prompt_controls_risky_tool(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import ConfirmPrompt

    agent = build_agent(
        tmp_path,
        [
            '<tool name="write_file" path="notes/result.txt"><content>ok\n</content></tool>',
            "<final>Wrote it.</final>",
        ],
        approval_policy="ask",
    )
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "write a file"
        await pilot.press("enter")
        await wait_until(pilot, lambda: has_widget(app, ConfirmPrompt))

        await pilot.press("right")
        await pilot.press("enter")
        await wait_until(pilot, lambda: "Wrote it." in "\n".join(assistant_contents(app)))
        assert (tmp_path / "notes" / "result.txt").read_text(encoding="utf-8") == "ok\n"


@pytest.mark.asyncio
async def test_tui_ask_user_prompt_returns_selected_choice(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import AskUserPrompt

    agent = build_agent(
        tmp_path,
        [
            '<tool>{"name":"ask_user","args":{"question":"Ship?","choices":["no","yes"]}}</tool>',
            "<final>User chose yes.</final>",
        ],
    )
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "ask before shipping"
        await pilot.press("enter")
        await wait_until(pilot, lambda: has_widget(app, AskUserPrompt))

        await pilot.press("right")
        await pilot.press("enter")
        await wait_until(pilot, lambda: "User chose yes." in "\n".join(assistant_contents(app)))


@pytest.mark.asyncio
async def test_tui_prompts_memory_scope_for_new_session(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import AskUserPrompt

    agent = build_agent(tmp_path, [], lazy_session=True)
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        await wait_until(pilot, lambda: has_widget(app, AskUserPrompt))

        prompt = app.query_one(AskUserPrompt)
        assert "长期记忆范围" in rendered_text(prompt)

        await pilot.press("escape")
        await pilot.pause(delay=0.1)


@pytest.mark.asyncio
async def test_tui_memory_scope_prompt_can_select_saved_session(tmp_path):
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import AskUserPrompt, MemoryScopeSessionPrompt

    agent = build_agent(tmp_path, [], lazy_session=True)
    agent.session_store.save(
        {
            "id": "prior-session",
            "created_at": "2026-06-20T00:00:00+00:00",
            "topic": "Prior TUI work",
            "workspace_root": str(tmp_path),
            "history": [{"role": "user", "content": "tui notes"}],
        }
    )
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        await wait_until(pilot, lambda: has_widget(app, AskUserPrompt))
        await pilot.press("right")
        await pilot.press("enter")
        await wait_until(pilot, lambda: has_widget(app, MemoryScopeSessionPrompt))

        prompt = app.query_one(MemoryScopeSessionPrompt)
        assert "prior-session" in rendered_text(prompt)

        await pilot.press("tab")
        assert "[✓]" in rendered_text(prompt)
        await pilot.press("enter")
        await wait_until(pilot, lambda: agent.session.get("memory_scope", {}).get("mode") == "selected")

    assert agent.session["memory_scope"] == {
        "mode": "selected",
        "session_ids": ["prior-session"],
    }


@pytest.mark.asyncio
async def test_tui_goal_command_drives_rounds_until_check_passes(tmp_path):
    import shlex
    import sys

    from bunnybyte.core.verification import VerifyConfig
    from bunnybyte.tui.app import BunnyByteTuiApp
    from bunnybyte.tui.widgets import ToolCard

    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "check.py").write_text("import app\nassert app.VALUE == 2\n", encoding="utf-8")
    check = f"{shlex.quote(sys.executable)} -B check.py"
    outputs = [
        '<tool name="read_file" path="app.py"></tool>',
        '<tool name="write_file" path="app.py"><content>VALUE = 2\n</content></tool>',
        "<final>改好了。</final>",
    ]
    agent = build_agent(tmp_path, outputs, verify_config=VerifyConfig(mode="off", max_repair_rounds=0))
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = f'/goal --check "{check}" 让 check.py 通过'
        await pilot.press("enter")
        await wait_until(pilot, lambda: "目标已达成" in "\n".join(assistant_contents(app)))
        # 最终回答先渲染、回合标记后清掉：慢的 runner 上要等回合真正结束再断言。
        await wait_until(pilot, lambda: not app._is_agent_turn_running())
        titles = [card.tool_name for card in app.query(ToolCard)]
        assert titles.count("goal_check") == 1  # 基线一次；本轮的结果沿用回合内验证闸门
        assert agent.session["goal"]["status"] == "achieved"
        assert not app._is_agent_turn_running()


@pytest.mark.asyncio
async def test_tui_keeps_text_before_a_native_tool_call_exactly_once(tmp_path):
    from bunnybyte.providers.base import ModelResult, ModelToolCall
    from bunnybyte.tui.app import BunnyByteTuiApp

    class StreamingClient(ScriptedModelClient):
        def complete(self, prompt, max_new_tokens, on_delta=None, **kwargs):
            text = super().complete(prompt, max_new_tokens, **kwargs)
            if on_delta and text:
                on_delta(text)
            return text

    agent = build_agent(tmp_path, [])
    agent.model_client = StreamingClient(
        [
            ModelResult(text="I'll read README.md first.", tool_calls=[ModelToolCall(id="c1", name="read_file", args={"path": "README.md"})]),
            "Read it.",
        ],
        supports_native_tools=True,
        native_tool_protocol="anthropic",
    )
    app = BunnyByteTuiApp(agent)

    async with app.run_test() as pilot:
        bar = await mounted_input_bar(pilot, app)
        bar.input.value = "look at the readme"
        await pilot.press("enter")
        await wait_until(pilot, lambda: "Read it." in "\n".join(assistant_contents(app)))

        contents = assistant_contents(app)
        assert sum(1 for text in contents if "I'll read README.md first." in text) == 1
