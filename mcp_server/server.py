"""The MCP server: one tool, review_staged, over stdio. The model, provider and key come from
this repo's .env (reviewer/config.py); the config from GDPR_REVIEWER_CONFIG (default v2_2).

Run: uv run python -m mcp_server. Nothing but MCP messages may go to stdout.
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from mcp_server.staged import (
    DEFAULT_MAX_DIFF_BYTES,
    DEFAULT_MIN_CONFIDENCE,
    StagedError,
    StagedReview,
    review_staged,
)
from reviewer.config import ENV_FILE, settings_from_environment
from reviewer.configs import ReviewConfig, load_config
from reviewer.llm import LLM, OpenRouterLLM

CONFIG_VAR = "GDPR_REVIEWER_CONFIG"
MAX_DIFF_VAR = "GDPR_REVIEWER_MAX_DIFF_BYTES"
DEFAULT_CONFIG = "v2_2"

__all__ = ["ToolError", "get_config", "get_llm", "review_staged_tool", "server"]


@lru_cache(maxsize=1)
def get_llm() -> LLM:
    return OpenRouterLLM(settings_from_environment())


@lru_cache(maxsize=1)
def get_config() -> ReviewConfig:
    load_dotenv(ENV_FILE, override=False)
    return load_config(os.environ.get(CONFIG_VAR, "").strip() or DEFAULT_CONFIG)


def _max_diff_bytes() -> int:
    raw = os.environ.get(MAX_DIFF_VAR, "").strip()
    return int(raw) if raw.isdigit() and int(raw) > 0 else DEFAULT_MAX_DIFF_BYTES


server = MCPServer(
    name="gdpr-reviewer",
    instructions=(
        "Checks staged git changes for four GDPR risks: personal data stored without "
        "protection, written to logs, sent to a new third party, or erasure logic weakened."
    ),
)


@server.tool(name="review_staged")
def review_staged_tool(
    repo_path: str, min_confidence: float = DEFAULT_MIN_CONFIDENCE
) -> StagedReview:
    """Review the staged changes (git diff --cached) of a git repository for personal-data
    risks: PII_STORAGE, PII_LOGGING, THIRD_PARTY_TRANSFER and ERASURE_REGRESSION.

    The staged diff is sent to OpenRouter and the upstream model provider. Files matching
    ignored_paths in the repo's .gdpr-reviewer.yml are left out and never sent.

    repo_path: absolute path of the git repository to check.
    min_confidence: findings below this are hidden and only counted (0 to 1, default 0.5).

    Each finding has file, line (new-file numbering), side, category, GDPR article,
    explanation, suggested fix and confidence. Automated check, not legal advice.
    """
    try:
        return review_staged(
            repo_path,
            min_confidence=min_confidence,
            config=get_config(),
            llm=get_llm(),
            max_diff_bytes=_max_diff_bytes(),
        )
    except StagedError as error:
        raise ToolError(str(error)) from None
