# 02: Register in Claude Code, docs, close Step 7

**What to build:** Setup docs and one real check.

**Blocked by:** 01

**Status:** done (2026-11-30)

- [x] `mcp_server/README.md`: the `claude mcp add` command, the `.env` it needs, what
      leaves the machine, the `min_confidence` default and why.
- [x] Main README: a short "Use it from Claude Code" section.
- [x] Manual check (user's OK): a staged `logger.info(..., user.email)` in a temp repo,
      called over stdio with the MCP client, came back as `PII_LOGGING`, `app/views.py:7`,
      confidence 0.95; v2 x `xiaomi/mimo-v2.6-pro` served by Xiaomi, $0.00068, 4.5 s.
      Registering it in the user's own Claude Code is left to the user (command in the
      README).
- [x] CLAUDE.md: status line, `mcp_server/` layout line, the run command, `review_diff`
      removed.
