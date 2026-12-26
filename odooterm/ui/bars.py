"""A bar that shows how a number is divided, such as late, today and planned."""

from __future__ import annotations

#: how the parts look, by the name of their colour in Odoo; readable without colours too
BARS = {"danger": ("█", "danger"), "warning": ("▓", "warn"), "success": ("▒", "good"), "success-done": ("▒", "good"),
        "muted": ("░", "dim")}


def draw_bar(term, y: int, x: int, size: int, counts: dict[str, int], colors: dict[str, str], total: int) -> None:
    """Draw the counts with their numbers; ``total`` may be more than their sum."""
    parts = [(number, *BARS.get(colors[value], BARS["muted"])) for value, number in counts.items() if number and value in colors]
    rest = total - sum(number for number, *_ in parts)
    parts += [(rest, *BARS["muted"])] if rest > 0 else []
    used = seen = 0
    for number, char, style in parts:
        seen += number
        end = size if seen == total else max(used + 1, round(size * seen / max(1, total)))
        label = str(number) if char != BARS["muted"][0] and end - used >= len(str(number)) else ""
        term.put(y, x + used, label.center(end - used, char), style, size - used)
        used = end
