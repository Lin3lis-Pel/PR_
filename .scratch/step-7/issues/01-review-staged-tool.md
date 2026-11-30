# 01: review_staged tool

**What to build:** `mcp_server/` with one MCP tool, `review_staged`, as in the spec (The
tool). Test-first: seams are the `LLM` adapter (fake in tests) and real `git` in a temp
repo.

**Blocked by:** PR #1 merged, branch `step-7-mcp` from `main`

**Status:** done (2026-11-30)

- [x] Add `mcp` as a runtime dependency; commit `uv.lock`.
- [x] Make the Action's ignored-path reader and matcher public, behaviour unchanged.
- [x] `review_staged(repo_path, min_confidence=0.5)` with the outputs and errors in the
      spec; every case in the spec's Tests section has a test.
- [x] `uv run python -m mcp_server` starts the stdio server.
- [x] ruff check, ruff format --check and pytest pass.
