# GDPR PR Reviewer: MCP server for Claude Code

One tool, `review_staged`, checks the staged changes of a git repo for the four risks the
reviewer covers: personal data stored without protection (`PII_STORAGE`), written to logs
(`PII_LOGGING`), sent to a new third party (`THIRD_PARTY_TRANSFER`), or erasure logic
weakened (`ERASURE_REGRESSION`). Use it before you commit, the way the GitHub Action is used
before you merge.

## Before you install it: where your code goes

Each call sends the staged diff to [OpenRouter](https://openrouter.ai) and from there to
the upstream model provider (the model and provider in this repo's `.env`). Nothing else
leaves the machine: not unstaged changes, not other files, not database contents.

To keep files out, list them under `ignored_paths` in the reviewed repo's
`.gdpr-reviewer.yml` (same format as the Action:
[action/README.md](../action/README.md#gdpr-revieweryml)). Ignored files are removed before
anything is sent. If that file can't be read, nothing is sent.

## Setup

1. Clone this repo and run `uv sync`.
2. Put `OPENROUTER_API_KEY`, `GDPR_REVIEWER_MODEL` and `GDPR_REVIEWER_PROVIDER` in its
   `.env` (see `.env.example`). Optional: `GDPR_REVIEWER_CONFIG` (default `v2_2`) and
   `GDPR_REVIEWER_MAX_DIFF_BYTES` (default 200,000).
3. Register the server with Claude Code (use your clone's absolute path):

   ```
   claude mcp add gdpr-reviewer -- uv run --directory /path/to/PR_ python -m mcp_server
   ```

   Add `--scope user` to have it in every project, not only the current one.

In Claude Code, ask for it in plain words ("check my staged changes for GDPR risks"), or
check that it is connected with `/mcp`.

## The tool

`review_staged(repo_path, min_confidence=0.5)`

- `repo_path`: absolute path of the git repo to check. The server runs from this repo's
  folder, so it can't guess the caller's project; Claude Code passes its own.
- `min_confidence`: findings below it are hidden and only counted. The default 0.5 comes
  from the [field test](../docs/field-test.md): the cheap model's false alarms were mostly
  below it. Pass `0` to see everything.

It returns `status` (`reviewed` or `skipped`), the `findings` (file, new-file line, side,
category, GDPR article, explanation, suggested fix, confidence; highest first), how many
were hidden, which files `ignored_paths` left out, and the config, model, serving provider,
cost and latency of the call.

No model call is made, and so nothing is sent, when nothing is staged, when every staged
file is ignored, when only renames or binary files are staged, or when the diff is over the
size limit. A failed review is a tool error that never quotes your code.

Automated check, not legal advice.
