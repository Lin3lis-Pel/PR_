"""review_staged: the staged changes of a git repo, through review(). No review logic here.

The server in server.py only adds the MCP layer; this module is what the tests drive, with
the fake LLM adapter and a real git repo.
"""

import subprocess
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from action.review_pr import ConfigError, filter_ignored
from reviewer.configs import ReviewConfig
from reviewer.llm import LLM
from reviewer.review import ReviewError, review
from reviewer.schemas import Finding

CONFIG_FILE = ".gdpr-reviewer.yml"
DEFAULT_MIN_CONFIDENCE = 0.5
DEFAULT_MAX_DIFF_BYTES = 200_000  # the service's default
GIT_TIMEOUT_S = 30
FOOTER = "Automated check, not legal advice."
NOTE = f"The staged diff was sent to OpenRouter and the upstream model provider. {FOOTER}"
SKIPPED_NOTE = f"Nothing was sent. {FOOTER}"


class StagedError(Exception):
    """Nothing was reviewed. The message never quotes the diff or the model's output."""


class StagedReview(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["reviewed", "skipped"]
    reason: str | None = None  # why it was skipped; nothing was sent then
    findings: tuple[Finding, ...] = ()  # at or above min_confidence, highest first
    hidden_below_min_confidence: int = 0
    ignored_files: tuple[str, ...] = ()  # staged files left out by ignored_paths
    config: str
    model: str
    provider: str | None = None  # upstream provider that served the call
    cost_usd: float | None = None
    latency_s: float = 0.0
    note: str = NOTE


def review_staged(
    repo_path: str | Path,
    *,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    config: ReviewConfig,
    llm: LLM,
    max_diff_bytes: int = DEFAULT_MAX_DIFF_BYTES,
) -> StagedReview:
    if not 0.0 <= min_confidence <= 1.0:
        raise StagedError(f"min_confidence must be between 0 and 1, got {min_confidence}")
    repo = Path(repo_path)

    def skipped(reason: str, ignored: tuple[str, ...] = ()) -> StagedReview:
        return StagedReview(
            status="skipped",
            reason=f"{reason}; nothing was sent",
            ignored_files=ignored,
            config=config.name,
            model=llm.model,
            note=SKIPPED_NOTE,
        )

    diff = _staged_diff(repo)
    if not diff.strip():
        return skipped("nothing is staged")
    config_file = repo / CONFIG_FILE
    config_text = config_file.read_text(encoding="utf-8") if config_file.is_file() else ""
    try:
        filtered = filter_ignored(diff, config_text)
    except ConfigError as error:
        raise StagedError(f"{CONFIG_FILE}: {error}. Nothing was sent.") from None
    if filtered.ignored and not filtered.diff:
        return skipped(
            f"every staged file matches ignored_paths in {CONFIG_FILE}", filtered.ignored
        )
    if not filtered.has_changes:
        return skipped("the staged diff has no changed lines (only renames or binary files)")
    size = len(filtered.diff.encode("utf-8"))
    if size > max_diff_bytes:
        return skipped(f"the staged diff is {size:,} bytes, over the {max_diff_bytes:,}-byte limit")

    try:
        result = review(filtered.diff, config=config, llm=llm)
    except ReviewError as error:
        # Only the error's kind: its message can quote the model's output, and so the diff.
        kind = "the model provider refused the request" if error.fatal else "no usable answer"
        raise StagedError(f"The review failed: {kind}. Try again later.") from None

    ranked = sorted(result.findings, key=lambda finding: -finding.confidence)
    shown = tuple(finding for finding in ranked if finding.confidence >= min_confidence)
    providers = [call.provider for call in result.calls if call.provider]
    return StagedReview(
        status="reviewed",
        findings=shown,
        hidden_below_min_confidence=len(ranked) - len(shown),
        ignored_files=filtered.ignored,
        config=config.name,
        model=llm.model,
        provider=providers[-1] if providers else None,
        cost_usd=result.cost_usd,
        latency_s=result.latency_s,
    )


def _staged_diff(repo: Path) -> str:
    if not repo.is_dir():
        raise StagedError(f"there is no folder at {repo}")
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), "diff", "--cached", "--no-color", "--no-ext-diff"],
            capture_output=True,
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError:
        raise StagedError("git is not installed or not on PATH") from None
    except subprocess.TimeoutExpired:
        raise StagedError(f"git diff took longer than {GIT_TIMEOUT_S} s") from None
    if completed.returncode != 0:
        raise StagedError(f"{repo} is not a git repository (or git diff failed)")
    return completed.stdout.decode("utf-8", errors="replace")
