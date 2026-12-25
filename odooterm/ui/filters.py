"""The search window: filters, groupings and favourites side by side, like in the browser."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .. import arch
from ..i18n import Text, tr
from ..values import clean, pad
from .dialogs import Dialog
from .terminal import LineEdit

if TYPE_CHECKING:
    from .search import SearchState

FILTERS, GROUPS, FAVORITES = range(3)
MARKS = ("filter", "period", "drop", "group", "ungroup", "favorite")  #: lines with a check box
UNFOLD = ("date", "group_date")


@dataclass
class Line:
    kind: str  #: "" is an empty line
    label: str = ""
    item: Any = None
    choice: str = ""  #: period or interval
    marked: bool = False
    indent: int = 0


class SearchDialog(Dialog):
    """Type to search, or choose without typing: space marks, Enter applies everything that is marked.

    The choices are made in a copy of the search; the result is what is left to do after
    copying it back, or ``None`` when the user goes back.
    """

    title = Text("Zoeken en filteren")

    def __init__(self, state: "SearchState", column: int = FILTERS, groups: bool = True) -> None:
        super().__init__()
        self.state = state
        self.edit = LineEdit()
        self.sections = [FILTERS, GROUPS, FAVORITES] if groups else [FILTERS, FAVORITES]
        self.column = column
        self.index = {section: 0 for section in self.sections}
        self.top = {section: 0 for section in self.sections}
        self.touched = False
        self.room = 10
        self.unfolded = {id(item) for item in state.search.filters if item.date and state.active(item)}
        self.unfolded |= {id(item) for item in state.search.groups if state.is_date(item.group_by) and any(
            state.has_group(item.group_by, size) for size, _ in state.intervals())}

    @property
    def hint(self) -> str:
        line = self.current()
        if line and line.kind == "favorite":
            return tr("Spatie=Markeren  Enter=Toepassen  Del=Verwijderen  ←→=Kolom  Esc=Terug")
        return tr("Typ=Zoeken  Spatie=Markeren  Enter=Toepassen  ←→=Kolom  Esc=Terug")

    def lines(self, section: int) -> list[Line]:
        return {FILTERS: self._filters, GROUPS: self._groups, FAVORITES: self._favorites}[section]()

    def _filters(self) -> list[Line]:
        state = self.state
        visible = [item for item in state.search.filters if state.shown(item)]
        names = {item.name for item in visible}
        lines = [Line("drop", facet.label, facet, marked=True) for facet in state.facets
                 if facet.name not in names and not facet.name.startswith("favorite:")]
        group = None
        for item in visible:
            if group is not None and group != item.group or group is None and lines:
                lines.append(Line(""))
            group = item.group
            if not item.date:
                lines.append(Line("filter", item.label, item, marked=state.active(item)))
                continue
            lines.append(Line("date", item.label, item, marked=state.active(item)))
            if id(item) in self.unfolded:
                chosen = state.chosen_periods(item)
                options = state.periods(item)
                lines += [Line("period", label, item, key, key in chosen, 1) if key else Line("") for key, label in options]
                lines += [Line("period", label, item, key, True, 1) for key, label in state.own_periods(item)]
                lines.append(Line("range", tr("Van ... tot en met ..."), item, indent=1))
        if lines:
            lines.append(Line(""))
        lines.append(Line("custom", tr("Eigen filter...")))
        if state.facets or state.group_by:
            lines.append(Line("clear", tr("Alles wissen")))
        return lines

    def _groups(self) -> list[Line]:
        state = self.state
        visible = [item for item in state.search.groups if state.shown(item)]
        known = {(name, size) for item in visible for name in item.group_by.split(",")
                 for size in ([key for key, _ in state.intervals()] if state.is_date(item.group_by) else [""])}
        lines = [Line("ungroup", state.group_label(group), group, marked=True) for group in state.group_by
                 if state.split_group(group) not in known]
        last = None
        for item in visible:
            if last is not None and last != item.group or last is None and lines:
                lines.append(Line(""))
            last = item.group
            if not state.is_date(item.group_by):
                lines.append(Line("group", item.label, item, marked=state.has_group(item.group_by)))
                continue
            sizes = [(size, label, state.has_group(item.group_by, size)) for size, label in state.intervals()]
            lines.append(Line("group_date", item.label, item, marked=any(marked for *_, marked in sizes)))
            if id(item) in self.unfolded:
                lines += [Line("interval", label, item, size, marked, 1) for size, label, marked in sizes]
        if lines:
            lines.append(Line(""))
        lines.append(Line("other_group", tr("Ander veld...")))
        return lines

    def _favorites(self) -> list[Line]:
        state = self.state
        lines = [Line("favorite", favorite["name"], favorite, marked=state.uses(favorite)) for favorite in state.favorites]
        if lines:
            lines.append(Line(""))
        lines.append(Line("save", tr("Huidige bewaren...")))
        return lines

    def _fields(self) -> list[tuple[arch.SearchField, str]]:
        """The fields to search in for the typed text."""
        text = self.edit.text.strip()
        fields = self.state.search.fields or [arch.SearchField("display_name", tr("Naam"), {"type": "char"})]
        return [(field, f"{clean(field.label)}: {text}") for field in fields]

    def current(self) -> Line | None:
        if self.edit.text.strip():
            return None
        lines = self.lines(self.column)
        return lines[self.index[self.column]] if self.index[self.column] < len(lines) else None

    def _label(self, line: Line, size: int) -> str:
        text = clean(line.label)
        if line.kind in UNFOLD:
            return pad(("[X] " if line.marked else "    ") + text, size - 2) + (" ▲" if id(line.item) in self.unfolded else " ▼")
        mark = "" if not line.kind else ("[X] " if line.marked else "[ ] ") if line.kind in MARKS or line.kind == "interval" else "    "
        return pad("  " * line.indent + mark + text, size)

    def draw(self, term):
        rows, columns = term.size
        lines = {section: self.lines(section) for section in self.sections}
        longest = max(map(len, lines.values()))
        y, x, height, size = self.frame(term, min(max(longest + 3, 12), rows - 4), min(110, columns - 4))
        start = term.put(y, x, tr("Zoek:"), "text") + 1
        self.edit.draw(term, y, start, x + size - start)
        self.room = height - 3
        if self.edit.text.strip():
            fields = self._fields()
            self.index[self.column] = max(0, min(self.index[self.column], len(fields) - 1))
            top = max(0, self.index[self.column] - self.room)
            for row, (_, label) in enumerate(fields[top:top + self.room + 1]):
                term.put(y + 2 + row, x, pad(label, size), "cursor" if top + row == self.index[self.column] else "text", size)
            return
        titles = {FILTERS: tr("Filters"), GROUPS: tr("Groeperen op"), FAVORITES: tr("Favorieten")}
        wide = size >= 70
        shown = self.sections if wide else [self.column]
        part = (size - 3 * (len(shown) - 1)) // len(shown)
        if not wide:
            place = x
            for section in self.sections:
                place = term.put(y + 1, place, f" {titles[section]} ", "cursor" if section == self.column else "dim") + 1
        for number, section in enumerate(shown):
            left = x + number * (part + 3)
            if wide:
                term.put(y + 1, left, pad(titles[section], part), "title" if section == self.column else "dim")
            if number:
                for row in range(height - 1):
                    term.put(y + 1 + row, left - 2, "│", "box")
            self._draw_section(term, y + 2, left, part, section, lines[section])

    def _draw_section(self, term, y: int, x: int, size: int, section: int, lines: list[Line]) -> None:
        index = self.index[section] = max(0, min(self.index[section], len(lines) - 1))
        room = self.room + 1
        top = self.top[section] = max(0, min(max(index - room + 1, self.top[section]), index))
        for row, line in enumerate(lines[top:top + room]):
            here = section == self.column and top + row == index
            term.put(y + row, x, self._label(line, size), "cursor" if here else "bright" if line.marked else "text", size)
        if top:
            term.put(y - 1, x + size - 1, "▲", "warn")
        if top + room < len(lines):
            term.put(y + room - 1, x + size - 1, "▼", "warn")

    def _move(self, step: int) -> None:
        if self.edit.text.strip():
            self.index[self.column] = (self.index[self.column] + step) % len(self._fields())
            return
        lines = self.lines(self.column)
        index = self.index[self.column]
        for _ in lines:
            index = (index + step) % len(lines)
            if lines[index].kind:
                break
        self.index[self.column] = index

    def handle(self, key):
        typing = bool(self.edit.text)
        if key in ("DOWN", "TAB", "UP", "BTAB"):
            self._move(1 if key in ("DOWN", "TAB") else -1)
        elif key in ("PGUP", "PGDN"):
            last = len(self._fields() if typing else self.lines(self.column)) - 1
            self.index[self.column] = max(0, min(last, self.index[self.column] + (self.room if key == "PGDN" else -self.room)))
            if not typing and not self.current().kind:
                self._move(1)
        elif key in ("LEFT", "RIGHT") and not typing:
            place = self.sections.index(self.column) + (1 if key == "RIGHT" else -1)
            self.column = self.sections[place % len(self.sections)]
        elif key == "F8" and GROUPS in self.sections and not typing:
            self.column = GROUPS
        elif key == "ENTER":
            self._enter()
        elif key == " " and not typing:
            line = self.current()
            if line and line.kind in UNFOLD:
                self.unfolded ^= {id(line.item)}
            elif line and line.kind in (*MARKS, "interval"):
                self._toggle(line)
        elif key == "DEL" and not typing:
            line = self.current()
            if line and line.kind == "favorite":
                self.finish(("delete", line.item))
        elif key in ("ESC", "F12", "F3", "F7"):
            self.finish(None)
        elif self.edit.handle(key):
            self.index[self.column] = 0

    def _toggle(self, line: Line) -> None:
        self.touched = True
        state = self.state
        if line.kind == "filter":
            state.toggle(line.item)
        elif line.kind == "period":
            state.toggle_period(line.item, line.choice)
        elif line.kind == "drop":
            state.facets.remove(line.item)
        elif line.kind == "group":
            state.toggle_group(line.item.group_by)
        elif line.kind == "interval":
            state.toggle_group(line.item.group_by, line.choice)
        elif line.kind == "ungroup":
            state.group_by.remove(line.item)
        elif line.kind == "favorite":
            state.toggle_favorite(line.item)

    def _enter(self) -> None:
        if self.edit.text.strip():
            self.finish(("field", self._fields()[self.index[self.column]][0], self.edit.text.strip()))
            return
        line = self.current()
        if line is None or not line.kind:
            return
        if line.kind in ("custom", "range", "other_group", "save", "clear"):
            self.finish((line.kind, line.item))
        elif self.touched:
            self.finish(("apply",))
        elif line.kind in UNFOLD:
            self.unfolded ^= {id(line.item)}
        else:
            self._toggle(line)
            self.finish(("apply",))
