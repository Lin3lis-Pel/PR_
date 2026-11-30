"""The MCP server's review_staged tool, with the fake LLM adapter and real git in a temp repo.

No test calls an LLM: a FakeLLM with no scripted responses fails the test if it is called.
"""

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from mcp_server import server as mcp_module
from mcp_server.staged import StagedError, review_staged
from reviewer.configs import load_config
from reviewer.llm import FakeLLM, LLMError

CONFIG = load_config("v2")
VIEW = "app/views.py"
LOGGED = '    logger.info("signup %s", user.email)\n'


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repo with one commit: app/views.py with a signup function."""
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test")
    _git(tmp_path, "config", "core.autocrlf", "false")
    _write(tmp_path, VIEW, "def signup(user):\n    save(user)\n")
    _git(tmp_path, "add", VIEW)
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def _write(repo: Path, path: str, text: str) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def _stage_logging(repo: Path) -> None:
    _write(repo, VIEW, "def signup(user):\n" + LOGGED + "    save(user)\n")
    _git(repo, "add", VIEW)


def _finding(line: int, confidence: float, category: str = "PII_LOGGING") -> dict:
    return {
        "file": VIEW,
        "line": line,
        "side": "new",
        "category": category,
        "confidence": confidence,
        "article": "Art. 5(1)(c)",
        "explanation": "The signup handler logs the user's email address.",
        "suggested_fix": "Log the user id instead.",
    }


def _answer(*findings: dict) -> str:
    return json.dumps({"findings": list(findings)})


def _sent(llm: FakeLLM) -> str:
    """The user message of the one request the fake received."""
    assert len(llm.requests) == 1
    return llm.requests[0].messages[-1].content


# --- reviewing what is staged -------------------------------------------------------------


def test_reviews_staged_change_and_hides_low_confidence(repo: Path) -> None:
    _stage_logging(repo)
    llm = FakeLLM([_answer(_finding(2, 0.3), _finding(2, 0.9), _finding(3, 0.6, "PII_STORAGE"))])

    result = review_staged(repo, config=CONFIG, llm=llm)

    assert result.status == "reviewed"
    assert [f.confidence for f in result.findings] == [0.9, 0.6]  # highest first
    assert result.hidden_below_min_confidence == 1
    assert "user.email" in _sent(llm)
    assert result.config == "v2"
    assert result.model == "fake/model"
    assert result.provider == "fake"
    assert result.cost_usd == 0.0


def test_min_confidence_is_a_parameter(repo: Path) -> None:
    _stage_logging(repo)
    llm = FakeLLM([_answer(_finding(2, 0.3), _finding(2, 0.9))])

    result = review_staged(repo, min_confidence=0.0, config=CONFIG, llm=llm)

    assert [f.confidence for f in result.findings] == [0.9, 0.3]
    assert result.hidden_below_min_confidence == 0


@pytest.mark.parametrize("value", [-0.1, 1.5])
def test_min_confidence_out_of_range_is_refused(repo: Path, value: float) -> None:
    _stage_logging(repo)
    with pytest.raises(StagedError, match="min_confidence"):
        review_staged(repo, min_confidence=value, config=CONFIG, llm=FakeLLM([]))


def test_new_file_is_reviewed(repo: Path) -> None:
    _write(repo, "app/mail.py", "def send(user):\n    client.post(user.email)\n")
    _git(repo, "add", "app/mail.py")
    llm = FakeLLM([_answer()])

    result = review_staged(repo, config=CONFIG, llm=llm)

    assert result.status == "reviewed"
    assert result.findings == ()
    assert "client.post(user.email)" in _sent(llm)


def test_unstaged_changes_are_not_sent(repo: Path) -> None:
    _stage_logging(repo)
    _write(repo, "app/other.py", "UNSTAGED_MARKER = 1\n")  # untracked
    with (repo / VIEW).open("a", encoding="utf-8", newline="\n") as file:
        file.write("# UNSTAGED_EDIT\n")  # tracked, changed after staging
    llm = FakeLLM([_answer()])

    review_staged(repo, config=CONFIG, llm=llm)

    assert "UNSTAGED" not in _sent(llm)


def test_findings_carry_the_note(repo: Path) -> None:
    _stage_logging(repo)
    result = review_staged(repo, config=CONFIG, llm=FakeLLM([_answer()]))

    assert "OpenRouter" in result.note
    assert "not legal advice" in result.note


# --- nothing to send: no model call ---------------------------------------------------------


def test_nothing_staged_skips_without_a_call(repo: Path) -> None:
    result = review_staged(repo, config=CONFIG, llm=FakeLLM([]))

    assert result.status == "skipped"
    assert "nothing is staged" in (result.reason or "")
    assert "Nothing was sent" in result.note
    assert "OpenRouter" not in result.note


def test_only_unstaged_changes_skips(repo: Path) -> None:
    _write(repo, VIEW, "def signup(user):\n" + LOGGED + "    save(user)\n")  # not added

    result = review_staged(repo, config=CONFIG, llm=FakeLLM([]))

    assert result.status == "skipped"


def test_every_staged_file_ignored_skips(repo: Path) -> None:
    _write(repo, ".gdpr-reviewer.yml", "ignored_paths:\n  - app/**\n")
    _stage_logging(repo)

    result = review_staged(repo, config=CONFIG, llm=FakeLLM([]))

    assert result.status == "skipped"
    assert "ignored_paths" in (result.reason or "")
    assert result.ignored_files == (VIEW,)


def test_ignored_files_are_left_out(repo: Path) -> None:
    _write(repo, ".gdpr-reviewer.yml", "ignored_paths:\n  - fixtures/**\n")
    _write(repo, "fixtures/users.json", '{"email": "IGNORED_FIXTURE@example.com"}\n')
    _git(repo, "add", "fixtures/users.json")
    _stage_logging(repo)
    llm = FakeLLM([_answer()])

    result = review_staged(repo, config=CONFIG, llm=llm)

    assert "IGNORED_FIXTURE" not in _sent(llm)
    assert result.ignored_files == ("fixtures/users.json",)


def test_oversized_diff_skips(repo: Path) -> None:
    _stage_logging(repo)

    result = review_staged(repo, config=CONFIG, llm=FakeLLM([]), max_diff_bytes=50)

    assert result.status == "skipped"
    assert "limit" in (result.reason or "")


# --- errors ---------------------------------------------------------------------------------


def test_unreadable_config_refuses_to_send(repo: Path) -> None:
    _write(repo, ".gdpr-reviewer.yml", "ignored_paths: {app: 1}\n")
    _stage_logging(repo)

    with pytest.raises(StagedError, match=r"\.gdpr-reviewer\.yml"):
        review_staged(repo, config=CONFIG, llm=FakeLLM([]))


def test_not_a_git_repo(tmp_path: Path) -> None:
    with pytest.raises(StagedError, match="git repository"):
        review_staged(tmp_path, config=CONFIG, llm=FakeLLM([]))


def test_missing_folder(tmp_path: Path) -> None:
    with pytest.raises(StagedError, match="no folder"):
        review_staged(tmp_path / "missing", config=CONFIG, llm=FakeLLM([]))


def test_review_error_does_not_quote_the_diff(repo: Path) -> None:
    _stage_logging(repo)
    # Every attempt answers with invalid output that quotes the diff.
    bad = 'not json: logger.info("signup %s", user.email)'
    llm = FakeLLM([bad] * (CONFIG.max_retries + 1))

    with pytest.raises(StagedError) as raised:
        review_staged(repo, config=CONFIG, llm=llm)

    assert "user.email" not in str(raised.value)


def test_fatal_llm_error_is_a_staged_error(repo: Path) -> None:
    _stage_logging(repo)
    llm = FakeLLM([LLMError("no credit", fatal=True)])

    with pytest.raises(StagedError):
        review_staged(repo, config=CONFIG, llm=llm)


# --- the MCP server -------------------------------------------------------------------------


def test_server_lists_one_tool_that_says_where_the_diff_goes() -> None:
    tools = asyncio.run(mcp_module.server.list_tools())

    assert [tool.name for tool in tools] == ["review_staged"]
    assert "OpenRouter" in (tools[0].description or "")


def test_server_tool_reviews_through_the_seam(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stage_logging(repo)
    llm = FakeLLM([_answer(_finding(2, 0.9))])
    monkeypatch.setattr(mcp_module, "get_llm", lambda: llm)
    monkeypatch.setattr(mcp_module, "get_config", lambda: CONFIG)

    result = mcp_module.review_staged_tool(str(repo))

    assert result.status == "reviewed"
    assert result.findings[0].category == "PII_LOGGING"


def test_server_tool_turns_errors_into_tool_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_module, "get_llm", lambda: FakeLLM([]))
    monkeypatch.setattr(mcp_module, "get_config", lambda: CONFIG)

    with pytest.raises(mcp_module.ToolError, match="git repository"):
        mcp_module.review_staged_tool(str(tmp_path))
