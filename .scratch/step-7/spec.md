# Step 7: MCP server for Claude Code

## Goal

Let a developer (or Claude Code itself) check staged changes for the four GDPR risks
before committing. The server is a thin wrapper around `review()`, like `service/` and
`action/`: no review logic of its own.

## Decisions (agreed 2026-11-30)

- **One tool: `review_staged`.** `review_diff` and a branch review were considered and
  left out; CLAUDE.md is updated to match.
- **Noise:** the tool takes `min_confidence` (default 0.5) and says how many findings
  below it were hidden. Configs, the service, the Action and the benchmark are unchanged.
  The default comes from the field test: the cheap model's false alarms were mostly
  below 0.5.
- **Library:** the official `mcp` Python SDK, stdio transport. It is 2.x, where FastMCP
  is renamed `MCPServer` (`mcp.server.mcpserver`).
- **In-process:** the tool calls `review()` directly with the model, provider and key
  from this repo's `.env`, and the config from `GDPR_REVIEWER_CONFIG` (default `v2`),
  like the service.
- **Branch:** `step-7-mcp` from `main`, after the user merges PR #1.
- Repo context, v3 and Step 6.5 are on hold (see `.scratch/v3/`).

## The tool

`review_staged(repo_path: str, min_confidence: float = 0.5)`

- `repo_path` is required: the absolute path of the git repo to check. The server runs
  with its working directory in this repo (`uv run --directory`), so it can't guess the
  caller's project.
- Reads `git -C <repo_path> diff --cached --no-color --no-ext-diff`. Not a git repo, or
  git missing: a clear tool error.
- Drops files matching `ignored_paths` in `<repo_path>/.gdpr-reviewer.yml`, with the
  Action's own reader and globs (made public in `action/review_pr.py`, so there is one
  implementation). An unreadable config: a tool error, and nothing is sent.
- No model call when nothing is staged, when every staged file is ignored, or when the
  diff is larger than `GDPR_REVIEWER_MAX_DIFF_BYTES` (default 200 KB, as the service).
- Returns structured output:
  - `findings`: the `Finding` fields, at or above `min_confidence`, highest first;
  - `hidden_below_min_confidence`: count;
  - `ignored_files`: paths left out;
  - `config`, `model`, `provider`, `cost_usd`, `latency_s`;
  - `note`: the data-transfer sentence and the "automated check, not legal advice"
    footer.
- A `ReviewError` becomes a tool error that never quotes the diff or the model's output.
- The tool's description says the staged diff is sent to OpenRouter and the upstream
  provider.
- Nothing is written to stdout except MCP messages; no diff or finding text is logged.

## Tests (no LLM calls)

- The tool function is tested directly: fake LLM adapter injected, real `git` in a
  `tmp_path` repo (staged add, staged change, nothing staged, unstaged-only change, all
  files ignored, not a repo, oversized diff, `ReviewError`, `min_confidence` filtering and
  the hidden count).
- The server lists exactly one tool, `review_staged`, with the data-transfer sentence in
  its description.
- The Action's tests still pass after its ignored-path helpers become public.

## Done when

- `uv run python -m mcp_server` starts the stdio server.
- `mcp_server/README.md` shows how to register it (`claude mcp add ...`) and says what
  leaves the machine.
- Manual check: registered in Claude Code, one real `review_staged` call on a test repo
  with a staged change (costs about $0.001; needs the user's OK).
- CLAUDE.md status line and repo layout updated; ruff and pytest pass.
