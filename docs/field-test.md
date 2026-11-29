# Field test: v2 on real merged PRs

Generated on 2026-11-29 by `uv run python -m benchmark.fieldtest report saleor fineract`, from
runs at commit `7b8d96f`. The raw diffs, findings and logs stay in the gitignored
`.fieldtest/` folder, because real diffs can carry real people's names. This file holds
counts only. To repeat the test, see the `benchmark.fieldtest` commands in
[CLAUDE.md](../CLAUDE.md).

Real PRs have no labels, so these numbers measure noise, cost, speed and stability, not
accuracy. Accuracy comes from a hand check of every finding, which is still in progress.
"Prompt tokens served from cache" is inflated for the Xiaomi rows: the same diffs were sent
several times within minutes (3 runs, and an earlier attempt that ran out of credit).


## saleor (https://github.com/saleor/saleor)

Scanned 202 first-parent commits; reviewed 150 PRs. Skipped: bot PR 39, docs, translations or lockfiles only 9, over the 200,000-byte limit 2, not a PR merge 2.
Reviewed diff size p50 / p95: 9,438 / 81,096 bytes.

### v2 x muse-ember (3 runs, n=150 PRs)

| Measure | Value |
|---|---|
| PRs with at least one finding | 0.7% (0.0-1.3) |
| Findings per PR | 0.01 (0.00-0.02) |
| Error rate (no valid answer) | 0.0% (0.0-0.0) |
| Findings by category (all runs) | THIRD_PARTY_TRANSFER 2, ERASURE_REGRESSION 2, PII_STORAGE 1 |
| Cost, total | $0.4218 (reported 450) |
| Cost per PR review | 0.00094 |
| Latency per review, p50 / p95 (s) | 1.6 / 5.1 |
| Input tokens per call, p50 / p95 / max | 4764 / 29073 / 52407 |
| Prompt tokens served from cache | 29.4% |
| Calls (incl. retries) per review | 1.00 |
| Serving providers | Meta 450 |
| PRs where every run agrees (comment or silence) | 98.7% (n=150) |
| Distinct findings seen in every run | 0.0% (n=4) |
| Latency by diff size | < 5k tokens: p50 1.4 s (n=228), 5k-20k tokens: p50 1.9 s (n=177), > 20k tokens: p50 2.5 s (n=45) |

### v2 x mimo-v2.6-flash (3 runs, n=150 PRs)

| Measure | Value |
|---|---|
| PRs with at least one finding | 3.3% (0.7-8.0) |
| Findings per PR | 0.04 (0.01-0.10) |
| Error rate (no valid answer) | 0.0% (0.0-0.0) |
| Findings by category (all runs) | PII_STORAGE 13, PII_LOGGING 4, THIRD_PARTY_TRANSFER 1 |
| Cost, total | $0.1908 (reported 450) |
| Cost per PR review | 0.00042 |
| Latency per review, p50 / p95 (s) | 1.9 / 7.5 |
| Input tokens per call, p50 / p95 / max | 5049 / 33570 / 64593 |
| Prompt tokens served from cache | 72.0% |
| Calls (incl. retries) per review | 1.00 |
| Serving providers | Xiaomi 450 |
| PRs where every run agrees (comment or silence) | 92.0% (n=150) |
| Distinct findings seen in every run | 0.0% (n=17) |
| Latency by diff size | < 5k tokens: p50 1.5 s (n=222), 5k-20k tokens: p50 2.2 s (n=168), > 20k tokens: p50 3.3 s (n=60) |

### v2 x mimo-v2.6-pro (1 run, n=150 PRs)

| Measure | Value |
|---|---|
| PRs with at least one finding | 0.7% |
| Findings per PR | 0.01 |
| Error rate (no valid answer) | 0.0% |
| Findings by category (all runs) | PII_STORAGE 1 |
| Cost, total | $0.2249 (reported 150) |
| Cost per PR review | 0.00150 |
| Latency per review, p50 / p95 (s) | 4.2 / 12.9 |
| Input tokens per call, p50 / p95 / max | 5049 / 33570 / 64593 |
| Prompt tokens served from cache | 68.3% |
| Calls (incl. retries) per review | 1.00 |
| Serving providers | Xiaomi 150 |
| Latency by diff size | < 5k tokens: p50 4.2 s (n=74), 5k-20k tokens: p50 4.0 s (n=56), > 20k tokens: p50 5.1 s (n=20) |

**Agreement between rows**

- v2 x muse-ember vs v2 x mimo-v2.6-flash (first run, n=150 PRs): both comment on 1, only muse-ember on 1, only mimo-v2.6-flash on 1, both silent on 147.
- v2 x muse-ember vs v2 x mimo-v2.6-pro (first run, n=150 PRs): both comment on 1, only muse-ember on 1, only mimo-v2.6-pro on 0, both silent on 148.
- v2 x mimo-v2.6-flash vs v2 x mimo-v2.6-pro (first run, n=150 PRs): both comment on 1, only mimo-v2.6-flash on 1, only mimo-v2.6-pro on 0, both silent on 148.

Distinct findings to check by hand: 20 (`.fieldtest/saleor/check.csv`).

## fineract (https://github.com/apache/fineract)

Scanned 158 first-parent commits; reviewed 150 PRs. Skipped: over the 200,000-byte limit 6, docs, translations or lockfiles only 2.
Reviewed diff size p50 / p95: 21,589 / 158,434 bytes.

### v2 x muse-ember (3 runs, n=150 PRs)

| Measure | Value |
|---|---|
| PRs with at least one finding | 0.0% (0.0-0.0) |
| Findings per PR | 0.00 (0.00-0.00) |
| Error rate (no valid answer) | 0.0% (0.0-0.0) |
| Findings by category (all runs) | none |
| Cost, total | $0.5563 (reported 450) |
| Cost per PR review | 0.00124 |
| Latency per review, p50 / p95 (s) | 1.8 / 5.2 |
| Input tokens per call, p50 / p95 / max | 7190 / 44404 / 69167 |
| Prompt tokens served from cache | 30.0% |
| Calls (incl. retries) per review | 1.00 |
| Serving providers | Meta 450 |
| PRs where every run agrees (comment or silence) | 100.0% (n=150) |
| Distinct findings seen in every run | n/a (n=0) |
| Latency by diff size | < 5k tokens: p50 1.4 s (n=159), 5k-20k tokens: p50 1.9 s (n=207), > 20k tokens: p50 3.3 s (n=84) |

### v2 x mimo-v2.6-flash (3 runs, n=150 PRs)

| Measure | Value |
|---|---|
| PRs with at least one finding | 2.7% (1.3-4.7) |
| Findings per PR | 0.03 (0.01-0.05) |
| Error rate (no valid answer) | 0.0% (0.0-0.0) |
| Findings by category (all runs) | PII_STORAGE 7, PII_LOGGING 5, ERASURE_REGRESSION 1 |
| Cost, total | $0.2928 (reported 453) |
| Cost per PR review | 0.00065 |
| Latency per review, p50 / p95 (s) | 2.0 / 8.1 |
| Input tokens per call, p50 / p95 / max | 7599 / 48004 / 79786 |
| Prompt tokens served from cache | 68.8% |
| Calls (incl. retries) per review | 1.01 |
| Serving providers | Xiaomi 453 |
| PRs where every run agrees (comment or silence) | 92.7% (n=150) |
| Distinct findings seen in every run | 0.0% (n=13) |
| Latency by diff size | < 5k tokens: p50 1.4 s (n=153), 5k-20k tokens: p50 2.1 s (n=207), > 20k tokens: p50 4.1 s (n=90) |

### v2 x mimo-v2.6-pro (1 run, n=150 PRs)

| Measure | Value |
|---|---|
| PRs with at least one finding | 0.7% |
| Findings per PR | 0.01 |
| Error rate (no valid answer) | 0.0% |
| Findings by category (all runs) | PII_LOGGING 1 |
| Cost, total | $0.2472 (reported 150) |
| Cost per PR review | 0.00165 |
| Latency per review, p50 / p95 (s) | 3.9 / 10.4 |
| Input tokens per call, p50 / p95 / max | 7401 / 48004 / 79786 |
| Prompt tokens served from cache | 75.3% |
| Calls (incl. retries) per review | 1.00 |
| Serving providers | Xiaomi 150 |
| Latency by diff size | < 5k tokens: p50 4.5 s (n=51), 5k-20k tokens: p50 2.9 s (n=69), > 20k tokens: p50 6.5 s (n=30) |

**Agreement between rows**

- v2 x muse-ember vs v2 x mimo-v2.6-flash (first run, n=150 PRs): both comment on 0, only muse-ember on 0, only mimo-v2.6-flash on 2, both silent on 148.
- v2 x muse-ember vs v2 x mimo-v2.6-pro (first run, n=150 PRs): both comment on 0, only muse-ember on 0, only mimo-v2.6-pro on 1, both silent on 149.
- v2 x mimo-v2.6-flash vs v2 x mimo-v2.6-pro (first run, n=150 PRs): both comment on 1, only mimo-v2.6-flash on 1, only mimo-v2.6-pro on 0, both silent on 148.

Distinct findings to check by hand: 13 (`.fieldtest/fineract/check.csv`).

