"""Charts and calendar layout, without a server."""

import datetime as dt

import pytest
from harness import FakeTerminal

from odooterm.ui import charts
from odooterm.ui.agenda import Entry, lanes


def chart(values, index=0, series=()):
    return charts.Chart([f"L{i}" for i in range(len(values))], values, lambda v: f"{v:g}", lambda v, step: f"{v:g}",
                        index, list(series))


def draw(kind, *arguments, columns=60, rows=16):
    term = FakeTerminal(columns, rows)
    kind(term, 0, rows, *arguments)
    return term.text


@pytest.mark.parametrize("values, expected", [
    ([0, 95], (0, 100, 20)), ([-30, 50], (-40, 60, 20)), ([0, 0], (0, 1, 0.2)), ([3], (0, 3, 1))])
def test_axis_has_round_marks(values, expected):
    assert charts.scale(values, 15 if expected[2] != 1 else 9) == pytest.approx(expected)


def test_columns_grow_from_zero():
    text = draw(charts.columns, chart([10, -5]))
    assert "█" in text and "░" in text and "▲" in text
    lines = text.split("\n")
    assert max(i for i, line in enumerate(lines) if "█" in line) < min(i for i, line in enumerate(lines) if "░" in line)


def test_parts_add_up_to_the_whole():
    split = chart([10, 7], series=[("a", [4, 7]), ("b", [6, 0])])
    assert charts.parts(split, 0, 10) == [("█", 0, 4), ("▒", 4, 10)]
    assert charts.parts(split, 1, 10) == [("█", 0, 10)]


def test_many_series_are_added_up():
    series = [(str(i), [i, 1]) for i in range(20)]
    merged = charts.merge(series, "rest")
    assert len(merged) == len(charts.FILLS) and merged[-1][0] == "rest"
    assert sum(values[0] for _, values in merged) == sum(range(20))


@pytest.mark.parametrize("kind", [charts.columns, charts.lines, charts.pie])
@pytest.mark.parametrize("values", [[0], [5], [0, 0, 0], list(range(90)), [0.001, 0.002], [1e9, 1]])
def test_every_chart_fits_every_size(kind, values):
    for size in (60, 9), (80, 18), (200, 60):
        draw(kind, chart(values, len(values) - 1), columns=size[0], rows=size[1])


def test_pie_shows_shares():
    text = draw(charts.pie, chart([75, 25]), columns=80)
    assert "75%" in text and "25%" in text and text.count("█") > 2 * text.count("▒")


def test_chart_data_of_a_dashboard_card():
    assert charts.card_values({"values": [{"label": "a", "value": 2}]}) == (["a"], [2], False)
    assert charts.card_values({"values": [{"x": "a", "y": 2}]}) == (["a"], [2], True)
    assert charts.card_values({"labels": ["a"], "values": [2.0]}) == (["a"], [2], False)


def test_lanes():
    assert lanes([(0, 2), (0, 1), (1, 3), (2, 4)]) == [0, 1, 1, 0]


def test_days_of_an_event():
    day = dt.date(2026, 3, 2)
    at = lambda days, hour: dt.datetime.combine(day + dt.timedelta(days=days), dt.time(hour))
    until_midnight = Entry({}, at(0, 22), at(1, 0), False, True)
    assert until_midnight.on(day) and not until_midnight.on(day + dt.timedelta(days=1))
    assert until_midnight.minutes(day) == (22 * 60, 24 * 60)
    night = Entry({}, at(0, 22), at(1, 2), False, True)
    assert night.minutes(day + dt.timedelta(days=1)) == (0, 120) and not night.above
    assert Entry({}, at(0, 9), at(2, 9), False, True).above
