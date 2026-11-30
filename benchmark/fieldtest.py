"""Field test: run a reviewer config over real merged PRs of a public repo.

    uv run python -m benchmark.fieldtest collect --name saleor --repo .fieldtest/repos/saleor \
        --url https://github.com/saleor/saleor --limit 150
    uv run python -m benchmark.fieldtest run --name saleor --config v2 --runs 3 --max-cost 3
    uv run python -m benchmark.fieldtest report saleor fineract

This is not a benchmark split. Real PRs have no labels, so a run measures noise (how many PRs
get a comment), cost, speed and stability; accuracy comes from a hand check of check.csv.

Everything is written under .fieldtest/, which is gitignored: real diffs can carry real
people's names and emails, and none of that may be committed (CLAUDE.md). The PR author is
read only to skip bots and is never stored.
"""

import argparse
import csv
import hashlib
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from benchmark.drift import drift_lines
from benchmark.results import CaseResult, ResultsFile, load_results, save_results
from benchmark.runner import RunnerError, git_state, make_llm, run_benchmark
from reviewer.config import SettingsError
from reviewer.configs import load_config
from reviewer.diff import DiffError, parse_diff
from reviewer.llm import LLMError
from reviewer.schemas import Finding

REPO_ROOT = Path(__file__).parent.parent
FIELD_DIR = REPO_ROOT / ".fieldtest"
MAX_DIFF_BYTES = 200_000  # the Action's limit: a bigger diff is never sent
LINE_TOLERANCE = 3  # the benchmark's default: two findings this close are the same risk

_DOC_SUFFIXES = (".md", ".rst", ".txt", ".po", ".pot", ".png", ".jpg", ".svg", ".gif")
_DOC_PARTS = ("docs/", "/locale/", "locale/", "/translations/", "changelog")
_LOCKFILES = {
    "poetry.lock",
    "uv.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "gradle.lockfile",
}


# --- collect: merged PRs from git history ------------------------------------------------


@dataclass(frozen=True)
class Commit:
    sha: str
    parents: tuple[str, ...]
    author: str
    subject: str
    body: str


class FieldPR(BaseModel):
    """One merged PR as collected. `skipped` says why it is not reviewed (None = reviewed)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int | None
    title: str
    url: str | None
    sha: str
    files_changed: int = 0
    diff_bytes: int = 0
    skipped: str | None = None


class Collection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    url: str
    collected_at: datetime
    scanned: int
    prs: tuple[FieldPR, ...]

    def kept(self) -> list[FieldPR]:
        return [pr for pr in self.prs if pr.skipped is None]


def pr_number(commit: Commit) -> int | None:
    """The PR a first-parent commit merged: a merge commit or a squash with "(#123)"."""
    merge = re.match(r"Merge pull request #(\d+)", commit.subject)
    if merge:
        return int(merge.group(1))
    squash = re.findall(r"\(#(\d+)\)", commit.subject)
    return int(squash[-1]) if squash else None


def pr_title(commit: Commit) -> str:
    if commit.subject.startswith("Merge pull request #"):
        for line in commit.body.splitlines():
            if line.strip():
                return line.strip()
        return ""
    return re.sub(r"(\s*\(#\d+\))+\s*$", "", commit.subject).strip()


def is_bot(author: str) -> bool:
    lowered = author.lower()
    return lowered.endswith("[bot]") or lowered in {"dependabot", "renovate", "github-actions"}


def is_docs_only(files: Sequence[str]) -> bool:
    """Docs, translations, images and lockfiles only: nothing the reviewer could flag."""

    def docs(path: str) -> bool:
        lowered = path.lower()
        name = lowered.rsplit("/", 1)[-1]
        return (
            lowered.endswith(_DOC_SUFFIXES)
            or name in _LOCKFILES
            or any(part in lowered for part in _DOC_PARTS)
        )

    return bool(files) and all(docs(path) for path in files)


def skip_reason(commit: Commit, files: Sequence[str], diff_text: str | None) -> str | None:
    if pr_number(commit) is None:
        return "not a PR merge"
    if is_bot(commit.author):
        return "bot PR"
    if diff_text is None:
        return "parent not in the clone"
    if not files or not diff_text.strip():
        return "empty diff"
    if is_docs_only(files):
        return "docs, translations or lockfiles only"
    if len(diff_text.encode("utf-8")) > MAX_DIFF_BYTES:
        return f"over the {MAX_DIFF_BYTES:,}-byte limit"
    try:
        parse_diff(diff_text)
    except DiffError:
        return "unparseable diff"
    return None


def _git(repo: Path, *args: str) -> str | None:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if done.returncode != 0:
        return None
    return done.stdout.decode("utf-8", errors="replace")


def first_parent_commits(repo: Path, scan: int) -> list[Commit]:
    out = _git(
        repo,
        "log",
        "--first-parent",
        f"--max-count={scan}",
        "--format=%H%x1f%P%x1f%an%x1f%s%x1f%b%x1e",
    )
    commits = []
    for record in (out or "").split("\x1e"):
        fields = record.strip("\n").split("\x1f")
        if len(fields) != 5:
            continue
        sha, parents, author, subject, body = fields
        commits.append(Commit(sha, tuple(parents.split()), author, subject, body))
    return commits


def collect(name: str, repo: Path, url: str, limit: int, scan: int) -> Collection:
    """Walk the first-parent history newest first until `limit` PRs are kept."""
    out_dir = FIELD_DIR / name
    diffs_dir = out_dir / "diffs"
    diffs_dir.mkdir(parents=True, exist_ok=True)
    prs: list[FieldPR] = []
    commits = first_parent_commits(repo, scan)
    scanned = 0
    for commit in commits:
        if sum(pr.skipped is None for pr in prs) >= limit:
            break
        scanned += 1
        diff_text = files_text = None
        if commit.parents:
            base = commit.parents[0]
            diff_text = _git(repo, "diff", "--no-color", "--no-ext-diff", "-M", base, commit.sha)
            files_text = _git(repo, "diff", "--name-only", "-M", base, commit.sha)
        files = (files_text or "").split()
        reason = skip_reason(commit, files, diff_text)
        number = pr_number(commit)
        prs.append(
            FieldPR(
                number=number,
                title=pr_title(commit),
                url=f"{url}/pull/{number}" if number else None,
                sha=commit.sha,
                files_changed=len(files),
                diff_bytes=len((diff_text or "").encode("utf-8")),
                skipped=reason,
            )
        )
        if reason is None and diff_text is not None:
            (diffs_dir / f"{number}.diff").write_text(diff_text, encoding="utf-8", newline="\n")
    collection = Collection(
        name=name, url=url, collected_at=datetime.now(UTC), scanned=scanned, prs=tuple(prs)
    )
    (out_dir / "prs.json").write_text(collection.model_dump_json(indent=2), encoding="utf-8")
    return collection


def load_collection(name: str) -> Collection:
    path = FIELD_DIR / name / "prs.json"
    return Collection.model_validate_json(path.read_text(encoding="utf-8"))


# --- run: the benchmark's run loop over the collected PRs --------------------------------


@dataclass(frozen=True)
class FieldCase:
    id: str
    diff_text: str
    context_dir: Path | None = None


def field_cases(name: str) -> list[FieldCase]:
    collection = load_collection(name)
    diffs_dir = FIELD_DIR / name / "diffs"
    return [
        FieldCase(
            id=f"{name}#{pr.number}",
            diff_text=(diffs_dir / f"{pr.number}.diff").read_text(encoding="utf-8"),
        )
        for pr in collection.kept()
    ]


def id_set_hash(ids: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:16]


# --- report: what can be measured without labels -----------------------------------------


def percentile(values: Sequence[float], pct: float) -> float | None:
    """Nearest-rank percentile; None when there is nothing to measure."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, round(pct / 100 * len(ordered) + 0.5 - 1e-9))
    return ordered[min(rank, len(ordered)) - 1]


def same_risk(a: Finding, b: Finding) -> bool:
    return (
        a.file == b.file
        and a.category == b.category
        and a.side == b.side
        and abs(a.line - b.line) <= LINE_TOLERANCE
    )


@dataclass
class Cluster:
    """One distinct risk on one PR, with every run (by any model) that reported it."""

    case_id: str
    finding: Finding  # the highest-confidence report
    seen_by: Counter[str]


def cluster(case_id: str, reports: Iterable[tuple[str, Finding]]) -> list[Cluster]:
    """Group (source, finding) pairs on one PR into distinct risks, greedily."""
    clusters: list[Cluster] = []
    for source, finding in sorted(reports, key=lambda r: -r[1].confidence):
        for existing in clusters:
            if same_risk(existing.finding, finding):
                existing.seen_by[source] += 1
                break
        else:
            clusters.append(Cluster(case_id, finding, Counter({source: 1})))
    return clusters


def _fmt(value: float | None, spec: str = ".1f", suffix: str = "") -> str:
    return "n/a" if value is None else f"{value:{spec}}{suffix}"


def _span(values: Sequence[float], spec: str = ".1f", suffix: str = "") -> str:
    """Mean with min-max across runs, as the benchmark reports rates."""
    if not values:
        return "n/a"
    mean = sum(values) / len(values)
    if len(values) == 1:
        return f"{mean:{spec}}{suffix}"
    return f"{mean:{spec}}{suffix} ({min(values):{spec}}-{max(values):{spec}})"


def _counts(counts: dict[str, int] | Counter[str]) -> str:
    return ", ".join(f"{k} {v}" for k, v in Counter(counts).most_common())


def short_model(model: str) -> str:
    return model.rsplit("/", 1)[-1]


def describe_results(results: ResultsFile) -> list[str]:
    """One results file: noise, categories, errors, cost, speed, tokens, stability."""
    n = len(results.runs[0].results) if results.runs else 0
    flagged, per_pr, errors = [], [], []
    categories: Counter[str] = Counter()
    for run in results.runs:
        flagged.append(100 * sum(bool(r.findings) for r in run.results) / n if n else 0)
        per_pr.append(sum(len(r.findings) for r in run.results) / n if n else 0)
        errors.append(100 * sum(r.error is not None for r in run.results) / n if n else 0)
        for result in run.results:
            categories.update(f.category.value for f in result.findings)
    calls = results.calls()
    case_latency = [r.latency_s for run in results.runs for r in run.results if r.latency_s]
    inputs = [c.input_tokens for c in calls]
    cached = sum(c.cached_tokens for c in calls)
    reviews = n * len(results.runs)
    total_inputs = sum(inputs)
    title = f"### {results.config} x {short_model(results.model)}"
    plural = "s" if len(results.runs) != 1 else ""
    rows = [
        ("PRs with at least one finding", _span(flagged, ".1f", "%")),
        ("Findings per PR", _span(per_pr, ".2f")),
        ("Error rate (no valid answer)", _span(errors, ".1f", "%")),
        ("Findings by category (all runs)", _counts(categories) or "none"),
        ("Cost, total", f"${results.total_cost():.4f} ({_counts(results.cost_methods())})"),
        ("Cost per PR review", _fmt(results.total_cost() / reviews if reviews else None, ".5f")),
        (
            "Latency per review, p50 / p95 (s)",
            f"{_fmt(percentile(case_latency, 50))} / {_fmt(percentile(case_latency, 95))}",
        ),
        (
            "Input tokens per call, p50 / p95 / max",
            f"{_fmt(percentile(inputs, 50), '.0f')} / {_fmt(percentile(inputs, 95), '.0f')}"
            f" / {max(inputs) if inputs else 'n/a'}",
        ),
        (
            "Prompt tokens served from cache",
            _fmt(100 * cached / total_inputs if total_inputs else None, ".1f", "%"),
        ),
        (
            "Calls (incl. retries) per review",
            _fmt(len(calls) / reviews if reviews else None, ".2f"),
        ),
        ("Serving providers", _counts(results.providers())),
    ]
    lines = [
        f"{title} ({len(results.runs)} run{plural}, n={n} PRs)",
        "",
        "| Measure | Value |",
        "|---|---|",
        *(f"| {label} | {value} |" for label, value in rows),
    ]
    if results.stopped_early:
        lines.append(f"| STOPPED EARLY | {results.stopped_early} |")
    if len(results.runs) > 1:
        lines += _stability(results)
    lines += ["", "Serving, per run (drift check):", "", *drift_lines(results)]
    lines += _latency_by_size(results)
    return lines


def _stability(results: ResultsFile) -> list[str]:
    """Do repeated runs at temperature 0 agree? PR level and finding level."""
    ids = [r.case_id for r in results.runs[0].results]
    by_case = {
        case_id: [next(r for r in run.results if r.case_id == case_id) for run in results.runs]
        for case_id in ids
    }
    runs = len(results.runs)
    agree = sum(len({bool(r.findings) for r in rs}) == 1 for rs in by_case.values())
    all_runs = any_run = 0
    for case_id, rs in by_case.items():
        reports = [(f"run{i}", f) for i, r in enumerate(rs) for f in r.findings]
        for c in cluster(case_id, reports):
            any_run += 1
            all_runs += len(c.seen_by) == runs
    steady = _fmt(100 * all_runs / any_run if any_run else None, ".1f", "%")
    return [
        f"| PRs where every run agrees (comment or silence) | "
        f"{100 * agree / len(ids):.1f}% (n={len(ids)}) |",
        f"| Distinct findings seen in every run | {steady} (n={any_run}) |",
    ]


def _latency_by_size(results: ResultsFile) -> list[str]:
    buckets: dict[str, list[float]] = {"< 5k": [], "5k-20k": [], "> 20k": []}
    for run in results.runs:
        for r in run.results:
            if not r.calls or not r.latency_s:
                continue
            tokens = r.calls[0].input_tokens
            key = "< 5k" if tokens < 5_000 else "5k-20k" if tokens <= 20_000 else "> 20k"
            buckets[key].append(r.latency_s)
    cells = ", ".join(
        f"{k} tokens: p50 {_fmt(percentile(v, 50))} s (n={len(v)})" for k, v in buckets.items()
    )
    return [f"| Latency by diff size | {cells} |"]


def compare(a: ResultsFile, b: ResultsFile) -> list[str]:
    """PR-level agreement between two configs or models, on the first run of each."""
    flags_a = {r.case_id: bool(r.findings) for r in a.runs[0].results}
    flags_b = {r.case_id: bool(r.findings) for r in b.runs[0].results}
    common = flags_a.keys() & flags_b.keys()
    both = sum(flags_a[c] and flags_b[c] for c in common)
    only_a = sum(flags_a[c] and not flags_b[c] for c in common)
    only_b = sum(flags_b[c] and not flags_a[c] for c in common)
    name_a, name_b = short_model(a.model), short_model(b.model)
    return [
        f"- {a.config} x {name_a} vs {b.config} x {name_b} (first run, n={len(common)} PRs): "
        f"both comment on {both}, only {name_a} on {only_a}, only {name_b} on {only_b}, "
        f"both silent on {len(common) - both - only_a - only_b}."
    ]


def check_sheet(name: str, results: Sequence[ResultsFile]) -> list[Cluster]:
    """Every distinct finding on every PR across all results files, for the hand check."""
    reports: dict[str, list[tuple[str, Finding]]] = {}
    for res in results:
        source = f"{res.config} x {short_model(res.model)}"
        for run in res.runs:
            for r in run.results:
                reports.setdefault(r.case_id, []).extend((source, f) for f in r.findings)
    return [c for case_id, rs in sorted(reports.items()) for c in cluster(case_id, rs)]


Mark = tuple[str, str]  # (verdict, note) from the hand check


def mark_key(pr: str, file: str, line: int | str, category: str) -> tuple[str, str, str, str]:
    return (pr, file, str(line), category)


def read_marks(path: Path) -> dict[tuple[str, str, str, str], Mark]:
    """The verdict and note columns already in check.csv, so a new report keeps them."""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as file:
        return {
            mark_key(row["pr"], row["file"], row["line"], row["category"]): (
                row.get("verdict", "").strip(),
                row.get("note", "").strip(),
            )
            for row in csv.DictReader(file)
        }


def write_check_csv(
    path: Path,
    collection: Collection,
    clusters: Sequence[Cluster],
    results: Sequence[ResultsFile],
    marks: dict[tuple[str, str, str, str], Mark],
) -> None:
    runs_per_source = {f"{r.config} x {short_model(r.model)}": len(r.runs) for r in results}
    by_number = {f"{collection.name}#{pr.number}": pr for pr in collection.prs}
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "pr",
                "title",
                "url",
                "file",
                "line",
                "side",
                "category",
                "confidence",
                "seen_by",
                "explanation",
                "suggested_fix",
                "verdict",
                "note",
            ]
        )
        for c in clusters:
            pr = by_number.get(c.case_id)
            seen = ", ".join(
                f"{src} {count}/{runs_per_source.get(src, '?')}"
                for src, count in sorted(c.seen_by.items())
            )
            f = c.finding
            writer.writerow(
                [
                    c.case_id,
                    pr.title if pr else "",
                    f"{pr.url}/files" if pr and pr.url else "",
                    f.file,
                    f.line,
                    f.side.value,
                    f.category.value,
                    f"{f.confidence:.2f}",
                    seen,
                    f.explanation,
                    f.suggested_fix,
                    *marks.get(mark_key(c.case_id, f.file, f.line, f.category.value), ("", "")),
                ]
            )


def report(names: Sequence[str]) -> str:
    out = [
        "# Field test report",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. "
        "No labels: accuracy needs the hand check in each repo's check.csv.",
        "",
    ]
    for name in names:
        collection = load_collection(name)
        files = sorted((FIELD_DIR / name / "results").glob("*.json"))
        results = [load_results(p) for p in files]
        skipped = Counter(pr.skipped for pr in collection.prs if pr.skipped)
        kept = collection.kept()
        sizes = [pr.diff_bytes for pr in kept]
        out += [
            f"## {name} ({collection.url})",
            "",
            f"Scanned {collection.scanned} first-parent commits; reviewed {len(kept)} PRs. "
            f"Skipped: {_counts(skipped) or 'none'}.",
            f"Reviewed diff size p50 / p95: {_fmt(percentile(sizes, 50), ',.0f')} / "
            f"{_fmt(percentile(sizes, 95), ',.0f')} bytes.",
            "",
        ]
        for res in results:
            out += [*describe_results(res), ""]
        if len(results) > 1:
            out += ["**Agreement between rows**", ""]
            for i, a in enumerate(results):
                for b in results[i + 1 :]:
                    out += compare(a, b)
            out.append("")
        clusters = check_sheet(name, results)
        sheet = FIELD_DIR / name / "check.csv"
        marks = read_marks(sheet)
        write_check_csv(sheet, collection, clusters, results, marks)
        out += findings_table(collection, clusters, results, marks)
    return "\n".join(out)


SHOWN_CONFIDENCE = 0.5  # findings at or above this are listed in the report


def _cell(text: str, limit: int = 220) -> str:
    flat = " ".join(text.split()).replace("|", "\\|")
    return flat if len(flat) <= limit else flat[: limit - 3].rstrip() + "..."


def verdict_text(mark: Mark) -> str:
    """The hand-check verdict when set; otherwise the draft in the note, marked as a draft."""
    verdict, note = mark
    if verdict:
        return f"**{verdict}**" + (f": {note}" if note else "")
    return f"draft: {note}" if note else "not checked"


def findings_table(
    collection: Collection,
    clusters: Sequence[Cluster],
    results: Sequence[ResultsFile],
    marks: dict[tuple[str, str, str, str], Mark],
) -> list[str]:
    runs = {f"{r.config} x {short_model(r.model)}": len(r.runs) for r in results}
    by_id = {f"{collection.name}#{pr.number}": pr for pr in collection.prs}
    shown = [c for c in clusters if c.finding.confidence >= SHOWN_CONFIDENCE]
    lines = [
        f"### Findings at confidence {SHOWN_CONFIDENCE} or more ({len(shown)} of "
        f"{len(clusters)} distinct findings)",
        "",
        "| PR | Where | Category | Conf. | Flagged by (runs) | What the model said | Verdict |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in shown:
        f, pr = c.finding, by_id.get(c.case_id)
        number = c.case_id.split("#", 1)[1]
        link = f"[#{number}]({pr.url})" if pr and pr.url else f"#{number}"
        title = f" {_cell(pr.title, 70)}" if pr else ""
        seen = ", ".join(
            f"{src.split(' x ', 1)[-1]} {n}/{runs.get(src, '?')}"
            for src, n in sorted(c.seen_by.items())
        )
        mark = marks.get(mark_key(c.case_id, f.file, f.line, f.category.value), ("", ""))
        lines.append(
            f"| {link}{title} | `{f.file.rsplit('/', 1)[-1]}:{f.line}` | {f.category.value} "
            f"| {f.confidence:.2f} | {seen} | {_cell(f.explanation)} | {verdict_text(mark)} |"
        )
    lines += [
        "",
        f"{len(clusters) - len(shown)} more findings scored below {SHOWN_CONFIDENCE}; they are "
        f"in `.fieldtest/{collection.name}/check.csv`. `v2` would still post them, because its "
        "threshold is 0.",
        "",
    ]
    return lines


PUBLISHED = REPO_ROOT / "docs" / "field-test.md"
PUBLISHED_HEADER = """# Field test: v2 on real merged PRs

Generated by `uv run python -m benchmark.fieldtest report saleor fineract --publish`. The raw
diffs and logs stay in the gitignored `.fieldtest/` folder. This file holds counts, PR links
and the findings the reviewer reported, never authors or other personal data. To repeat the
test, see the `benchmark.fieldtest` commands in [CLAUDE.md](../CLAUDE.md).

Real PRs have no labels, so the tables measure noise, cost, speed and stability, not
accuracy. Accuracy comes from the hand check: a verdict marked "draft" is a first opinion
that has not been confirmed yet. "Prompt tokens served from cache" is inflated for the Xiaomi
rows: the same diffs were sent several times within minutes. A finding is an automated
check, not a statement about the projects: a flagged change may be a deliberate design choice.
"""


# --- scale table: one row per repo x model --------------------------------------------------

README_PATH = REPO_ROOT / "README.md"
SCALE_START = (
    "<!-- fieldtest:start (generated by `uv run python -m benchmark.fieldtest report "
    "saleor fineract --publish`; do not edit) -->"
)
SCALE_END = "<!-- fieldtest:end -->"


def verdict_class(mark: Mark) -> str:
    """real, borderline, false alarm or unchecked: the hand-check verdict, else the draft."""
    verdict, note = mark
    text = (verdict or note).strip().lower()
    if text.startswith(("likely real", "real", "correct", "true")):
        return "real"
    if text.startswith("borderline"):
        return "borderline"
    if "false" in text:
        return "false alarm"
    return "unchecked"


@dataclass(frozen=True)
class ScaleRow:
    repo: str
    config: str
    model: str
    runs: int
    prs: int
    commented: tuple[float, ...]  # % of PRs with any finding, per run
    confident: tuple[float, ...]  # % of PRs with a finding at SHOWN_CONFIDENCE or more, per run
    verdicts: Counter[str]  # distinct confident risks this row reported, by verdict
    agree: float | None  # % of PRs where every run agrees on comment vs silence
    errors: int
    cost: float
    latencies: tuple[float, ...]

    @property
    def reviews(self) -> int:
        return self.prs * self.runs


def scale_row(
    name: str,
    res: ResultsFile,
    clusters: Sequence[Cluster],
    marks: dict[tuple[str, str, str, str], Mark],
) -> ScaleRow:
    n = len(res.runs[0].results) if res.runs else 0

    def pct(count: int) -> float:
        return 100 * count / n if n else 0.0

    commented = tuple(pct(sum(bool(r.findings) for r in run.results)) for run in res.runs)
    confident = tuple(
        pct(sum(any(f.confidence >= SHOWN_CONFIDENCE for f in r.findings) for r in run.results))
        for run in res.runs
    )
    by_case: dict[str, list[tuple[str, Finding]]] = {}
    for i, run in enumerate(res.runs):
        for r in run.results:
            by_case.setdefault(r.case_id, []).extend(
                (f"run{i}", f) for f in r.findings if f.confidence >= SHOWN_CONFIDENCE
            )
    verdicts: Counter[str] = Counter()
    for case_id, reports in by_case.items():
        for local in cluster(case_id, reports):
            match = next(
                (
                    g
                    for g in clusters
                    if g.case_id == case_id and same_risk(g.finding, local.finding)
                ),
                None,
            )
            mark = ("", "")
            if match is not None:
                f = match.finding
                mark = marks.get(mark_key(case_id, f.file, f.line, f.category.value), ("", ""))
            verdicts[verdict_class(mark)] += 1
    agree = None
    if len(res.runs) > 1 and n:
        ids = [r.case_id for r in res.runs[0].results]
        flags = {
            case_id: {
                bool(r.findings) for run in res.runs for r in run.results if r.case_id == case_id
            }
            for case_id in ids
        }
        agree = pct(sum(len(v) == 1 for v in flags.values()))
    return ScaleRow(
        repo=name,
        config=res.config,
        model=short_model(res.model),
        runs=len(res.runs),
        prs=n,
        commented=commented,
        confident=confident,
        verdicts=verdicts,
        agree=agree,
        errors=sum(r.error is not None for run in res.runs for r in run.results),
        cost=res.total_cost(),
        latencies=tuple(r.latency_s for run in res.runs for r in run.results if r.latency_s),
    )


def scale_table(rows: Sequence[ScaleRow]) -> list[str]:
    lines = [
        "| Repo | Config | Model | Runs | PRs | Reviews | PRs with any comment | PRs with a "
        f"comment at confidence {SHOWN_CONFIDENCE}+ | Confident risks: real / borderline / "
        "false alarm | Runs agree | Errors | Cost per review | Latency p50 / p95 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        v = r.verdicts
        unchecked = f" / {v['unchecked']} unchecked" if v["unchecked"] else ""
        lines.append(
            f"| {r.repo} | {r.config} | {r.model} | {r.runs} | {r.prs} | {r.reviews} "
            f"| {_span(r.commented, '.1f', '%')} | {_span(r.confident, '.1f', '%')} "
            f"| {v['real']} / {v['borderline']} / {v['false alarm']}{unchecked} "
            f"| {_fmt(r.agree, '.0f', '%')} | {r.errors} "
            f"| ${r.cost / r.reviews if r.reviews else 0:.5f} "
            f"| {_fmt(percentile(r.latencies, 50))} s / {_fmt(percentile(r.latencies, 95))} s |"
        )
    prs = sum({r.repo: r.prs for r in rows}.values())
    reviews = sum(r.reviews for r in rows)
    lines.append(
        f"| **Total** | {len({r.config for r in rows})} configs | "
        f"{len({r.model for r in rows})} models | | **{prs}** "
        f"| **{reviews:,}** | | | | "
        f"| **{sum(r.errors for r in rows)}** "
        f"| ${sum(r.cost for r in rows):.2f} in all | |"
    )
    return lines


def replace_between(text: str, start: str, end: str, body: str) -> str:
    i, j = text.find(start), text.find(end)
    if i == -1 or j == -1 or j < i:
        raise ValueError(f"missing markers {start!r} and {end!r}")
    return text[: i + len(start)] + "\n" + body + "\n" + text[j:]


def overview(names: Sequence[str]) -> list[str]:
    rows: list[ScaleRow] = []
    for name in names:
        results = [load_results(p) for p in sorted((FIELD_DIR / name / "results").glob("*.json"))]
        clusters = check_sheet(name, results)
        marks = read_marks(FIELD_DIR / name / "check.csv")
        rows += [scale_row(name, res, clusters, marks) for res in results]
    return scale_table(rows)


# --- command line --------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.fieldtest", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("collect", help="collect merged PRs from a local clone")
    c.add_argument("--name", required=True)
    c.add_argument("--repo", required=True, type=Path, help="path to a local clone")
    c.add_argument("--url", required=True, help="https://github.com/<owner>/<repo>")
    c.add_argument("--limit", type=int, default=150, help="PRs to keep")
    c.add_argument("--scan", type=int, default=2000, help="first-parent commits to scan at most")

    r = sub.add_parser("run", help="review the collected PRs (paid: model from .env)")
    r.add_argument("--name", required=True)
    r.add_argument("--config", default="v2")
    r.add_argument("--runs", type=int, default=1)
    r.add_argument("--workers", type=int, default=8)
    r.add_argument("--max-cost", type=float, default=3.0)
    r.add_argument("--model")
    r.add_argument("--provider")
    r.add_argument("--allow-dirty", action="store_true")

    p = sub.add_parser("report", help="measure the runs and write check.csv per repo")
    p.add_argument("names", nargs="+")
    p.add_argument("--publish", action="store_true", help=f"also write {PUBLISHED.name} in docs/")

    args = parser.parse_args(argv)
    if args.command == "collect":
        col = collect(args.name, args.repo, args.url.rstrip("/"), args.limit, args.scan)
        skipped = Counter(pr.skipped for pr in col.prs if pr.skipped)
        print(
            f"{args.name}: scanned {col.scanned}, kept {len(col.kept())}, skipped {dict(skipped)}"
        )
        return 0
    if args.command == "report":
        text = report(args.names)
        path = FIELD_DIR / "report.md"
        path.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(text)
        print(f"\nwritten {path}")
        if args.publish:
            body = text.split("\n", 3)[3]  # drop the title and the generated-at line
            table = "\n".join(overview(args.names))
            published = f"{PUBLISHED_HEADER}\n## Overview\n\n{table}\n\n{body}\n"
            PUBLISHED.write_text(published, encoding="utf-8", newline="\n")
            readme = README_PATH.read_text(encoding="utf-8")
            README_PATH.write_text(
                replace_between(readme, SCALE_START, SCALE_END, table),
                encoding="utf-8",
                newline="\n",
            )
            print(f"written {PUBLISHED} and the field-test table in {README_PATH.name}")
        return 0
    return _run(args)


def _run(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
        commit, dirty = git_state()
        if dirty and not args.allow_dirty:
            raise RunnerError("reviewer/ or benchmark/ has uncommitted changes; commit first")
        cases = field_cases(args.name)
        llm, model, provider = make_llm(config, args.model, args.provider)
    except (RunnerError, SettingsError, LLMError, ValueError, FileNotFoundError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    started = datetime.now(UTC)
    total, done = len(cases) * args.runs, 0
    print(f"{config.name} x {model} on field-{args.name}: {len(cases)} PRs x {args.runs} runs")

    def progress(run_index: int, result: CaseResult) -> None:
        nonlocal done
        done += 1
        status = f"error: {result.error}" if result.error else f"{len(result.findings)} findings"
        print(
            f"  [{done}/{total}] run {run_index + 1} {result.case_id}: {status} "
            f"({_fmt(result.latency_s)} s)",
            flush=True,
        )

    outcome = run_benchmark(
        cases,
        config=config,
        llm=llm,
        runs=args.runs,
        workers=args.workers,
        max_cost=args.max_cost,
        on_result=progress,
    )
    results = ResultsFile(
        config=config.name,
        model=model,
        provider=provider,
        split=f"field-{args.name}",
        git_commit=commit,
        case_set=id_set_hash(c.id for c in cases),
        dirty=dirty,
        started_at=started,
        finished_at=datetime.now(UTC),
        stopped_early=outcome.stopped_early,
        runs=outcome.runs,
    )
    path = save_results(results, FIELD_DIR / args.name / "results")
    print(f"saved {path}\ncost ${results.total_cost():.4f}")
    if outcome.stopped_early:
        print(f"STOPPED EARLY: {outcome.stopped_early}")
    return 1 if outcome.stopped_early else 0


if __name__ == "__main__":
    raise SystemExit(main())
