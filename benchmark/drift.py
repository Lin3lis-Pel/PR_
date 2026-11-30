"""Serving drift: a run whose answers look unlike the other runs of the same results file.

The same model ID and pinned provider can still be served differently from one hour to the
next. In the field test, run 3 of MiMo flash answered with a median of 7 output tokens
instead of about 30, hit no prompt cache and cost 5-10x more, and it raised every confident
false alarm flash raised. Runs 1 and 2, and later runs, raised none of them.

So each run gets a fingerprint, and a run whose median answer length is DRIFT_FACTOR times
shorter or longer than the typical run's (the median over all runs) is flagged. The cache
rate and cost are shown as context only: the first run of a batch starts with a cold cache,
which is normal.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from benchmark.results import ResultsFile

DRIFT_FACTOR = 2.0
MIN_RUNS = 3  # with two runs there is no telling which one is the odd one


@dataclass(frozen=True)
class Fingerprint:
    run: int  # 0-based
    calls: int
    output_tokens_median: float
    cache_rate: float  # cached prompt tokens / prompt tokens
    cost: float


def fingerprints(results: ResultsFile) -> list[Fingerprint]:
    out = []
    for index, run in enumerate(results.runs):
        calls = [call for result in run.results for call in result.calls if not call.error]
        prompt = sum(call.input_tokens for call in calls)
        out.append(
            Fingerprint(
                run=index,
                calls=len(calls),
                output_tokens_median=median(c.output_tokens for c in calls) if calls else 0.0,
                cache_rate=sum(c.cached_tokens for c in calls) / prompt if prompt else 0.0,
                cost=sum(c.cost_usd or 0.0 for c in calls),
            )
        )
    return out


def drifted_runs(prints: Sequence[Fingerprint]) -> list[int]:
    """0-based indexes of runs whose median answer length is far from the typical run's.

    The typical run is the median over all runs, so one drifted run cannot drag the
    reference and get a normal run flagged."""
    if len(prints) < MIN_RUNS:
        return []
    typical = median(fp.output_tokens_median for fp in prints)
    if typical <= 0:
        return []
    flagged = []
    for fp in prints:
        mine = fp.output_tokens_median
        if mine <= 0 or max(mine / typical, typical / mine) >= DRIFT_FACTOR:
            flagged.append(fp.run)
    return flagged


def drift_lines(results: ResultsFile) -> list[str]:
    """Report lines: one fingerprint per run, and a warning for each drifted run."""
    prints = fingerprints(results)
    lines = [
        f"- run {fp.run + 1}: {fp.calls} calls, median {fp.output_tokens_median:.0f} output "
        f"tokens, {fp.cache_rate:.0%} of prompt tokens cached, ${fp.cost:.4f}"
        for fp in prints
    ]
    for index in drifted_runs(prints):
        lines.append(
            f"- **Serving drift in run {index + 1}:** its median answer length is at least "
            f"{DRIFT_FACTOR:.0f}x off the other runs'. Treat its findings with care, and "
            "re-run before drawing conclusions from it."
        )
    if len(prints) < MIN_RUNS:
        lines.append(f"- Drift check needs {MIN_RUNS} runs; this file has {len(prints)}.")
    return lines
