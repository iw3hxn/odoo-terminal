"""The search panel next to a list: browse by category, or tick the values to see."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .. import expr
from ..arch import PanelField
from ..i18n import tr
from ..record import _strip_context
from ..values import clean, pad

if TYPE_CHECKING:
    from .search import SearchState

SIDE = 29  #: width of the panel, with the line next to it
WIDE = 120  #: from this width on the panel is always visible


@dataclass
class Value:
    id: Any  #: ``False`` for all values together
    label: str
    count: int | None = None
    parent: Any = False
    children: list["Value"] = field(default_factory=list)
    group: tuple[Any, str] | None = None


@dataclass
class Section:
    info: PanelField
    values: dict[Any, Value] = field(default_factory=dict)
    tree: bool = False  #: the values have parents; a parent includes everything below it
    error: str = ""


@dataclass
class Line:
    section: Section
    value: Value | None = None  #: ``None`` for a heading
    label: str = ""
    level: int = 0


class Panel:
    """Choices are made in ``chosen`` and only count after ``apply``."""

    def __init__(self, state: "SearchState") -> None:
        self.state = state
        self.sections = [Section(info) for info in state.search.panel]
        self.chosen: dict[str, set] = {}
        self.open: set[tuple[str, Any]] = set()
        self.touched = False
        self.index = self.top = 0
        self.key = ""

    def load(self, force: bool = False) -> None:
        """Fetch the values, if the search has changed since the last time."""
        state = self.state
        active = {facet.name: facet for facet in state.facets if facet.group.startswith("panel:")}
        base = state.domain(panel=False)
        key = json.dumps([base, [[facet.name, facet.domain] for facet in active.values()]], default=str)
        if key == self.key and not force:
            return

        def domain(multi: bool, without: PanelField) -> list:
            return expr.join(*(active[info.name].domain for info in state.search.panel
                               if info.name in active and info.multi == multi and info is not without))
        names = {**state.names(), **{info.name: next(iter(active[info.name].values), False) if info.name in active else False
                                     for info in state.search.panel if not info.multi}}
        found = []
        for section in self.sections:
            info = section.info
            options = {"search_domain": base, "category_domain": domain(False, info), "filter_domain": domain(True, info),
                       "enable_counters": info.counters, "expand": info.expand, "limit": info.limit,
                       "context": _strip_context(state.context)}
            if info.multi:
                options.update(comodel_domain=expr.domain(info.domain, names), group_by=info.group_by or False)
            else:
                options["hierarchize"] = info.hierarchize
            method = "search_panel_select_multi_range" if info.multi else "search_panel_select_range"
            found.append(self._section(info, state.app.session.call(state.model, method, info.name, **options)))
        self.sections, self.key, self.touched = found, key, False
        self.chosen = {section.info.name: set(active[section.info.name].values) if section.info.name in active else set()
                       for section in found}
        for section in found:  # show where the chosen category is
            for chosen in self.chosen[section.info.name]:
                while chosen in section.values and section.values[chosen].parent:
                    chosen = section.values[chosen].parent
                    self.open.add((section.info.name, chosen))

    @staticmethod
    def _section(info: PanelField, answer: dict) -> Section:
        parent = answer.get("parent_field")
        section = Section(info, tree=bool(parent), error=clean(answer.get("error_msg") or ""))
        for row in answer.get("values") or []:
            group = (row["group_id"], clean(row["group_name"])) if "group_id" in row else None
            section.values[row["id"]] = Value(row["id"], clean(row["display_name"]), row.get("__count"),
                                              row.get(parent) or False if parent else False, group=group)
        for value in section.values.values():
            if value.parent in section.values and value.parent is not False:
                section.values[value.parent].children.append(value)
            else:
                value.parent = False
        return section

    def lines(self) -> list[Line]:
        lines: list[Line] = []

        def add(section: Section, values: list[Value], level: int) -> None:
            for value in values:
                lines.append(Line(section, value, value.label, level))
                if (section.info.name, value.id) in self.open:
                    add(section, value.children, level + 1)
        for section in self.sections:
            if not section.values and not section.error:
                continue
            if lines:
                lines.append(Line(section))
            lines.append(Line(section, label=section.info.label))
            if section.error:
                lines.append(Line(section, label=section.error, level=1))
            if not section.info.multi:
                lines.append(Line(section, Value(False, tr("Alles")), tr("Alles")))
            roots = [value for value in section.values.values() if value.parent is False]
            for group in dict.fromkeys(value.group for value in roots):
                if group:
                    lines.append(Line(section, label=group[1], level=1))
                add(section, [value for value in roots if value.group == group], 1 if group else 0)
        return lines

    def _marked(self, line: Line) -> bool:
        chosen = self.chosen.get(line.section.info.name) or set()
        return line.value.id in chosen if line.value.id is not False else not chosen

    def draw(self, term, top: int, height: int, focused: bool) -> None:
        lines, size = self.lines(), term.size[1]
        self._stay(lines)
        self.top = max(0, min(max(self.index - height + 1, self.top), self.index))
        if self.index == 1 and self.top == 1:
            self.top = 0
        for y, line in enumerate(lines[self.top:self.top + height], top):
            if line.value is None:
                term.put(y, 1 + line.level * 2, line.label, "dim" if line.level else "head", size - 2 - line.level * 2)
                continue
            marked = self._marked(line)
            sign = ("[X] " if marked else "[ ] ") if line.section.info.multi else "(*) " if marked else "( ) "
            fold = "" if not line.value.children else \
                "- " if (line.section.info.name, line.value.id) in self.open else "+ "
            count = "" if line.value.count is None else f" {line.value.count}"
            text = pad("  " * line.level + sign + fold + line.label, size - 2 - len(count)) + count
            here = focused and self.top + y - top == self.index
            term.put(y, 1, text, "cursor" if here else "bright" if marked else "text")
        if not lines:
            term.put(top, 1, tr("Niets gevonden."), "dim")

    def _stay(self, lines: list[Line]) -> None:
        """Keep the cursor on a line that can be chosen."""
        self.index = max(0, min(self.index, len(lines) - 1))
        choices = [i for i, line in enumerate(lines) if line.value]
        if choices and self.index not in choices:
            self.index = next((i for i in choices if i > self.index), choices[-1])

    def handle(self, key: str, page: int) -> str | None:
        """Returns "apply", "back", "other" for a key that means nothing here, or ``None``."""
        lines = self.lines()
        self._stay(lines)
        line = lines[self.index] if lines and lines[self.index].value else None
        steps = {"UP": -1, "BTAB": -1, "DOWN": 1, "TAB": 1, "PGUP": -page, "PGDN": page, "HOME": -len(lines), "END": len(lines)}
        if key in steps:
            choices = [i for i, other in enumerate(lines) if other.value]
            if choices:
                self.index = choices[max(0, min(len(choices) - 1, choices.index(self.index) + steps[key]))]
        elif key in ("ESC", "F12") or key.lower() == "p":
            self.key = ""  # forget what was ticked
            return "back"
        elif key == "ENTER":
            if line and not self.touched:
                self._toggle(line)
            return "apply"
        elif line is None:
            return "other"
        elif key == " ":
            self._toggle(line)
        elif key in ("RIGHT", "+", "LEFT", "-"):
            place = (line.section.info.name, line.value.id)
            if key in ("RIGHT", "+"):
                if line.value.children:
                    self.open.add(place)
            elif place in self.open:
                self.open.discard(place)
            elif line.value.parent:  # to the parent
                self.index = next(i for i, other in enumerate(lines) if other.section is line.section
                                  and other.value and other.value.id == line.value.parent)
        else:
            return "other"
        return None

    def _toggle(self, line: Line) -> None:
        self.touched = True
        chosen, value = self.chosen[line.section.info.name], line.value.id
        if line.section.info.multi:
            chosen ^= {value}
        else:
            self.chosen[line.section.info.name] = set() if value is False else {value}

    def apply(self) -> bool:
        """Put the choices in the search; ``True`` if something has changed."""
        from .search import Facet
        old = [facet for facet in self.state.facets if facet.group.startswith("panel:")]
        new = []
        for section in self.sections:
            info = section.info
            values = [value for key, value in section.values.items() if key in self.chosen[info.name]]
            if not values:
                continue
            if info.multi:
                groups: dict = {}
                for value in values:
                    groups.setdefault(value.group, []).append(value.id)
                domain = expr.join(*([[info.name, "in", ids]] for ids in groups.values()))
            else:
                domain = [[info.name, "child_of" if section.tree and info.type == "many2one" else "=", values[0].id]]
            new.append(Facet(f"{info.label}: {' / '.join(value.label for value in values)}", domain, f"panel:{info.name}",
                             info.name, values=[value.id for value in values]))
        self.state.facets = [facet for facet in self.state.facets if facet not in old] + new
        return [(facet.name, facet.domain) for facet in old] != [(facet.name, facet.domain) for facet in new]

    def choose(self, defaults: dict[str, Any]) -> None:
        """The choices an action starts with."""
        self.load()
        for section in self.sections:
            given = defaults.get(section.info.name)
            wanted = given if isinstance(given, (list, tuple)) else [given]
            if found := [value for value in wanted if value and value in section.values]:
                self.chosen[section.info.name] = set(found if section.info.multi else found[:1])
        self.apply()
