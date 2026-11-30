"""The README charts, drawn as static SVG from the results files. Never edited by hand.

    uv run python -m benchmark.charts          # rebuild docs/charts/ (field data if present)
    uv run python -m benchmark.charts --check  # exit 1 if the charts are out of date

Two steps, so the charts rebuild anywhere:

1. Numbers: benchmark rows come from benchmark/results/ (as the README table does); field-test
   rows come from the gitignored .fieldtest/ when it exists. Both go to docs/charts/data.json,
   which is committed. Without .fieldtest/ the field part of data.json is kept as it is.
2. Drawing: every SVG is drawn from data.json alone, once for GitHub's light theme and once for
   its dark theme (the README picks one with <picture>).

Design rules (README dashboard): one question per chart, a comparison in each, direct labels,
two colors plus gray, rounded numbers.
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from benchmark import fieldtest
from benchmark.cases import case_set_hash, load_cases
from benchmark.readme import BENCHMARK_DIR, SPLITS, publishable
from benchmark.results import load_results
from benchmark.score import Spread, score
from benchmark.splits import load_splits
from reviewer.configs import load_config

CHARTS_DIR = BENCHMARK_DIR.parent / "docs" / "charts"
DATA_FILE = CHARTS_DIR / "data.json"
BEST = "v2"  # the config the README recommends; highlighted where configs are compared
NAMES = {
    "mimo-v2.6-flash": "MiMo flash",
    "mimo-v2.6-pro": "MiMo pro",
    "muse-ember": "Muse Ember",
    "rules": "Rules baseline",
}

# --- 1. numbers ---------------------------------------------------------------------------


def _spread(s: Spread) -> dict[str, Any]:
    return {"mean": s.mean, "low": s.low, "high": s.high, "n": list(dict.fromkeys(s.ns))}


def benchmark_data(results_dir: Path = BENCHMARK_DIR / "results") -> list[dict[str, Any]]:
    """The README table's rows: newest clean file per split x config x model."""
    splits = load_splits(BENCHMARK_DIR / "splits.yaml")
    cases = load_cases(BENCHMARK_DIR / "cases")
    by_split = {s: [c for c in cases if splits.get(c.id) == s] for s in SPLITS}
    case_sets = {s: case_set_hash(cs) for s, cs in by_split.items()}
    files = [load_results(p) for p in sorted(results_dir.glob("*.json"))]
    rows = []
    for r in publishable(files, case_sets):
        threshold = load_config(r.config).threshold
        report = score(by_split[r.split], r.runs, (threshold,))
        t = report.thresholds[threshold]
        rows.append(
            {
                "split": r.split,
                "config": r.config,
                "model": fieldtest.short_model(r.model),
                "runs": len(r.runs),
                "recall": _spread(t.recall),
                "precision": _spread(t.precision),
                "clean_flagged": t.clean_prs_with_false_alarm.mean,
                "cost_per_pr": report.cost_per_pr.mean,
            }
        )
    return rows


def field_data(names: Sequence[str] = ("saleor", "fineract")) -> list[dict[str, Any]] | None:
    """One row per model over both repos, from the same rows as the README field table.
    None when .fieldtest/ is not here (it is gitignored)."""
    if not all((fieldtest.FIELD_DIR / name / "results").is_dir() for name in names):
        return None
    rows: dict[str, dict[str, Any]] = {}
    for name in names:
        results = [
            load_results(p) for p in sorted((fieldtest.FIELD_DIR / name / "results").glob("*.json"))
        ]
        clusters = fieldtest.check_sheet(name, results)
        marks = fieldtest.read_marks(fieldtest.FIELD_DIR / name / "check.csv")
        for res in results:
            s = fieldtest.scale_row(name, res, clusters, marks)
            row = rows.setdefault(
                s.model,
                {"model": s.model, "prs": 0, "reviews": 0, "cost": 0.0, "verdicts": Counter()},
            )
            row.setdefault("commented", []).extend(s.commented)
            row.setdefault("confident", []).extend(s.confident)
            row["prs"] += s.prs
            row["reviews"] += s.reviews
            row["cost"] += s.cost
            row["verdicts"].update(s.verdicts)
    out = []
    for row in rows.values():
        v = row.pop("verdicts")
        commented, confident = row.pop("commented"), row.pop("confident")
        out.append(
            {
                **row,
                "commented_pct": sum(commented) / len(commented),
                "confident_pct": sum(confident) / len(confident),
                "real": v["real"],
                "borderline": v["borderline"],
                "false_alarm": v["false alarm"],
                "unchecked": v["unchecked"],
                "cost_per_review": row["cost"] / row["reviews"] if row["reviews"] else None,
            }
        )
    return sorted(out, key=lambda r: r["model"])


LOOP_REPO = "keycloak"  # the held-out repo: never used to write the fix it checks
LOOP_MODEL = "mimo-v2.6-flash"


def loop_data(name: str = LOOP_REPO) -> list[dict[str, Any]] | None:
    """Per config, on the held-out repo and one model: hand-checked confident false alarms
    and real risks per run. None when .fieldtest/ is not here."""
    folder = fieldtest.FIELD_DIR / name / "results"
    if not folder.is_dir():
        return None
    marks = fieldtest.read_marks(fieldtest.FIELD_DIR / name / "check.csv")
    rows = []
    for path in sorted(folder.glob("*.json")):
        res = load_results(path)
        if fieldtest.short_model(res.model) != LOOP_MODEL:
            continue
        false_alarms, real, unchecked = [], [], 0
        for run in res.runs:
            verdicts: Counter[str] = Counter()
            for result in run.results:
                for f in result.findings:
                    if f.confidence < fieldtest.SHOWN_CONFIDENCE:
                        continue
                    key = fieldtest.mark_key(result.case_id, f.file, f.line, f.category.value)
                    verdicts[fieldtest.verdict_class(marks.get(key, ("", "")))] += 1
            false_alarms.append(verdicts["false alarm"])
            real.append(verdicts["real"])
            unchecked += verdicts["unchecked"]
        rows.append(
            {
                "repo": name,
                "config": res.config,
                "model": LOOP_MODEL,
                "prs": len(res.runs[0].results) if res.runs else 0,
                "false_alarms": false_alarms,
                "real": real,
                "unchecked": unchecked,
                "cost": res.total_cost(),
            }
        )
    return rows


def collect(previous: dict[str, Any] | None) -> dict[str, Any]:
    field, loop = field_data(), loop_data()
    if field is None:
        field = (previous or {}).get("field", [])
    if loop is None:
        loop = (previous or {}).get("loop", [])
    return {"benchmark": benchmark_data(), "field": field, "loop": loop}


# --- 2. drawing ---------------------------------------------------------------------------

W = 720
LABEL_X = 24  # row labels start here
PLOT_L, PLOT_R = 170, 650
FONT = 'system-ui, -apple-system, "Segoe UI", Helvetica, Arial, sans-serif'


@dataclass(frozen=True)
class Theme:
    name: str
    surface: str  # GitHub's page color: the ring around dots and the gaps between segments
    ink: str
    ink2: str
    muted: str
    grid: str
    axis: str
    focus: str  # blue: the value the chart is about
    accent: str  # orange: false alarms only
    ref: str  # gray: the value it is compared with


LIGHT = Theme(
    "light", "#ffffff", "#0b0b0b", "#52514e", "#6b6a65", "#e1e0d9", "#c3c2b7",
    "#2a78d6", "#eb6834", "#a3a29b",
)  # fmt: skip
DARK = Theme(
    "dark", "#0d1117", "#f0efec", "#c3c2b7", "#9a9993", "#2c2c2a", "#383835",
    "#3987e5", "#d95926", "#6b6a65",
)  # fmt: skip


class Svg:
    def __init__(self, theme: Theme, height: int) -> None:
        self.t, self.h, self.parts = theme, height, []

    def text(self, x: float, y: float, s: str, *, size: int = 13, color: str | None = None,
             weight: int = 400, anchor: str = "start") -> None:  # fmt: skip
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
            f'fill="{color or self.t.ink}" text-anchor="{anchor}">{escape(s)}</text>'
        )

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str, width: float = 1,
             cap: str = "butt") -> None:  # fmt: skip
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="{cap}"/>'
        )

    def dot(self, x: float, y: float, color: str, r: float = 6) -> None:
        self.parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}" '
            f'stroke="{self.t.surface}" stroke-width="2"/>'
        )

    def rect(self, x: float, y: float, w: float, h: float, color: str, r: float = 4) -> None:
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h:.1f}" '
            f'rx="{r}" fill="{color}"/>'
        )

    def header(self, title: str, subtitle: str) -> None:
        self.text(LABEL_X, 30, title, size=17, weight=600)
        self.text(LABEL_X, 52, subtitle, color=self.t.ink2)

    def legend(self, y: float, items: Sequence[tuple[str, str]]) -> None:
        x = LABEL_X
        for color, label in items:
            self.dot(x + 6, y - 4, color, r=5)
            self.text(x + 16, y, label, size=12, color=self.t.ink2)
            x += 16 + _width(label, 12) + 24

    def footer(self, note: str) -> None:
        self.text(LABEL_X, self.h - 14, note, size=11, color=self.t.muted)

    def render(self, title: str) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{self.h}" '
            f'viewBox="0 0 {W} {self.h}" font-family=\'{FONT}\' role="img">'
            f"<title>{escape(title)}</title>" + "".join(self.parts) + "</svg>\n"
        )


def _width(s: str, size: int) -> float:
    return len(s) * size * 0.56


def _pct(v: float) -> str:
    return f"{v * 100:.0f}%"


def _axis(svg: Svg, y_top: float, y_bottom: float, lo: float, hi: float,
          ticks: Sequence[float], fmt: Any) -> Any:  # fmt: skip
    def x(v: float) -> float:
        return PLOT_L + (v - lo) / (hi - lo) * (PLOT_R - PLOT_L)

    for tick in ticks:
        svg.line(x(tick), y_top, x(tick), y_bottom, svg.t.grid)
        svg.text(x(tick), y_bottom + 16, fmt(tick), size=11, color=svg.t.muted, anchor="middle")
    return x


def dumbbell(theme: Theme, *, title: str, subtitle: str, legend: tuple[str, str],
             rows: Sequence[tuple[str, float | None, float, str, str]],
             lo: float, hi: float, ticks: Sequence[float], fmt: Any, note: str) -> str:  # fmt: skip
    """Rows of (label, reference value, focus value, reference text, focus text): a gray dot,
    a blue dot, a line between them, each dot labelled."""
    top, step = 104, 48
    height = top + step * len(rows) + 52
    svg = Svg(theme, height)
    svg.header(title, subtitle)
    svg.legend(80, [(theme.ref, legend[0]), (theme.focus, legend[1])])
    x = _axis(svg, top - 8, top + step * len(rows) - 16, lo, hi, ticks, fmt)
    for i, (label, ref, focus, ref_text, focus_text) in enumerate(rows):
        y = top + 14 + step * i
        svg.text(LABEL_X, y + 4, label, weight=600)
        if ref is not None:
            svg.line(x(ref), y, x(focus), y, theme.axis, 2, "round")
            svg.dot(x(ref), y, theme.ref)
        svg.dot(x(focus), y, theme.focus)
        # Each label sits on the far side of its dot, away from the other one. When both
        # values print the same, the dots overlap and one label says it.
        right_is_ref = ref is not None and ref > focus
        if ref_text == focus_text:
            ref = None
        for value, text, color, is_right in (
            (ref, ref_text, theme.ink2, right_is_ref),
            (focus, focus_text, theme.ink, not right_is_ref),
        ):
            if value is None:
                continue
            if is_right and x(value) + 12 + _width(text, 13) > W - 8:
                # No room to the right: above the dot, ending at the image's edge at most.
                end = min(x(value) + _width(text, 13) / 2, W - 8)
                svg.text(end, y - 12, text, color=color, anchor="end")
            elif is_right:
                svg.text(x(value) + 12, y + 4, text, color=color)
            elif x(value) - 12 - _width(text, 13) < PLOT_L - 8:
                # No room to the left without running into the row name: above the dot.
                svg.text(x(value) - 4, y - 12, text, color=color)
            else:
                svg.text(x(value) - 12, y + 4, text, color=color, anchor="end")
    svg.footer(note)
    return svg.render(title)


def verdict_bars(theme: Theme, field: Sequence[dict[str, Any]]) -> str:
    title = "What were its confident findings on 300 real PRs?"
    rows = sorted(field, key=lambda r: -(r["real"] + r["borderline"] + r["false_alarm"]))
    most = max((r["real"] + r["borderline"] + r["false_alarm"] for r in rows), default=1) or 1
    top, step, bar = 104, 46, 24
    svg = Svg(theme, top + step * len(rows) + 40)
    svg.header(title, "Findings at confidence 0.5 or more, by hand-check verdict.")
    parts = [("real", "Real risk", theme.focus), ("borderline", "Borderline", theme.ref),
             ("false_alarm", "False alarm", theme.accent)]  # fmt: skip
    svg.legend(80, [(color, label) for _, label, color in parts])
    unit = (PLOT_R - PLOT_L) / most
    for i, row in enumerate(rows):
        y = top + step * i
        svg.text(LABEL_X, y + 17, NAMES.get(row["model"], row["model"]), weight=600)
        x = PLOT_L
        for key, _, color in parts:
            count = row[key]
            if not count:
                continue
            w = count * unit
            svg.rect(x, y, w - 2, bar, color)
            if w > 22:
                svg.text(x + 8, y + 17, str(count), size=12, color="#ffffff", weight=600)
            x += w
        total = row["real"] + row["borderline"] + row["false_alarm"]
        svg.text(x + 8, y + 17, f"{total} in all" if total else "none", color=theme.ink2)
    svg.footer("One risk reported at two lines counts twice. Muse Ember is meta/muse-ember.")
    return svg.render(title)


@dataclass(frozen=True)
class Panel:
    key: str
    name: str
    lo: float
    hi: float
    ticks: tuple[float, ...]
    fmt: Any  # value -> label
    tick_fmt: Any = None  # axis ticks, when they need fewer digits than values


PANEL_L, PANEL_R, PANEL_GAP = 190, 690, 56


PanelRow = tuple[str, bool, dict[str, tuple[float, float, float]]]


def panels(theme: Theme, *, title: str, subtitle: str, note: str, specs: Sequence[Panel],
           rows: Sequence[PanelRow]) -> str:  # fmt: skip
    """Small multiples: one row per item, one panel per measure, each on its own scale.
    A row is (label, highlighted, {panel key: (mean, low, high)}). Dot = mean, line = range."""
    top, step = 120, 40
    svg = Svg(theme, top + step * len(rows) + 48)
    svg.header(title, subtitle)
    width = (PANEL_R - PANEL_L - PANEL_GAP * (len(specs) - 1)) / len(specs)
    y_bottom = top + step * len(rows) - 12
    for p_index, spec in enumerate(specs):
        left = PANEL_L + p_index * (width + PANEL_GAP)

        def x(v: float, left: float = left, spec: Panel = spec) -> float:
            return left + (v - spec.lo) / (spec.hi - spec.lo) * width

        svg.text(left, top - 24, spec.name, size=13, weight=600, color=theme.ink2)
        for tick in spec.ticks:
            svg.line(x(tick), top - 12, x(tick), y_bottom, theme.grid)
            svg.text(x(tick), y_bottom + 16, (spec.tick_fmt or spec.fmt)(tick), size=11,
                     color=theme.muted,
                     anchor="middle")  # fmt: skip
        for i, (_, highlighted, values) in enumerate(rows):
            if spec.key not in values:
                continue
            mean, low, high = values[spec.key]
            y = top + 6 + step * i
            if high > low:
                svg.line(x(low), y, x(high), y, theme.axis, 2, "round")
            svg.dot(x(mean), y, theme.focus if highlighted else theme.ref)
            svg.text(x(mean), y - 11, spec.fmt(mean), size=12, anchor="middle",
                     color=theme.ink if highlighted else theme.ink2)  # fmt: skip
    for i, (label, highlighted, _) in enumerate(rows):
        svg.text(LABEL_X, top + 10 + step * i, label, weight=600 if highlighted else 400)
    svg.footer(note)
    return svg.render(title)


def _range(s: dict[str, Any]) -> tuple[float, float, float]:
    return s["mean"], s["low"], s["high"]


_PCT_PANELS = (
    Panel("recall", "Recall", 0.8, 1.0, (0.8, 0.9, 1.0), _pct),
    Panel("precision", "Precision", 0.8, 1.0, (0.8, 0.9, 1.0), _pct),
)


def config_panels(theme: Theme, bench: Sequence[dict[str, Any]]) -> str:
    rows = [r for r in bench if r["split"] == "dev" and r["model"] == "mimo-v2.6-pro"]
    labels = {"v1": "v1 baseline", "v2": "v2 one per risk", "v2_1": "v2_1 + verify"}
    return panels(
        theme,
        title="Did each prompt change help?",
        subtitle="Dev split, MiMo pro, 3 runs each. Dot = mean, line = lowest to highest run.",
        note="Recall: share of the 10 labelled risks found. "
        "Precision: share of findings that were right.",
        specs=_PCT_PANELS,
        rows=[
            (labels.get(r["config"], r["config"]), r["config"] == BEST,
             {"recall": _range(r["recall"]), "precision": _range(r["precision"])})
            for r in sorted(rows, key=lambda r: r["config"])
        ],
    )  # fmt: skip


DEFAULT_MODEL = "mimo-v2.6-pro"
VENDOR_NAMES = {
    "claude-sonnet-5.5": "Claude Sonnet 5.5",
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "gemini-4-carbon": "Gemini 4 Carbon",
}


def model_panels(theme: Theme, bench: Sequence[dict[str, Any]]) -> str | None:
    rows = [
        r for r in bench
        if r["split"] == "dev" and r["config"] == BEST and r["cost_per_pr"] is not None
    ]  # fmt: skip
    if len(rows) < 2:
        return None
    rows.sort(key=lambda r: r["cost_per_pr"])
    top_cost = max(r["cost_per_pr"] for r in rows) * 1000
    hi = max(2.0, float(int(top_cost) + 2 - int(top_cost) % 2))
    ticks = tuple(float(t) for t in range(0, int(hi) + 1, max(2, int(hi) // 4)))

    def dollars(v: float) -> str:
        return f"${v:.2f}" if v < 1 else f"${v:.1f}" if v < 10 else f"${v:.0f}"

    def name(model: str) -> str:
        return NAMES.get(model) or VENDOR_NAMES.get(model, model)

    return panels(
        theme,
        title="Which model?",
        subtitle="Config v2 on the dev split, 3 runs each. Cost in dollars per 1,000 reviewed PRs.",
        note="Same prompt, temperature 0, each model pinned to its own vendor. "
        "The dev set has 10 labelled risks.",
        specs=(
            *_PCT_PANELS,
            Panel("cost", "Cost per 1,000 PRs", 0.0, hi, ticks, dollars, lambda v: f"${v:.0f}"),
        ),
        rows=[
            (name(r["model"]), r["model"] == DEFAULT_MODEL,
             {"recall": _range(r["recall"]), "precision": _range(r["precision"]),
              "cost": (r["cost_per_pr"] * 1000,) * 3})
            for r in rows
        ],
    )  # fmt: skip


def rules_vs_llm(theme: Theme, bench: Sequence[dict[str, Any]],
                 field: Sequence[dict[str, Any]]) -> str | None:  # fmt: skip
    # The held-out split when both have a row there: the rules were tuned on dev.
    split = "test" if _find(bench, split="test", config="rules_v1") else "dev"
    rules = _find(bench, split=split, config="rules_v1")
    llm = _find(bench, split=split, config=BEST, model=DEFAULT_MODEL)
    rules_dev = _find(bench, split="dev", config="rules_v1")
    rules_field = _find(field, model="rules")
    llm_field = _find(field, model=DEFAULT_MODEL)
    if not (rules and llm and rules_dev and rules_field and llm_field):
        return None
    where = "held-out test split" if split == "test" else "dev split, where the rules were tuned"
    tuned = (
        f" On dev, where they were tuned, the rules found {_pct(rules_dev['recall']['mean'])}."
        if split == "test"
        else ""
    )

    def row(label: str, a: float, b: float) -> tuple[str, float, float, str, str]:
        def fmt(v: float) -> str:  # one decimal for small rates, so 0.7% does not read as 1%
            return f"{v * 100:.1f}%" if 0 < v < 0.1 else _pct(v)

        return label, a, b, fmt(a), fmt(b)

    return dumbbell(
        theme,
        title="Do you need an LLM at all?",
        subtitle=f"Rules only (keywords, patterns, no model) vs v2 x MiMo pro.{tuned}",
        legend=("Rules baseline", "LLM: v2 x MiMo pro"),
        rows=[
            row("Recall", rules["recall"]["mean"], llm["recall"]["mean"]),
            row("Precision", rules["precision"]["mean"], llm["precision"]["mean"]),
            row("Clean PRs flagged", rules["clean_flagged"], llm["clean_flagged"]),
            row("Real PRs flagged", rules_field["confident_pct"] / 100,
                llm_field["confident_pct"] / 100),
        ],
        lo=0.0, hi=1.0, ticks=(0, 0.25, 0.5, 0.75, 1.0), fmt=_pct,
        note=f"First three rows: {where}. Last row: 300 real merged PRs. "
        "Higher is better for the first two rows.",
    )  # fmt: skip


def loop_chart(theme: Theme, loop: Sequence[dict[str, Any]]) -> str | None:
    before, after = _find(loop, config=BEST), _find(loop, config="v2_2")
    if not (before and after) or before["unchecked"] or after["unchecked"]:
        return None
    runs = len(before["false_alarms"])

    def mean(values: Sequence[int]) -> float:
        return sum(values) / len(values) if values else 0.0

    def caught(row: dict[str, Any]) -> int:
        return sum(1 for n in row["real"] if n)

    fa_before, fa_after = mean(before["false_alarms"]), mean(after["false_alarms"])
    return dumbbell(
        theme,
        title="Did the fix work on PRs it had never seen?",
        subtitle=f"{after['prs']} Keycloak PRs, not used to write the fix. MiMo flash, "
        f"{runs} runs each. Every confident finding checked by hand.",
        legend=("v2", "v2_2 (v2 + false-alarm checklist)"),
        rows=[
            ("False alarms per run", fa_before, fa_after, f"{fa_before:.1f}".removesuffix(".0"),
             f"{fa_after:.1f}".removesuffix(".0")),
            ("Runs catching the risk", caught(before), caught(after),
             f"{caught(before)} of {runs}", f"{caught(after)} of {runs}"),
        ],
        lo=0.0, hi=float(runs), ticks=tuple(float(t) for t in range(runs + 1)),
        fmt=lambda v: f"{v:.0f}",
        note=f"Lower is better for false alarms, higher for catches. Cost for "
        f"{after['prs'] * runs} reviews: ${before['cost']:.2f} vs ${after['cost']:.2f}.",
    )  # fmt: skip


def hero(theme: Theme, flash: dict[str, Any], bench_precision: float) -> str:
    found = flash["real"] + flash["borderline"] + flash["false_alarm"]
    big = f"{flash['real']} of {found}"
    title = f"{big} confident findings on real PRs were real risks"
    svg = Svg(theme, 132)
    svg.text(LABEL_X, 76, big, size=56, weight=600)
    x = LABEL_X + _width(big, 56) + 28
    svg.text(x, 48, "confident findings on 300 real PRs were real risks", size=16, weight=600)
    svg.text(x, 72, f"MiMo flash, the model the Action uses. Its benchmark precision: "
             f"{_pct(bench_precision)}.", color=theme.ink2)  # fmt: skip
    svg.text(x, 94, "Every finding checked by hand.", size=12, color=theme.muted)
    return svg.render(title)


def _find(rows: Sequence[dict[str, Any]], **match: str) -> dict[str, Any] | None:
    return next((r for r in rows if all(r.get(k) == v for k, v in match.items())), None)


def draw(data: dict[str, Any], theme: Theme) -> dict[str, str]:
    bench, all_field = data["benchmark"], data["field"]
    out = {"prompt-changes": config_panels(theme, bench)}
    models_chart = model_panels(theme, bench)
    if models_chart:
        out["models"] = models_chart
    loop = loop_chart(theme, data.get("loop", []))
    if loop:
        out["loop"] = loop
    # Verdict-based charts use only rows whose confident findings were all hand-checked.
    field = [r for r in all_field if not r.get("unchecked") and r["model"] != "rules"]
    if not field:
        return out
    versus = rules_vs_llm(theme, bench, all_field)
    if versus:
        out["rules-vs-llm"] = versus
    models = [m for m in ("mimo-v2.6-flash", "mimo-v2.6-pro") if _find(field, model=m)]

    def test_row(model: str) -> dict[str, Any] | None:
        return _find(bench, split="test", config=BEST, model=model)

    def share(row: dict[str, Any]) -> tuple[float, str]:
        found = row["real"] + row["borderline"] + row["false_alarm"]
        value = row["real"] / found if found else 0.0
        return value, f"{_pct(value)} ({row['real']} of {found})"

    precision_rows = []
    for m in models:
        f, b = _find(field, model=m), test_row(m)
        assert f is not None
        value, text = share(f)
        ref = b["precision"]["mean"] if b else None
        precision_rows.append((NAMES[m], ref, value, _pct(ref) if ref is not None else "", text))
    out["precision-gap"] = dumbbell(
        theme,
        title="Does benchmark precision hold on real PRs?",
        subtitle="Share of its findings that were right: benchmark test split vs 300 real PRs.",
        legend=("Benchmark (16 synthetic cases)", "Real PRs (confidence 0.5+, hand-checked)"),
        rows=precision_rows, lo=0.0, hi=1.0, ticks=(0, 0.25, 0.5, 0.75, 1.0), fmt=_pct,
        note="Config v2. Real-PR share = real risks / all confident findings; "
             "borderline counts as not real.",
    )  # fmt: skip
    out["field-verdicts"] = verdict_bars(theme, field)

    order = sorted(field, key=lambda r: -r["commented_pct"])
    out["threshold"] = dumbbell(
        theme,
        title="How often does it comment on a real PR?",
        subtitle="Share of 300 merged PRs that got a comment: as v2 posts today, "
                 "and with a 0.5 cutoff.",
        legend=("Any finding (v2 today)", "Findings at confidence 0.5+"),
        rows=[(NAMES.get(r["model"], r["model"]), r["commented_pct"] / 100,
               r["confident_pct"] / 100, f"{r['commented_pct']:.1f}%",
               f"{r['confident_pct']:.1f}%") for r in order],
        lo=0.0, hi=0.04, ticks=(0, 0.01, 0.02, 0.03, 0.04), fmt=_pct,
        note="Mean over runs and both repos (Saleor, Fineract). The MCP tool uses the 0.5 cutoff.",
    )  # fmt: skip

    def per_1000(v: float) -> str:
        return f"${v * 1000:.2f}" if v * 1000 < 1 else f"${v * 1000:.1f}"

    cost_rows = []
    for m in models:
        f, b = _find(field, model=m), test_row(m)
        assert f is not None
        ref = b["cost_per_pr"] if b else None
        cost_rows.append(
            (
                NAMES[m],
                ref,
                f["cost_per_review"],
                per_1000(ref) if ref else "",
                per_1000(f["cost_per_review"]),
            )
        )
    out["cost"] = dumbbell(
        theme,
        title="What does a review cost?",
        subtitle="Dollars per 1,000 reviewed PRs: small benchmark diffs vs real merged PRs.",
        legend=("Benchmark (test split)", "Real PRs"),
        rows=cost_rows, lo=0.0, hi=0.002, ticks=(0, 0.0005, 0.001, 0.0015, 0.002),
        fmt=lambda v: f"${v * 1000:.1f}".replace(".0", ""),
        note="Cost as OpenRouter reports it, config v2, mean per reviewed PR.",
    )  # fmt: skip

    flash, flash_bench = _find(field, model="mimo-v2.6-flash"), test_row("mimo-v2.6-flash")
    if flash and flash_bench:
        out["headline"] = hero(theme, flash, flash_bench["precision"]["mean"])
    return out


def build(data: dict[str, Any]) -> dict[str, str]:
    files = {"data.json": json.dumps(data, indent=2) + "\n"}
    for theme in (LIGHT, DARK):
        for name, text in draw(data, theme).items():
            files[f"{name}-{theme.name}.svg"] = text
    return files


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.charts", description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if docs/charts/ is stale")
    args = parser.parse_args(argv)
    previous = json.loads(DATA_FILE.read_text(encoding="utf-8")) if DATA_FILE.exists() else None
    files = build(collect(previous))
    if args.check:
        stale = [
            n
            for n, text in files.items()
            if not (CHARTS_DIR / n).exists() or (CHARTS_DIR / n).read_text(encoding="utf-8") != text
        ]
        if stale:
            print(
                f"docs/charts/ is out of date ({', '.join(stale)}): run python -m benchmark.charts"
            )
            return 1
        return 0
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (CHARTS_DIR / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} files to {CHARTS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
