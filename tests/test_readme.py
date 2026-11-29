from datetime import UTC, datetime

import pytest

from benchmark.readme import END, START, main, publishable, replace_section
from benchmark.results import ResultsFile


def results(split: str, config: str, *, hour: int, case_set: str = "cur", dirty: bool = False):
    when = datetime(2026, 11, 26, hour, tzinfo=UTC)
    return ResultsFile(
        config=config,
        model="xiaomi/mimo-v2.6-pro",
        provider="xiaomi",
        split=split,
        git_commit="abc",
        case_set=case_set,
        dirty=dirty,
        started_at=when,
        finished_at=when,
        runs=(),
    )


def test_publishes_the_newest_clean_file_on_the_current_cases_only() -> None:
    old = results("dev", "v2", hour=1)
    new = results("dev", "v2", hour=2)
    files = [
        old,
        new,
        results("dev", "v1", hour=3, dirty=True),
        results("dev", "v2_1", hour=3, case_set="stale"),
        results("test", "v2", hour=1, case_set="cur-test"),
    ]

    picked = publishable(files, {"dev": "cur", "test": "cur-test"})

    assert [(r.split, r.config, r.started_at.hour) for r in picked] == [
        ("dev", "v2", 2),
        ("test", "v2", 1),
    ]


def test_replace_section_keeps_the_text_around_the_markers() -> None:
    text = f"intro\n{START}\nold table\n{END}\nafter\n"

    assert replace_section(text, "new") == f"intro\n{START}\nnew\n{END}\nafter\n"
    with pytest.raises(ValueError):
        replace_section("no markers", "new")


def test_readme_table_matches_the_results_files() -> None:
    assert main(["--check"]) == 0, "run: uv run python -m benchmark.readme"
