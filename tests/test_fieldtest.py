from collections import Counter

from benchmark.fieldtest import (
    Commit,
    cluster,
    is_docs_only,
    percentile,
    pr_number,
    pr_title,
    skip_reason,
)
from reviewer.schemas import Category, Finding

DIFF = """diff --git a/app/views.py b/app/views.py
--- a/app/views.py
+++ b/app/views.py
@@ -1,2 +1,3 @@
 import logging
+logger = logging.getLogger(__name__)
 x = 1
"""


def commit(subject: str, body: str = "", author: str = "A Developer") -> Commit:
    return Commit("abc", ("p1",), author, subject, body)


def finding(line: int, category: Category = Category.PII_LOGGING, conf: float = 0.9) -> Finding:
    return Finding(file="app/views.py", line=line, category=category, confidence=conf)


def test_pr_number_from_squash_and_merge_commits() -> None:
    assert pr_number(commit("Fix password reset links (#20018)")) == 20018
    assert pr_number(commit("Backport fix (#20017) (#20030)")) == 20030
    assert pr_number(commit("Merge pull request #6912 from someone/branch")) == 6912
    assert pr_number(commit("Direct commit to develop")) is None


def test_pr_title_drops_the_number_or_reads_the_merge_body() -> None:
    assert pr_title(commit("Fix deadlock (#20017) (#20030)")) == "Fix deadlock"
    assert pr_title(commit("Merge pull request #1 from a/b", "\nFINERACT-1: Add field\n")) == (
        "FINERACT-1: Add field"
    )


def test_docs_only_needs_every_file_to_be_docs() -> None:
    assert is_docs_only(["README.md", "docs/setup.rst", "locale/de/LC_MESSAGES/django.po"])
    assert is_docs_only(["uv.lock"])
    assert not is_docs_only(["README.md", "app/views.py"])
    assert not is_docs_only([])


def test_skip_reasons_in_order() -> None:
    files = ["app/views.py"]
    assert skip_reason(commit("No PR here"), files, DIFF) == "not a PR merge"
    assert skip_reason(commit("Bump x (#1)", author="dependabot[bot]"), files, DIFF) == "bot PR"
    assert skip_reason(commit("Change (#1)"), files, None) == "parent not in the clone"
    assert skip_reason(commit("Change (#1)"), [], "") == "empty diff"
    assert skip_reason(commit("Docs (#1)"), ["README.md"], DIFF) == (
        "docs, translations or lockfiles only"
    )
    assert skip_reason(commit("Huge (#1)"), files, DIFF + "+x\n" * 100_000).startswith("over")
    assert skip_reason(commit("Change (#1)"), files, DIFF) is None


def test_percentile_nearest_rank_and_empty() -> None:
    assert percentile([], 50) is None
    assert percentile([3.0, 1.0, 2.0], 50) == 2.0
    assert percentile([float(i) for i in range(1, 101)], 95) == 95.0


def test_cluster_merges_nearby_same_category_findings_only() -> None:
    reports = [
        ("flash", finding(10, conf=0.7)),
        ("pro", finding(12, conf=0.95)),  # within 3 lines: same risk
        ("flash", finding(30)),  # far away: a second risk
        ("pro", finding(10, Category.THIRD_PARTY_TRANSFER)),  # other category
    ]

    clusters = cluster("saleor#1", reports)

    assert len(clusters) == 3
    first = next(c for c in clusters if c.finding.line == 12)
    assert first.finding.confidence == 0.95  # highest confidence leads
    assert first.seen_by == Counter({"pro": 1, "flash": 1})


def test_rewriting_check_csv_keeps_the_hand_check_marks(tmp_path) -> None:
    from datetime import UTC, datetime

    from benchmark.fieldtest import Collection, FieldPR, read_marks, write_check_csv

    collection = Collection(
        name="saleor",
        url="https://github.com/saleor/saleor",
        collected_at=datetime(2026, 11, 29, tzinfo=UTC),
        scanned=1,
        prs=(FieldPR(number=1, title="Add email", url="https://x/pull/1", sha="abc"),),
    )
    clusters = cluster("saleor#1", [("v2 x flash", finding(10))])
    sheet = tmp_path / "check.csv"
    write_check_csv(sheet, collection, clusters, [], {})
    import csv

    with sheet.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    rows[0].update(verdict="correct", note="real risk")  # the hand check
    with sheet.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    write_check_csv(sheet, collection, clusters, [], read_marks(sheet))

    assert list(read_marks(sheet).values()) == [("correct", "real risk")]


def test_verdict_text_prefers_the_hand_check_over_a_draft() -> None:
    from benchmark.fieldtest import verdict_text

    assert verdict_text(("correct", "gift card emails")) == "**correct**: gift card emails"
    assert verdict_text(("", "likely false alarm")) == "draft: likely false alarm"
    assert verdict_text(("", "")) == "not checked"


def test_verdict_class_reads_the_hand_check_first_then_the_draft() -> None:
    from benchmark.fieldtest import verdict_class

    assert verdict_class(("false alarm", "likely real: draft said so")) == "false alarm"
    assert verdict_class(("", "likely real: plain-text email column")) == "real"
    assert verdict_class(("", "borderline: existing webhook system")) == "borderline"
    assert verdict_class(("", "likely false alarm: moved code")) == "false alarm"
    assert verdict_class(("", "")) == "unchecked"
