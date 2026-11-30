"""Serving drift: a run whose answers look unlike the other runs of the same results file."""

from datetime import UTC, datetime

from benchmark.drift import drift_lines, drifted_runs, fingerprints
from benchmark.results import CaseResult, ResultsFile, Run
from reviewer.schemas import CallRecord


def _run(output_tokens: int, cached: int, n: int = 6, cost: float = 0.001) -> Run:
    results = tuple(
        CaseResult(
            case_id=f"c{i}",
            findings=(),
            calls=(
                CallRecord(
                    model="m/x",
                    provider="p",
                    input_tokens=5000,
                    output_tokens=output_tokens,
                    cached_tokens=cached,
                    cost_usd=cost,
                    cost_method="reported",
                ),
            ),
        )
        for i in range(n)
    )
    return Run(results=results)


def _file(*runs: Run) -> ResultsFile:
    now = datetime.now(UTC)
    return ResultsFile(
        config="v2",
        model="m/x",
        provider="p",
        split="dev",
        git_commit="abc",
        case_set="h",
        dirty=False,
        started_at=now,
        finished_at=now,
        runs=runs,
    )


def test_a_run_with_much_shorter_answers_is_flagged() -> None:
    results = _file(_run(31, 5000), _run(28, 4000), _run(7, 0, cost=0.01))
    assert drifted_runs(fingerprints(results)) == [2]


def test_one_drifted_run_does_not_get_a_normal_run_flagged() -> None:
    # The Fineract field run: 47, 34 and 7 median output tokens. Only run 3 drifted.
    results = _file(_run(47, 7680), _run(34, 5568), _run(7, 0, cost=0.01))
    assert drifted_runs(fingerprints(results)) == [2]


def test_a_cold_cache_alone_is_not_drift() -> None:
    results = _file(_run(77, 900, cost=0.01), _run(106, 5700), _run(66, 5700))
    assert drifted_runs(fingerprints(results)) == []


def test_fewer_than_three_runs_give_no_verdict() -> None:
    assert drifted_runs(fingerprints(_file(_run(30, 5000), _run(7, 0)))) == []


def test_fingerprint_measures_cache_rate_and_cost() -> None:
    fp = fingerprints(_file(_run(30, 2500, n=4, cost=0.002)))[0]
    assert fp.output_tokens_median == 30
    assert fp.cache_rate == 0.5
    assert round(fp.cost, 6) == 0.008


def test_drift_lines_name_the_run_and_why() -> None:
    results = _file(_run(31, 5000), _run(28, 4000), _run(7, 0, cost=0.01))
    text = "\n".join(drift_lines(results))
    assert "run 3" in text
    assert "output" in text
