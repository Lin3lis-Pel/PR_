# gdpr-reviewer

An AI reviewer that catches personal-data risks in pull requests, with published numbers on
how often it's right.

**Status:** early development. The benchmark results table will appear here once the first
reviewer version is measured.

## Guardrails around the model

The model makes one call per pull request. Plain code runs before and after that call, and a
human makes every decision.

```
PR opened ─► Action: skip? ─► service: diff OK? ─► model call ─► answer valid? ─► filter ─► one review comment ─► human
```

**Before the model call** (a refused PR costs nothing):

- The Action skips draft PRs and PRs from forks, which get no workflow secrets.
- It skips a PR whose changed files all match `ignored_paths` in `.gdpr-reviewer.yml`, and
  a diff over 200,000 bytes.
- The service needs a bearer token. It refuses an empty, oversized or unparseable diff.

**The model call:**

- Temperature 0. The prompt tells the model to stay silent when unsure: a false alarm on a
  clean PR costs more than a missed issue.
- The answer has to validate against a fixed schema (`Finding`: file, line, category, GDPR
  article, explanation, suggested fix, confidence). An invalid answer is retried at most
  twice. If it still fails, the service returns an error and nothing is posted.

**After the model call:**

- Findings under the config's confidence threshold are dropped.
- A finding whose line is not in the diff is listed in the review body, not posted as an
  inline comment on a made-up line.
- The same risk on the same line content is posted once, and never again on a later push.
- The service logs metadata only: never the diff, the finding text or the token.

**The human:**

- The reviewer only comments. It never requests changes, blocks a merge or edits code.
- Every comment ends with "Automated check, not legal advice."
- The planned learning step (Step 6.5) only opens PRs that change `.gdpr-reviewer.yml`, and a
  human merges each one.

**The benchmark** checks whether the answers are right, not only whether they are well
formed. That covers recall, precision, false alarms on clean PRs, cost and latency, on 40
hand-checked cases with a held-out test split that is never used for tuning. The rules are
in [CLAUDE.md](CLAUDE.md) and [docs/adr/](docs/adr/).

## Related work

OpenAI's cookbook [SchemaFlow: Agentic Database Change Impact Analysis, SQL Generation, and
Eval Guardrails](https://developers.openai.com/cookbook/examples/partners/schemaflow_design_guide/schemaflow_cookbook.md)
follows the same pattern for database changes. The problem it starts from: in big companies,
changing a database is slow and risky. A request like "add a loyalty tier column for
customers" passes through many people: product, data engineers, database admins, analysts.
Each handoff loses context. Someone forgets that a report depends on that table, or that the
column needs a default value. Things break.

SchemaFlow reviews a proposed change with structured output, runs code checks between steps,
and leaves the decision to an engineer. This project differs in three ways:

- **One call instead of a chain of agents.** A two-step version (detect, then verify each
  finding: config `v2_1`, built with LangGraph) was built and measured, and it scored no
  better than the single call. The single call stayed.
- **Evals measure correctness.** SchemaFlow's checks test that each step's output is complete
  and consistent. Here each case has a labelled answer: file, line, side and category. The
  scorer counts hits, misses and false alarms against it, three runs per config.
- **Any model.** Calls go through OpenRouter, and the model is set in `.env`. Each results
  row is a config × model pair, so prompts and models are compared on the same cases.

## This tool is itself a data transfer

The reviewer sends the diffs it reviews to [OpenRouter](https://openrouter.ai) and from
there to the upstream model provider. The GitHub Action's setup docs say what is sent and
how to keep files out: [action/README.md](action/README.md).

## This repo reviews its own pull requests

Every PR here is reviewed by the GDPR PR Reviewer: a workflow starts the review service
inside the job and runs the Action against it. Three paths are left out of that review, in
[.gdpr-reviewer.yml](.gdpr-reviewer.yml):

- `benchmark/cases/`: each case is a diff full of fake personal data, written so the
  reviewer has something to find. Reviewing them would comment on every case.
- `benchmark/results/`: the reviewer's own findings on those cases.
- `tests/fixtures/`: test inputs of the same kind.

Everything else is reviewed, tests included. Under the
[policy](docs/personal-data-policy.md), clearly fake data in tests is not a finding, so
test PRs also check that rule live.

## Development

```
uv sync
uv run pytest
uv run ruff check .
```
