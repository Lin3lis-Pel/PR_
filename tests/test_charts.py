"""The README charts: in step with the results files, valid SVG, and drawn from data alone."""

import json
import xml.etree.ElementTree as ET

from benchmark import charts


def test_charts_are_up_to_date() -> None:
    assert charts.main(["--check"]) == 0, "run: uv run python -m benchmark.charts"


def test_every_chart_is_valid_svg_with_a_title() -> None:
    data = json.loads(charts.DATA_FILE.read_text(encoding="utf-8"))
    for name, text in charts.build(data).items():
        if not name.endswith(".svg"):
            continue
        root = ET.fromstring(text)
        assert root.tag.endswith("svg"), name
        assert root.find("{http://www.w3.org/2000/svg}title") is not None, name


def test_without_field_data_only_the_benchmark_charts_are_drawn() -> None:
    data = json.loads(charts.DATA_FILE.read_text(encoding="utf-8"))
    drawn = charts.draw({"benchmark": data["benchmark"], "field": []}, charts.LIGHT)
    assert list(drawn) == ["prompt-changes", "models"]


def test_unchecked_field_rows_stay_out_of_verdict_charts() -> None:
    data = json.loads(charts.DATA_FILE.read_text(encoding="utf-8"))
    drawn = charts.draw(data, charts.LIGHT)
    assert "Rules baseline" not in drawn["field-verdicts"]
    assert "Rules baseline" in drawn["rules-vs-llm"]


def test_equal_values_get_one_label() -> None:
    svg = charts.dumbbell(
        charts.LIGHT,
        title="t",
        subtitle="s",
        legend=("a", "b"),
        rows=[("row", 0.5, 0.5, "0.7%", "0.7%")],
        lo=0.0,
        hi=1.0,
        ticks=(0.0, 1.0),
        fmt=str,
        note="n",
    )
    assert svg.count(">0.7%<") == 1


def test_no_label_runs_past_the_right_edge() -> None:
    svg = charts.dumbbell(
        charts.LIGHT,
        title="t",
        subtitle="s",
        legend=("a", "b"),
        rows=[("row", 1.0, 0.2, "100% on the benchmark", "20%")],
        lo=0.0,
        hi=1.0,
        ticks=(0.0, 1.0),
        fmt=str,
        note="n",
    )
    for text in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}text"):
        x, anchor = float(text.get("x", 0)), text.get("text-anchor")
        right = x if anchor == "end" else x + charts._width(text.text or "", 13)
        assert right <= charts.W, text.text


def test_a_left_label_never_runs_into_the_row_names() -> None:
    svg = charts.dumbbell(
        charts.LIGHT,
        title="t",
        subtitle="s",
        legend=("a", "b"),
        rows=[("False alarms per run", 1.7, 0.0, "1.7", "0")],
        lo=0.0,
        hi=3.0,
        ticks=(0.0, 3.0),
        fmt=str,
        note="n",
    )
    for text in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}text"):
        if text.text == "0" and text.get("text-anchor") == "end":
            assert float(text.get("x", 0)) - charts._width("0", 13) >= charts.PLOT_L - 8


def test_light_and_dark_use_their_own_ink() -> None:
    data = json.loads(charts.DATA_FILE.read_text(encoding="utf-8"))
    files = charts.build(data)
    light, dark = files["prompt-changes-light.svg"], files["prompt-changes-dark.svg"]
    assert charts.LIGHT.ink in light and charts.LIGHT.ink not in dark
    assert charts.DARK.ink in dark
