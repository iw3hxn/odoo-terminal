"""Charts drawn with characters: horizontal bars, columns, lines and a pie."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

from ..values import clip, pad, width

if TYPE_CHECKING:
    from .terminal import Terminal

#: told apart by pattern, because most colour schemes have one colour
FILLS = "█▒░▓#=+:"
POINTS = "■ox+*#%@"


@dataclass
class Chart:
    labels: list[str]
    values: list[float]
    format: Callable[[float], str]  #: a value in full
    tick: Callable[[float, float], str]  #: a value on the axis, given the distance between two
    index: int = -1  #: the selected value
    series: list[tuple[str, list[float]]] = field(default_factory=list)  #: the values split up

    @property
    def stacked(self) -> bool:
        """Parts can only be stacked when they are all positive."""
        return bool(self.series) and all(value >= 0 for _, values in self.series for value in values)


def merge(series: list[tuple[str, list[float]]], other: str) -> list[tuple[str, list[float]]]:
    """No more series than there are patterns: the smallest ones are added up."""
    if len(series) <= len(FILLS):
        return series
    large = sorted(range(len(series)), key=lambda i: -sum(map(abs, series[i][1])))[:len(FILLS) - 1]
    rest = [values for i, (_, values) in enumerate(series) if i not in large]
    return [series[i] for i in sorted(large)] + [(other, [sum(column) for column in zip(*rest)])]


def card_values(data: dict) -> tuple[list[str], list[float], bool]:
    """Names, values and whether it is a line, from the chart on a dashboard card.

    Odoo has points with ``label`` and ``value`` or, for a line, ``x`` and ``y``. Odoo 20 also
    has plain numbers with the names in ``labels``.
    """
    points = data["values"]
    if not isinstance(points[0], dict):
        return [str(label) for label in data.get("labels") or [""] * len(points)], [float(p or 0) for p in points], False
    return ([str(point.get("label") or point.get("x") or "") for point in points],
            [float(point.get("value", point.get("y")) or 0) for point in points], "y" in points[0])


def legend(term: "Terminal", y: int, chart: Chart, symbols: str) -> None:
    x = 1
    for (name, _), symbol in zip(chart.series, symbols):
        if x + 8 > term.size[1]:
            break
        x = term.put(y, x, symbol * 2, "bright") + 1
        x = term.put(y, x, clip(name, 20), "text") + 2


def parts(chart: Chart, number: int, size: float, sign: int = 1) -> list[tuple[str, int, int]]:
    """The stacked parts of a value as (pattern, begin, end); ``size`` is the length of all of them."""
    amounts = [max(0, values[number] * sign) for _, values in chart.series]
    whole = sum(amounts) or 1
    result, position = [], 0.0
    for amount, fill in zip(amounts, FILLS):
        begin, position = position, position + amount / whole * size
        if round(position) > round(begin):
            result.append((fill, round(begin), round(position)))
    return result


def bars(term: "Terminal", y: int, height: int, chart: Chart, top: int, main: list[bool]) -> None:
    """A horizontal bar per line from ``top``; ``main`` tells which lines are not a subdivision."""
    columns = term.size[1]
    first = min(max([width(label) for label in chart.labels] + [10]), columns // 3)
    numbers = [chart.format(value) for value in chart.values]
    space = max(5, columns - first - max([width(n) for n in numbers] + [5]) - 6)
    largest = max([abs(value) for value in chart.values] + [0]) or 1
    for number in range(top, min(top + height, len(chart.labels))):
        line, value = y + number - top, chart.values[number]
        halves = round(abs(value) / largest * space * 2)
        style = "bright" if main[number] else "dim"
        term.put(line, 1, pad(chart.labels[number], first), "cursor" if number == chart.index else "text")
        x = first + 2
        if chart.stacked and halves > 1:
            for fill, begin, end in parts(chart, number, halves // 2):
                term.put(line, x + begin, fill * (end - begin), style)
            x += halves // 2
        else:
            bar = ("█" if value >= 0 else "░") * (halves // 2) + ("▌" if halves % 2 and value >= 0 else "")
            x = term.put(line, x, bar or "▏", style)
        term.put(line, x + 1, numbers[number], "value")


def scale(values: list[float], lines: int) -> tuple[float, float, float]:
    """Lowest and highest value of the axis and a round distance between the marks."""
    low, high = min([0.0, *values]), max([0.0, *values])
    if low == high:
        high = 1.0
    rough = (high - low) / max(1, lines // 3)
    power = 10.0 ** math.floor(math.log10(rough))
    step = next(power * factor for factor in (1, 2, 2.5, 5, 10) if power * factor >= rough * 0.999)
    return math.floor(low / step + 1e-9) * step, math.ceil(high / step - 1e-9) * step, step


class Axes:
    """The frame of columns and lines. Line 0 is the axis at the bottom."""

    def __init__(self, term: "Terminal", y: int, height: int, chart: Chart, values: list[float]) -> None:
        self.term, self.chart = term, chart
        space = max(3, height - 2)
        # the same number of lines between all marks; of a few distances the one that fills the space best
        choices = [scale(values, lines) for lines in (space, space * 4 // 3, space * 2 // 3, space // 2)]
        counts = [round((high - low) / step) for low, high, step in choices]
        best = max(range(len(choices)), key=lambda i: space // counts[i] * counts[i])
        (self.low, self.high, step), count = choices[best], counts[best]
        self.lines = max(1, space // count) * count
        self.bottom = y + self.lines
        marks = [self.low + step * i for i in range(count + 1)]
        names = [chart.tick(0.0 if abs(mark) < step / 1000 else mark, step) for mark in marks]
        gutter = max(map(width, names)) + 2
        space = term.size[1] - gutter - 2
        count = len(chart.labels)
        self.slot = max(3, min(16, space // max(1, count)))
        shown = min(count, space // self.slot)
        first = max(0, min(count - shown, chart.index - shown // 2)) if chart.index >= 0 else count - shown
        self.range = range(first, first + shown)
        self.x = gutter + 1
        self.size = shown * self.slot
        for line in range(1, self.lines + 1):
            term.put(self.bottom - line, gutter, "│", "box")
        for mark, name in zip(marks, names):
            line = self.line(mark)
            term.put(self.bottom - line, 1, pad(name, gutter - 2, right=True), "dim")
            if line:
                term.put(self.bottom - line, gutter, "┤" + "·" * self.size, "dim")
        term.put(self.bottom, gutter, "└" + "─" * self.size, "box")
        if first:
            term.put(self.bottom, gutter, "«", "warn")
        if first + shown < count:
            term.put(self.bottom, self.x + self.size, "»", "warn")
        self._labels()

    def _labels(self) -> None:
        """The names below the axis; not all of them when they do not fit side by side."""
        longest = min(12, max([width(self.chart.labels[i]) for i in self.range] + [1]))
        every = 1 if self.slot > min(longest, 7) else math.ceil((longest + 1) / self.slot)
        room = every * self.slot - 1
        for number in self.range:
            x = self.x + (number - self.range.start) * self.slot
            chosen = number == self.chart.index
            if (number - self.range.start) % every == 0:
                text = clip(self.chart.labels[number], min(room, self.x + self.size - x))
                term_x = x + max(0, (self.slot - 1 - width(text)) // 2)
                self.term.put(self.bottom + 1, term_x, text, "cursor" if chosen else "text")
            if chosen:
                self.term.put(self.bottom, x + (self.slot - 1) // 2, "▲", "bright")

    def height(self, value: float) -> float:
        return (value - self.low) / (self.high - self.low) * self.lines

    def line(self, value: float) -> int:
        return round(self.height(value))

    def left(self, number: int) -> int:
        return self.x + (number - self.range.start) * self.slot


def columns(term: "Terminal", y: int, height: int, chart: Chart) -> None:
    """A column per value; parts are stacked, the negative ones below zero."""
    above = [sum(max(0, values[i]) for _, values in chart.series) for i in range(len(chart.values))]
    below = [sum(min(0, values[i]) for _, values in chart.series) for i in range(len(chart.values))]
    axes = Axes(term, y, height, chart, [*above, *below] if chart.series else chart.values)
    zero, size = axes.line(0), axes.slot - 1
    for number in axes.range:
        value, x = chart.values[number], axes.left(number)
        style = "bright" if number == chart.index else "text"
        halves = round((axes.height(value) - axes.height(0)) * 2)
        whole = abs(halves) // 2
        if chart.series:
            whole = max(1, axes.line(above[number]) - zero) if above[number] else 0
            for fill, begin, end in parts(chart, number, whole):
                for line in range(begin, end):
                    term.put(axes.bottom - zero - line - 1, x, fill * size, style)
            depth = max(1, zero - axes.line(below[number])) if below[number] else 0
            for fill, begin, end in parts(chart, number, depth, -1):
                for line in range(begin, end):
                    term.put(axes.bottom - zero + line, x, fill * size, style)
        elif value >= 0:
            for line in range(whole):
                term.put(axes.bottom - zero - line - 1, x, "█" * size, style)
            if halves % 2 or value and not whole:
                term.put(axes.bottom - zero - whole - 1, x, "▄" * size, style)
                whole += 1
        else:
            for line in range(max(1, whole)):
                term.put(axes.bottom - zero + line, x, "░" * size, style)
        text = chart.format(value)
        if value > 0 and not below[number] and width(text) <= size and zero + whole < axes.lines:
            term.put(axes.bottom - zero - whole - 1, x + (size - width(text)) // 2, text, "value")


def lines(term: "Terminal", y: int, height: int, chart: Chart) -> None:
    series = chart.series or [("", chart.values)]
    axes = Axes(term, y, height, chart, [value for _, values in series for value in values])
    middle, half = (axes.slot - 1) // 2, axes.slot // 2
    for (_, values), point in reversed(list(zip(series, POINTS))):
        places = [(number, axes.left(number) + middle, axes.bottom - axes.line(values[number])) for number in axes.range]
        for (_, x, here), (_, following, there) in zip(places, places[1:]):
            turn = x + half
            term.put(here, x + 1, "─" * (turn - x - 1), "text")
            term.put(there, turn + 1, "─" * (following - turn - 1), "text")
            if here == there:
                term.put(here, turn, "─", "text")
                continue
            up = there < here
            for line in range(min(here, there) + 1, max(here, there)):
                term.put(line, turn, "│", "text")
            term.put(here, turn, "┘" if up else "┐", "text")
            term.put(there, turn, "┌" if up else "└", "text")
        for number, x, line in places:
            term.put(line, x, point, "cursor" if number == chart.index else "bright")


def pie(term: "Terminal", y: int, height: int, chart: Chart) -> None:
    """A round pie with the shares next to it. Only for values that are not negative."""
    total = sum(chart.values) or 1
    large = sorted((i for i, value in enumerate(chart.values) if value > 0), key=lambda i: -chart.values[i])
    fills = dict(zip(large[:len(FILLS) - 1] if len(large) > len(FILLS) else large, FILLS))
    bounds, position = [], 0.0
    for number, value in enumerate(chart.values):
        position += value / total
        bounds.append((position, number))
    radius = max(2.0, min((height - 1) / 2, (term.size[1] - 40) / 4))
    middle = 2 + 2 * radius
    if sum(chart.values):
        for row in range(int(2 * radius) + 1):
            for column in range(int(4 * radius) + 1):
                # a character is about twice as high as it is wide
                across, down = column / 2 - radius, row - radius
                if math.hypot(across, down) > radius + 0.2:
                    continue
                turn = (math.atan2(across, -down) / math.tau) % 1
                number = next((n for bound, n in bounds if turn < bound), large[-1])
                term.put(y + row, int(middle - 2 * radius) + column, fills.get(number, FILLS[-1]),
                         "bright" if number == chart.index else "dim")
    x = int(middle + 2 * radius) + 4
    room = term.size[1] - x - 1
    numbers = [chart.format(value) for value in chart.values]
    number_width = max([width(n) for n in numbers] + [1])
    label_width = max(6, min(max([width(label) for label in chart.labels] + [6]), room - number_width - 13))
    top = max(0, min(len(chart.labels) - height, chart.index - height // 2))
    for number in range(top, min(top + height, len(chart.labels))):
        line = y + number - top
        term.put(line, x, (fills.get(number, FILLS[-1]) if chart.values[number] else " ") * 2, "bright")
        term.put(line, x + 3, f"{pad(chart.labels[number], label_width)}  {pad(numbers[number], number_width, right=True)}"
                              f"  {chart.values[number] / total:>5.0%}", "cursor" if number == chart.index else "text")
