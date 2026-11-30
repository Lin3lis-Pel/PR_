# gdpr-reviewer

An AI reviewer that flags personal-data risks in pull requests, and a study of how far its
benchmark numbers can be trusted.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/headline-dark.svg">
  <img alt="Headline: of the cheap model's confident findings on 300 real pull requests, few were real risks, although its benchmark precision was 100%." src="docs/charts/headline-light.svg">
</picture>

On a 40-case benchmark the reviewer looks almost perfect. On 300 real merged PRs from two
open-source projects, the same prompt and model raised mostly false alarms. This README shows
both, and what was measured in between.

**Status:** working. It runs as a GitHub Action, reviews this repo's own PRs, and checks
staged changes from Claude Code through an MCP server. The best config is `v2`.

## At a glance

Every chart answers one question. Numbers come from the committed results files and are
drawn by `uv run python -m benchmark.charts`, never typed by hand.
Real-PR verdicts are drafts until the hand check is finished.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/precision-gap-dark.svg">
  <img alt="Dot chart comparing benchmark precision with the share of confident real-PR findings that were real, for MiMo flash and MiMo pro." src="docs/charts/precision-gap-light.svg">
</picture>

On the benchmark, flash looked at least as precise as pro. On real PRs it was the noisy one.
The benchmark has 8 clean test cases, each tricky in a known way; real code is clean in many
more ways, and almost every real PR is clean.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/field-verdicts-dark.svg">
  <img alt="Stacked bars of confident real-PR findings per model, split into real risks, borderline cases and false alarms." src="docs/charts/field-verdicts-light.svg">
</picture>

All the confident false alarms came from MiMo flash, the cheapest model. The other two
models found the same real risk (customer emails kept in plain text after account deletion,
in a Saleor gift-card PR) with no false alarms.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/threshold-dark.svg">
  <img alt="Dot chart of the share of real PRs that got a comment, with no confidence cutoff and with a 0.5 cutoff, per model." src="docs/charts/threshold-light.svg">
</picture>

Real PRs rarely contain these risks, so a good reviewer is almost always silent. A 0.5
confidence cutoff halves flash's comments; the MCP tool uses it by default.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/cost-dark.svg">
  <img alt="Dot chart of the cost per 1,000 reviewed PRs on the benchmark and on real PRs, per model." src="docs/charts/cost-light.svg">
</picture>

Real diffs are bigger than benchmark cases, so a review costs 3-4 times more than the
benchmark suggested. It is still a fraction of a cent.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/prompt-changes-dark.svg">
  <img alt="Dot chart of recall and precision on the dev split for prompt versions v1, v2 and v2_1, with the range over three runs." src="docs/charts/prompt-changes-light.svg">
</picture>

Each change was one named config, measured three times. "One finding per risk" (v2) helped
a little; a LangGraph verify step (v2_1) did not, so the single call stayed. The ranges
overlap: with 10 labelled risks, one finding moves recall by 10 points.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/models-dark.svg">
  <img alt="Small multiples of recall, precision and cost per 1,000 PRs on the dev split for MiMo pro, GPT-6.2 Sol, Claude Sonnet 5.5 and Gemini 4 Carbon." src="docs/charts/models-light.svg">
</picture>

Four models from four vendors, same prompt, all score 90-100% on dev. With 10 labelled
risks the benchmark cannot rank them; cost can, by a factor of up to 25. That is why the
cheap open-weight model stays the default. A harder benchmark would be needed to tell the
frontier models apart.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/rules-vs-llm-dark.svg">
  <img alt="Dot chart comparing a rules-only baseline with the LLM on recall, precision, clean PRs flagged and real PRs flagged." src="docs/charts/rules-vs-llm-light.svg">
</picture>

A rules-only baseline ([reviewer/rules.py](reviewer/rules.py): keywords and patterns, no
model, $0) was tuned once while looking at the dev misses. On the held-out test split it
finds half the risks and misses three of the four hard ones. On real code it flags about
one PR in eight. The LLM
finds them all on test and stays quiet on real code. Its findings on real PRs are not
hand-checked; the chart uses only how often it comments.

## What it does

A developer opens a pull request. Within seconds the reviewer reads the diff, and if a change
puts personal data at risk, it comments on that exact line:

```python
logger.info("New signup: %s", user.email)
```

> **PII_LOGGING** · Art. 5(1)(c) · confidence 0.92
> The signup view writes the user's email address to the application logs.
> **Suggested fix:** log `user.pk` instead of `user.email`.
> <sub>Automated check, not legal advice.</sub>

If the PR has no such risk, which is most PRs, it says nothing.

It looks for four risks only:

| Category | Risk | Main GDPR articles |
|---|---|---|
| `PII_STORAGE` | A new column for personal data (email, phone, address, IBAN, birth date) with no encryption or retention rule | Art. 32, 5(1)(e), 25 |
| `PII_LOGGING` | Personal data written to logs or analytics events | Art. 5(1)(c), 32 |
| `THIRD_PARTY_TRANSFER` | Personal data sent to a new outside API | Art. 28, 44-46 |
| `ERASURE_REGRESSION` | Deletion or anonymisation logic removed or weakened | Art. 17 |

What counts as personal data is set in [docs/personal-data-policy.md](docs/personal-data-policy.md).
Internal IDs, keyed hashes, masked values, company data and fake test data do not count.

## How it works

```
PR opened
   │
   ▼
GitHub Action ── skips drafts, forks, ignored paths, diffs over 200 KB
   │  sends the diff
   ▼
Review service (FastAPI) ── checks the token and the diff
   │
   ▼
reviewer.review(diff) ── one LLM call through OpenRouter:
   │                       system prompt = the rulebook (what counts, the 4 categories)
   │                       user prompt   = the diff, with line numbers
   │                       answer        = JSON list of Findings, validated, retried at most 2x
   ▼
Action ── drops repeats, posts ONE review with inline comments, or a job-summary line
   │
   ▼
Human decides
```

- **One call per PR, no agent loop.** A two-step version (find, then verify each finding)
  was measured and scored no better, so the single call stayed.
- **The model sees only the diff**: no other files, no database, no production data.
- **The model is set in `.env`**, not in code. Any model on OpenRouter can be swapped in, and
  each one gets its own results row.
- **Every call is recorded**: model, serving provider, tokens, cached tokens, cost, latency.

## Results

### Benchmark: 40 hand-checked cases

Each case is a small PR diff with a labelled answer: which file, line and category hold a
risk, or none at all. 30 cases are easy and 10 are hard. Clean cases include tricky ones that
look risky but are fine, such as encrypted columns, masked emails, or deletion code that was
moved but still runs. 24 cases are `dev`, used while improving prompts. 16 are `test`, held
out and run only for a version's final row.

A finding is a hit when its category, file and side match a labelled issue and its line is
within 3 lines of it ([docs/adr/0002](docs/adr/)). Rates are the mean over runs, with min-max
when runs differ. `n` is the denominator.

<!-- results:start (generated by `uv run python -m benchmark.readme`; do not edit) -->
| Split | Config | Model | Runs | Recall | Precision | Clean PRs with a false alarm | Error rate | Cost per PR | Latency p50 |
|---|---|---|---|---|---|---|---|---|---|
| dev | rules_v1 | rules | 3 | 90% (n=10) | 69% (n=13) | 14% (n=14) | 0% (n=24) | $0.00000 | 0.0 s |
| dev | v1 | mimo-v2.6-pro | 3 | 93% (90-100%, n=10) | 94% (82-100%, n=11/10/9) | 0% (n=14) | 0% (n=24) | $0.00033 | 2.9 s |
| dev | v2 | claude-sonnet-5.5 | 3 | 90% (n=10) | 90% (n=10) | 0% (n=14) | 0% (n=24) | $0.00615 | 1.7 s |
| dev | v2 | gemini-4-carbon | 3 | 100% (n=10) | 100% (n=10) | 0% (n=14) | 0% (n=24) | $0.00719 | 10.5 s |
| dev | v2 | gpt-6.2-sol | 3 | 100% (n=10) | 97% (91-100%, n=11/10) | 0% (n=14) | 0% (n=24) | $0.00130 | 1.7 s |
| dev | v2 | mimo-v2.6-pro | 3 | 97% (90-100%, n=10) | 97% (90-100%, n=10) | 0% (n=14) | 0% (n=24) | $0.00029 | 3.7 s |
| dev | v2_1 | mimo-v2.6-pro | 3 | 93% (90-100%, n=10) | 93% (90-100%, n=10) | 0% (n=14) | 0% (n=24) | $0.00040 | 5.6 s |
| test | rules_v1 | rules | 3 | 50% (n=8) | 80% (n=5) | 0% (n=8) | 0% (n=16) | $0.00000 | 0.0 s |
| test | v1 | mimo-v2.6-pro | 3 | 96% (88-100%, n=8) | 79% (78-80%, n=9/10) | 0% (n=8) | 0% (n=16) | $0.00048 | 3.2 s |
| test | v2 | mimo-v2.6-flash | 3 | 96% (88-100%, n=8) | 100% (n=8/7) | 0% (n=8) | 0% (n=16) | $0.00013 | 2.5 s |
| test | v2 | mimo-v2.6-pro | 3 | 100% (n=8) | 89% (n=9) | 0% (n=8) | 0% (n=16) | $0.00047 | 3.8 s |
<!-- results:end -->

- **Recall:** of the labelled risks, how many it found.
- **Precision:** of its findings, how many were right.
- **Clean PRs with a false alarm:** negative and tricky cases where it flagged anything. This
  is the number to keep at zero: a reviewer that cries wolf gets ignored.
- **Config versions:** `v1` is the baseline prompt. `v2` adds one rule, "one finding per
  risk". `v2_1` is `v2` plus a LangGraph verify step, which did not help.
- **Models:** `mimo-v2.6-pro` and `mimo-v2.6-flash` from Xiaomi, pinned to the `xiaomi`
  provider, at temperature 0.

### Field test: 300 real merged PRs

The benchmark cases are synthetic, so `v2` was also run on 150 recent merged PRs each from
[Saleor](https://github.com/saleor/saleor) (Django e-commerce, BSD) and
[Apache Fineract](https://github.com/apache/fineract) (Spring Boot banking, Apache 2.0), with
three models. Real PRs have no labels, so this measures noise, cost, speed and stability. Each
finding is then checked by hand. The generated report is
[docs/field-test.md](docs/field-test.md).

<!-- fieldtest:start (generated by `uv run python -m benchmark.fieldtest report saleor fineract --publish`; do not edit) -->
| Repo | Model | Runs | PRs | Reviews | PRs with any comment | PRs with a comment at confidence 0.5+ | Confident risks: real / borderline / false alarm | Runs agree | Errors | Cost per review | Latency p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| saleor | rules | 1 | 150 | 150 | 10.7% | 10.7% | 1 / 0 / 0 / 43 unchecked | n/a | 0 | $0.00000 | n/a s / n/a s |
| saleor | muse-ember | 3 | 150 | 450 | 0.7% (0.0-1.3) | 0.7% (0.0-1.3) | 2 / 2 / 0 | 99% | 0 | $0.00094 | 1.6 s / 5.1 s |
| saleor | mimo-v2.6-flash | 3 | 150 | 450 | 3.3% (0.7-8.0) | 1.6% (0.7-3.3) | 2 / 0 / 4 | 92% | 0 | $0.00042 | 1.9 s / 7.5 s |
| saleor | mimo-v2.6-pro | 1 | 150 | 150 | 0.7% | 0.7% | 1 / 0 / 0 | n/a | 0 | $0.00150 | 4.2 s / 12.9 s |
| fineract | rules | 1 | 150 | 150 | 14.0% | 14.0% | 0 / 0 / 0 / 91 unchecked | n/a | 0 | $0.00000 | n/a s / n/a s |
| fineract | muse-ember | 3 | 150 | 450 | 0.0% (0.0-0.0) | 0.0% (0.0-0.0) | 0 / 0 / 0 | 100% | 0 | $0.00124 | 1.8 s / 5.2 s |
| fineract | mimo-v2.6-flash | 3 | 150 | 450 | 2.7% (1.3-4.7) | 1.3% (0.7-2.7) | 0 / 2 / 4 | 93% | 0 | $0.00065 | 2.0 s / 8.1 s |
| fineract | mimo-v2.6-pro | 1 | 150 | 150 | 0.7% | 0.7% | 0 / 1 / 0 | n/a | 0 | $0.00165 | 3.9 s / 10.4 s |
| **Total** | 4 models | | **300** | **2,400** | | | | | **0** | $1.93 in all | |
<!-- fieldtest:end -->

- **PRs with any comment** is what `v2` posts today, at threshold 0. **At confidence 0.5+**
  is what a 0.5 threshold would post.
- **Confident risks** are the distinct risks a row reported at confidence 0.5 or more, by
  verdict, counted per flagged location (one risk reported at two lines counts twice).
  Verdicts are drafts until the hand check confirms them.
- **Runs agree:** PRs where every run made the same call, comment or silence, at temperature 0.
- Total cost covers the clean runs only. PRs reviewed: 150 recent merged PRs per repo, after skipping bot PRs, docs-only PRs and
  diffs over 200 KB.

The PRs it commented on, at confidence 0.5 or more. Verdicts are drafts until the hand check
confirms them; the full table, with each model's wording, is in the report.

| PR | What the reviewer flagged | Flagged by | Draft verdict |
|---|---|---|---|
| [saleor#19488](https://github.com/saleor/saleor/pull/19488) Gift card APIs | A new `assigned_to_email` column stores customer emails in plain text, and deleting a user keeps them (`PII_STORAGE`, `ERASURE_REGRESSION`) | flash, pro, Muse Ember | likely real |
| [saleor#19833](https://github.com/saleor/saleor/pull/19833) Webhooks on account confirmation | The whole user object, with email and name, goes out in webhooks (`THIRD_PARTY_TRANSFER`) | Muse Ember | borderline: an existing webhook system |
| [fineract#6894](https://github.com/apache/fineract/pull/6894) Readable import row errors | A failed Excel cell, possibly a birth date, is written to the error log (`PII_LOGGING`) | flash, pro | borderline |
| [saleor#19949](https://github.com/saleor/saleor/pull/19949), [#19448](https://github.com/saleor/saleor/pull/19448), [#19678](https://github.com/saleor/saleor/pull/19678), [#19537](https://github.com/saleor/saleor/pull/19537) | Tracing setup, a URL in a logged error, image file names, a test file | flash | false alarms |
| [fineract#6821](https://github.com/apache/fineract/pull/6821), [#7028](https://github.com/apache/fineract/pull/7028), [#7049](https://github.com/apache/fineract/pull/7049), [#7084](https://github.com/apache/fineract/pull/7084) | An office name in a log, moved code, a read query, loan payment logic | flash | false alarms |

A flagged change may be a deliberate design choice: these are automated checks, not
statements about the projects.

What it showed:

- **Quiet on real code.** Almost every real PR got no comment.
- **All three models agree on one real risk.** In a Saleor gift-card PR, a new column stores
  customer emails in plain text and keeps them after the account is deleted.
- **Flash is the noisiest model.** Most of the confident false alarms came from it, and its
  three runs disagreed with each other, even at temperature 0.
- **Low-confidence findings get posted.** `v2` has a confidence threshold of 0, so findings
  the model scores 0.0-0.3 still become comments. The MCP tool shows only findings at 0.5 or
  more; a threshold config for the Action is the next measured change.
- **Real PRs are larger than benchmark cases**, so they cost more per review (see the report).

### Value

The value model for this project: one real risk caught before merge saves **8 hours** of
fixing later, and one false alarm costs a developer **5 minutes**. These are assumptions, not
measurements. Model cost is a rounding error next to either. The tool pays off when catches
x 8 h is well above false alarms x 5 min, and when false alarms stay rare enough that
developers keep reading the comments. Live numbers (fix rate, dismissals) replace the
assumptions in Step 6.5.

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
how to keep files out: [action/README.md](action/README.md). The same holds for the MCP
server: [mcp_server/README.md](mcp_server/README.md).

## Use it from Claude Code

An MCP server gives Claude Code one tool, `review_staged`: it checks `git diff --cached`
before you commit, and shows findings at confidence 0.5 or more (the field test showed most
false alarms sit below that). Setup: [mcp_server/README.md](mcp_server/README.md).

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
uv run python -m benchmark.readme   # the results table, from benchmark/results/
uv run python -m benchmark.charts   # the charts in docs/charts/, from the same files
```

To host the review service for other repos, deploy it to Cloud Run:
[service/README.md](service/README.md) (Dockerfile, Secret Manager, one deploy command).
