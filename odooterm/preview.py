"""Fits the text of a printed page to the screen by leaving out empty space between the columns."""

from __future__ import annotations

import re

_CELL = re.compile(r"\S+(?: \S+)*")
_AMOUNT = re.compile(r"\W*[\d.,\s]*\d(?: ?(?:%|\W|\w{1,3}|\w+\(\w\)))?")  #: 1.500,00  $ 25  15%  2,00 Unit(s)


def _cells(line: str) -> list[tuple[int, int]]:
    return [match.span() for match in _CELL.finditer(line)]


class _Block:
    """Consecutive lines, with the right edges of what stands in the second and later columns."""

    def __init__(self, lines: list[str], numbers: list[int]) -> None:
        self.numbers = numbers
        rows = [(lines[number], _cells(lines[number])) for number in numbers]
        cells = [(end, line[start:end]) for line, row in rows for start, end in row[1:]]
        #: per edge whether it belongs to an amount; a page number, date or address says nothing about columns
        self.edges = {end: bool(_AMOUNT.fullmatch(text)) for end, text in cells
                      if _AMOUNT.fullmatch(text) or not re.search(r"\d", text)}
        self.columns = max(len(row) for _, row in rows) - 1

    def same_table(self, other: "_Block") -> bool:
        """Numbers and their headings are aligned to the right, so parts of a table share right edges."""
        shared = {a: self.edges[a] or other.edges[b] for a in self.edges for b in other.edges if abs(a - b) <= 1}
        return len(shared) > 1 or min(self.columns, other.columns) == 1 and any(shared.values())

    def add(self, other: "_Block") -> None:
        self.numbers += other.numbers
        self.edges.update(other.edges)
        self.columns = max(self.columns, other.columns)


def _sections(lines: list[str]) -> list[list[int]]:
    """Line numbers that belong together: a table with its heading, or a separate block."""
    groups: list[list[int]] = []
    for number, line in enumerate(lines):
        if not line.strip():
            continue
        if groups and groups[-1][-1] == number - 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    blocks: list[_Block] = []
    for group in groups:
        block = _Block(lines, group)
        if blocks and blocks[-1].same_table(block):
            blocks[-1].add(block)
        else:
            blocks.append(block)
    return [block.numbers for block in blocks]


def _squeeze(lines: list[str], room: int) -> list[str]:
    """Narrow one section. Only positions that are empty in every line with columns disappear."""
    longest = max(map(len, lines))
    if longest <= room:
        return lines
    rows = [_cells(line) for line in lines]
    used = {position for row in rows if len(row) > 1 for start, end in row for position in range(start, end)}
    if not used:  # a block on the right, such as an address
        shift = min(longest - room, min(row[0][0] for line, row in zip(lines, rows) if len(line) > room))
        return [line[shift:] if row[0][0] >= shift else line for line, row in zip(lines, rows)]
    gaps, start = [], None
    for position in range(max(used) + 1):
        if position in used:
            if start is not None:
                gaps.append([start, position - start])
            start = None
        elif start is None:
            start = position
    drop: set[int] = set()
    for _ in range(max(used) + 1 - room):
        gap = max(gaps, key=lambda item: item[1], default=None)
        if gap is None or gap[1] <= 1:
            break
        gap[1] -= 1
        drop.add(gap[0] + gap[1])
    result = []
    for line, row in zip(lines, rows):
        if len(row) > 1:
            result.append("".join(char for position, char in enumerate(line) if position not in drop))
        else:  # text of a single column may run on over the gaps
            begin = row[0][0]
            result.append(" " * (begin - sum(1 for position in drop if position < begin)) + line[begin:])
    return result


def fit(lines: list[str], room: int) -> list[str]:
    """The same lines, no wider than ``room`` as far as that is possible without losing text."""
    if max(map(len, lines), default=0) <= room:
        return lines
    result = list(lines)
    for section in _sections(lines):
        for number, line in zip(section, _squeeze([lines[number] for number in section], room)):
            result[number] = line
    return result
