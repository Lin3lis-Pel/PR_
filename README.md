# gdpr-reviewer

An AI reviewer that flags personal-data risks in pull requests, and a study of how far its
benchmark numbers can be trusted.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/headline-dark.svg">
  <img alt="Headline: of the cheap model's confident findings on 300 real pull requests, few were real risks, although its benchmark precision was 100%." src="docs/charts/headline-light.svg">
</picture>

On a 40-case benchmark the reviewer looks almost perfect. On 300 real merged PRs, the
cheapest model raised mostly false alarms, and tracing them back found two causes: one run
that the provider served differently, and patterns the prompt did not rule out. A checklist
built from those false alarms then removed every false alarm on 150 PRs from a third
project it had never seen, and caught that project's one real risk in every run.

It runs as a [GitHub Action](action/README.md) and as an [MCP tool for Claude
Code](mcp_server/README.md). The best measured config is `v2_2` with MiMo flash; both run `v2_2` by default.

## Results

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/precision-gap-dark.svg">
  <img alt="Dot chart comparing benchmark precision with the share of confident real-PR findings that were real, for MiMo flash and MiMo pro." src="docs/charts/precision-gap-light.svg">
</picture>

The benchmark's 8 clean test cases are each tricky in a known way. Real code is clean in
many more ways, and almost every real PR is clean, so noise shows up only in the field.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/field-verdicts-dark.svg">
  <img alt="Stacked bars of confident real-PR findings per model, split into real risks, borderline cases and false alarms." src="docs/charts/field-verdicts-light.svg">
</picture>

Every confident false alarm came from MiMo flash, and all eight came from its third run:
that run hit no prompt cache, answered in a quarter of the usual length and cost 5-10
times more, with the same model ID and provider. Re-running the same diffs reproduced none
of them. A [drift check](benchmark/drift.py) now flags such runs in every report. The other
two models found the same real risk, customer emails kept in plain text after account
deletion in a Saleor gift-card PR.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/loop-dark.svg">
  <img alt="Dot chart for 150 held-out Keycloak PRs: v2_2 has no false alarms per run against 1.7 for v2, and catches the real risk in 3 of 3 runs against 2 of 3." src="docs/charts/loop-light.svg">
</picture>

Closing the loop. The Saleor and Fineract false alarms became regression cases (the `field`
split) and six rules in a checklist (`v2_2`): no speculation, tests are not risks,
companies and files are not people, existing data is not new, erasure means personal data,
and no finding that says "no risk". Keycloak (Java identity server) was the held-out check,
never used to write the rules. Recall held: 97% on dev and 100% on test. One cost: on the
`field` cases, `v2_2` found the gift-card email column in 2 of 3 runs, where `v2` found it
in all 3.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/threshold-dark.svg">
  <img alt="Dot chart of the share of real PRs that got a comment, with no confidence cutoff and with a 0.5 cutoff, per model." src="docs/charts/threshold-light.svg">
</picture>

A good reviewer is almost always silent. A 0.5 confidence cutoff halves flash's comments;
the MCP tool uses it by default.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/models-dark.svg">
  <img alt="Small multiples of recall, precision and cost per 1,000 PRs on the dev split for MiMo pro, GPT-6.2 Sol, Claude Sonnet 5.5 and Gemini 4 Carbon." src="docs/charts/models-light.svg">
</picture>

Four vendors' models, same prompt, all score 90-100%: with 10 labelled risks the benchmark
cannot rank them. Cost differs by up to 25 times, so the cheap model stays the default.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/rules-vs-llm-dark.svg">
  <img alt="Dot chart comparing a rules-only baseline with the LLM on recall, precision, clean PRs flagged and real PRs flagged." src="docs/charts/rules-vs-llm-light.svg">
</picture>

A keyword-and-pattern baseline ([reviewer/rules.py](reviewer/rules.py), no model, free)
was tuned on dev. On held-out cases it finds half the risks, and on real code it flags about
one PR in eight. Its real-PR findings are not hand-checked; the chart counts only comments.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/cost-dark.svg">
  <img alt="Dot chart of the cost per 1,000 reviewed PRs on the benchmark and on real PRs, per model." src="docs/charts/cost-light.svg">
</picture>

Real diffs are larger than benchmark cases, so a review costs 3-4 times more than the
benchmark suggested: still a fraction of a cent.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/charts/prompt-changes-dark.svg">
  <img alt="Dot chart of recall and precision on the dev split for prompt versions v1, v2 and v2_1, with the range over three runs." src="docs/charts/prompt-changes-light.svg">
</picture>

"One finding per risk" (v2) helped a little. A LangGraph verify step (v2_1) did not, so the
reviewer stays one model call per PR.

## What it does

When a pull request puts personal data at risk, it comments on that line:

```python
logger.info("New signup: %s", user.email)
```

> **PII_LOGGING** · Art. 5(1)(c) · confidence 0.92
> The signup view writes the user's email address to the application logs.
> **Suggested fix:** log `user.pk` instead of `user.email`.
> <sub>Automated check, not legal advice.</sub>

Otherwise it says nothing. It looks for four risks only:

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
PR opened ─► Action: skip? ─► service: diff OK? ─► one model call ─► valid JSON? ─► filter ─► one review ─► human
```

- **Before the call** (a refused PR costs nothing): the Action skips drafts, forks, files
  listed in `.gdpr-reviewer.yml` and diffs over 200 KB. The service needs a bearer token.
- **The call:** one request through OpenRouter at temperature 0. The prompt holds the
  policy and the diff with line numbers; the answer must validate as a list of `Finding`s
  (file, line, category, article, explanation, fix, confidence), retried at most twice.
- **After the call:** findings under the confidence threshold are dropped, a finding on a
  line outside the diff goes in the review body, and the same risk is never posted twice.
- **The human decides.** The reviewer only comments; it never blocks a merge or edits code.
- **It sees only the diff**, never a database or production data. The model is set in
  `.env`, and every call records model, provider, tokens, cost and latency.

**It is itself a data transfer:** reviewed diffs go to OpenRouter and the model provider.
The [Action](action/README.md) and [MCP](mcp_server/README.md) docs say what is sent and how
to keep files out. This repo's own PRs are reviewed by it, with the benchmark's fake data
left out through [.gdpr-reviewer.yml](.gdpr-reviewer.yml).

## Compared with OpenAI's SchemaFlow

OpenAI's cookbook [SchemaFlow](https://developers.openai.com/cookbook/examples/partners/schemaflow_design_guide/schemaflow_cookbook)
reviews database changes with a chain of agents (parse, impact, plan, SQL) on the OpenAI
Agents SDK. Its nine listed benefits, and what this project does with each:

| SchemaFlow benefit | Here | How, or why not |
|---|---|---|
| Structured interpretation | Yes | Every answer is a list of `Finding`s under a strict JSON schema |
| Separation into agents | Tried, dropped | `v2_1` (find, then verify) scored no better and cost more; one call stays |
| RAG grounding | No | The policy fits in the prompt; a repo data map (v3) is the grounding that would matter |
| Typed stage outputs | Yes | Pydantic models; invalid answers retried twice, then counted as failures |
| Deterministic guardrails | Yes, around one call | Skips and token check before; schema, cutoff, line-in-diff and dedupe after |
| Traceability | Partly | Model, provider, tokens, cost and latency per call; no trace store, since traces would hold diffs |
| Portable artifacts | Yes | One JSON results file per run; README tables and charts are generated from them |
| Eval-ready design | Yes, deeper | Labelled cases scored as hits and false alarms, a held-out split, 3 runs, 300 real PRs |
| No side effects | Yes | Comments only: never blocks a merge or edits code |

The differences: any model through OpenRouter instead of the Agents SDK, so comparing
vendors is a one-line change; every added step had to beat the simpler version in a
measured config, and most did not; and the main metric is silence on clean code, which a
generator like SchemaFlow does not need.

## Benchmark: 40 hand-checked cases

Each case is a small PR diff with a labelled answer: which file, line and category hold a
risk, or none. 30 are easy, 10 hard; clean cases include tricky ones such as encrypted
columns, masked emails and deletion code that was moved but still runs. 24 cases are `dev`,
used while improving prompts; 16 are `test`, held out for final rows only. A finding is a hit
when category, file and side match and the line is within 3 ([ADR 0002](docs/adr/)). Rates
are the mean over runs, with min-max when runs differ; `n` is the denominator.

<!-- results:start (generated by `uv run python -m benchmark.readme`; do not edit) -->
| Split | Config | Model | Runs | Recall | Precision | Clean PRs with a false alarm | Error rate | Cost per PR | Latency p50 |
|---|---|---|---|---|---|---|---|---|---|
| dev | rules_v1 | rules | 3 | 90% (n=10) | 69% (n=13) | 14% (n=14) | 0% (n=24) | $0.00000 | 0.0 s |
| dev | v1 | mimo-v2.6-pro | 3 | 93% (90-100%, n=10) | 94% (82-100%, n=11/10/9) | 0% (n=14) | 0% (n=24) | $0.00033 | 2.9 s |
| dev | v2 | claude-sonnet-5.5 | 3 | 90% (n=10) | 90% (n=10) | 0% (n=14) | 0% (n=24) | $0.00615 | 1.7 s |
| dev | v2 | gemini-4-carbon | 3 | 100% (n=10) | 100% (n=10) | 0% (n=14) | 0% (n=24) | $0.00719 | 10.5 s |
| dev | v2 | gpt-6.2-sol | 3 | 100% (n=10) | 97% (91-100%, n=11/10) | 0% (n=14) | 0% (n=24) | $0.00130 | 1.7 s |
| dev | v2 | mimo-v2.6-flash | 3 | 90% (n=10) | 90% (n=10) | 0% (n=14) | 0% (n=24) | $0.00011 | 3.4 s |
| dev | v2 | mimo-v2.6-pro | 3 | 97% (90-100%, n=10) | 97% (90-100%, n=10) | 0% (n=14) | 0% (n=24) | $0.00029 | 3.7 s |
| dev | v2_1 | mimo-v2.6-pro | 3 | 93% (90-100%, n=10) | 93% (90-100%, n=10) | 0% (n=14) | 0% (n=24) | $0.00040 | 5.6 s |
| dev | v2_2 | mimo-v2.6-flash | 3 | 97% (90-100%, n=10) | 97% (90-100%, n=10) | 0% (n=14) | 0% (n=24) | $0.00011 | 3.3 s |
| test | rules_v1 | rules | 3 | 50% (n=8) | 80% (n=5) | 0% (n=8) | 0% (n=16) | $0.00000 | 0.0 s |
| test | v1 | mimo-v2.6-pro | 3 | 96% (88-100%, n=8) | 79% (78-80%, n=9/10) | 0% (n=8) | 0% (n=16) | $0.00048 | 3.2 s |
| test | v2 | mimo-v2.6-flash | 3 | 96% (88-100%, n=8) | 100% (n=8/7) | 0% (n=8) | 0% (n=16) | $0.00013 | 2.5 s |
| test | v2 | mimo-v2.6-pro | 3 | 100% (n=8) | 89% (n=9) | 0% (n=8) | 0% (n=16) | $0.00047 | 3.8 s |
| test | v2_2 | mimo-v2.6-flash | 3 | 100% (n=8) | 100% (n=8) | 0% (n=8) | 0% (n=16) | $0.00010 | 4.1 s |
| field | v2 | mimo-v2.6-flash | 3 | 50% (n=2) | 100% (n=1) | 0% (n=8) | 0% (n=9) | $0.00044 | 7.4 s |
| field | v2 | mimo-v2.6-pro | 3 | 50% (n=2) | 100% (n=1) | 0% (n=8) | 0% (n=9) | $0.00155 | 5.4 s |
| field | v2_2 | mimo-v2.6-flash | 3 | 33% (0-50%, n=2) | 67% (0-100%, n=1) | 0% (n=8) | 0% (n=9) | $0.00040 | 2.8 s |
<!-- results:end -->

`v1` is the baseline prompt, `v2` adds "one finding per risk", `v2_1` adds a verify step,
`v2_2` adds the false-alarm checklist, `rules_v1` is the no-model baseline. The `field`
split holds 9 cases adapted from the field test (one real risk, eight former false alarms),
scored on its own so the dev and test numbers stay comparable. Every model is pinned to one
provider at temperature 0.

## Field test: 450 real merged PRs

`v2` reviewed 150 recent merged PRs each from [Saleor](https://github.com/saleor/saleor)
(Django e-commerce, BSD) and [Apache Fineract](https://github.com/apache/fineract) (Spring
Boot banking, Apache 2.0). Their false alarms shaped `v2_2`, which was then checked on 150
PRs from [Keycloak](https://github.com/keycloak/keycloak) (Java identity server, Apache
2.0), held out. Bot, docs-only and over-200 KB PRs are skipped. Real PRs have no labels, so
every confident finding was checked by hand. Full report:
[docs/field-test.md](docs/field-test.md).

<!-- fieldtest:start (generated by `uv run python -m benchmark.fieldtest report saleor fineract --publish`; do not edit) -->
| Repo | Config | Model | Runs | PRs | Reviews | PRs with any comment | PRs with a comment at confidence 0.5+ | Confident risks: real / borderline / false alarm | Runs agree | Errors | Cost per review | Latency p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| saleor | rules_v1 | rules | 1 | 150 | 150 | 10.7% | 10.7% | 1 / 0 / 0 / 43 unchecked | n/a | 0 | $0.00000 | n/a s / n/a s |
| saleor | v2 | muse-ember | 3 | 150 | 450 | 0.7% (0.0-1.3) | 0.7% (0.0-1.3) | 2 / 2 / 0 | 99% | 0 | $0.00094 | 1.6 s / 5.1 s |
| saleor | v2 | mimo-v2.6-flash | 3 | 150 | 450 | 3.3% (0.7-8.0) | 1.6% (0.7-3.3) | 2 / 0 / 4 | 92% | 0 | $0.00042 | 1.9 s / 7.5 s |
| saleor | v2 | mimo-v2.6-pro | 1 | 150 | 150 | 0.7% | 0.7% | 1 / 0 / 0 | n/a | 0 | $0.00150 | 4.2 s / 12.9 s |
| fineract | rules_v1 | rules | 1 | 150 | 150 | 14.0% | 14.0% | 0 / 0 / 0 / 91 unchecked | n/a | 0 | $0.00000 | n/a s / n/a s |
| fineract | v2 | muse-ember | 3 | 150 | 450 | 0.0% (0.0-0.0) | 0.0% (0.0-0.0) | 0 / 0 / 0 | 100% | 0 | $0.00124 | 1.8 s / 5.2 s |
| fineract | v2 | mimo-v2.6-flash | 3 | 150 | 450 | 2.7% (1.3-4.7) | 1.3% (0.7-2.7) | 0 / 2 / 4 | 93% | 0 | $0.00065 | 2.0 s / 8.1 s |
| fineract | v2 | mimo-v2.6-pro | 1 | 150 | 150 | 0.7% | 0.7% | 0 / 1 / 0 | n/a | 0 | $0.00165 | 3.9 s / 10.4 s |
| keycloak | v2 | mimo-v2.6-flash | 3 | 150 | 450 | 1.8% (0.7-2.7) | 1.3% (0.7-2.0) | 1 / 0 / 4 | 96% | 0 | $0.00044 | 3.3 s / 11.8 s |
| keycloak | v2 | mimo-v2.6-pro | 1 | 150 | 150 | 0.0% | 0.0% | 0 / 0 / 0 | n/a | 0 | $0.00354 | 3.9 s / 12.3 s |
| keycloak | v2_2 | mimo-v2.6-flash | 3 | 150 | 450 | 0.7% (0.7-0.7) | 0.7% (0.7-0.7) | 1 / 0 / 0 | 100% | 0 | $0.00042 | 2.1 s / 6.6 s |
| **Total** | 3 configs | 4 models | | **450** | **3,450** | | | | | **0** | $2.85 in all | |
<!-- fieldtest:end -->

| PR | What was flagged | Flagged by | Verdict |
|---|---|---|---|
| [saleor#19488](https://github.com/saleor/saleor/pull/19488) Gift card APIs | A new `assigned_to_email` column stores customer emails in plain text, and deleting a user keeps them | flash, pro, Muse Ember | real |
| [saleor#19833](https://github.com/saleor/saleor/pull/19833) Webhooks on account confirmation | The whole user object, with email and name, goes out in webhooks | Muse Ember | borderline: existing webhook system |
| [fineract#6894](https://github.com/apache/fineract/pull/6894) Readable import row errors | A failed Excel cell, possibly a birth date, is written to the error log | flash, pro | borderline |
| [saleor#19949](https://github.com/saleor/saleor/pull/19949), [#19448](https://github.com/saleor/saleor/pull/19448), [#19678](https://github.com/saleor/saleor/pull/19678), [#19537](https://github.com/saleor/saleor/pull/19537) | Tracing setup, a URL in a logged error, image file names, a test file | flash (one drifted run) | false alarms |
| [fineract#6821](https://github.com/apache/fineract/pull/6821), [#7028](https://github.com/apache/fineract/pull/7028), [#7049](https://github.com/apache/fineract/pull/7049), [#7084](https://github.com/apache/fineract/pull/7084) | An office name in a log, moved code, a read query, loan payment logic | flash (one drifted run) | false alarms |
| [keycloak#1265](https://github.com/keycloak/keycloak/pull/1265) Stateless token username fallback | A new warning log writes the user's username | flash v2 (2 of 3 runs), v2_2 (3 of 3) | real |
| [keycloak#55189](https://github.com/keycloak/keycloak/pull/55189), [#54853](https://github.com/keycloak/keycloak/pull/54853), [#51235](https://github.com/keycloak/keycloak/pull/51235) | A CI runner's own IP, a locale setting, a client-metadata parse error | flash v2 only | false alarms |

"Confident" means confidence 0.5 or more; one risk flagged at two lines counts twice. "Runs
agree" is the share of PRs where every run made the same call at temperature 0. A flagged
change may be a deliberate design choice: these are automated checks, not statements about
the projects.

## Development

```
uv sync
uv run pytest
uv run ruff check .
uv run python -m benchmark.readme   # the results table, from benchmark/results/
uv run python -m benchmark.charts   # the charts in docs/charts/, from the same files
```

Charts and tables are generated from the committed results files and checked by tests.
Benchmark rules, decisions and terms: [CLAUDE.md](CLAUDE.md), [docs/adr/](docs/adr/),
[GLOSSARY.md](GLOSSARY.md).
