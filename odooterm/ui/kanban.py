"""Kanban: a column per stage, with cards that can be moved to another column."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .. import arch, expr
from ..i18n import Text, tr
from ..record import Record
from ..rpc import OdooError
from ..values import X2MANY, clean, clip, pad, width, wrap
from .bars import draw_bar
from .list import GROUP_LIMIT, ListScreen, Row, decoration, row_names

WIZARDS = ("project.task.type", "project.project.stage")  #: these ask what to do with the cards of a deleted column
MOVABLE = ("char", "boolean", "integer", "selection", "many2one")  #: the same types as in the browser
NARROW, SMALL, LARGE = 4, 19, 40  #: width of a folded column, and the limits of the others, with their border


@dataclass
class Lane:
    """A column of the board."""

    key: str
    value: Any  #: value of the field for the cards in this column
    label: str
    data: dict
    domain: list
    count: int
    folded: bool = False
    rows: list[Row] | None = None  #: ``None`` until the column has been on the screen
    index: int = 0
    top: int = 0
    parts: dict[str, int] = field(default_factory=dict)  #: number of cards per value of the bar


@dataclass
class Card:
    title: list[str]
    lines: list[list[tuple[str, str]]] = field(default_factory=list)  #: per line the (text, style) parts

    @property
    def height(self) -> int:
        return len(self.title) + len(self.lines)


class KanbanScreen(ListScreen):
    board = True
    help = Text("←→ kiest een kolom en ↑↓ een kaart, Enter opent de kaart. < en > verplaatsen de kaart naar de "
                "kolom ernaast, M naar een kolom die u kiest. Spatie markeert kaarten: dan verplaatst u ze samen, "
                "en gelden de opdrachten van F9 voor allemaal. - klapt een kolom in, + of Enter weer uit. C maakt, wijzigt, "
                "verplaatst of verwijdert een kolom.\n"
                "/ of F7 zoekt en filtert, F8 kiest het veld voor de kolommen, K wat er op de kaarten staat. "
                "^P en ^V verplaatsen de kaart binnen de kolom, F6 maakt iets nieuws in deze kolom. L toont dezelfde gegevens als lijst, R ververst vanzelf.")

    def __init__(self, app, action: dict, **options) -> None:
        super().__init__(app, action, **options)
        progress = self.root.find("progressbar")
        name = progress.get("sum_field") if progress is not None else None
        self.ordered: dict[str, bool] = {}  #: per model of the columns whether it has an order
        self.sum_field = name if name in self.metas else None
        #: the field that divides the bar above a column, and a colour for each of its values
        self.bar_field = progress.get("field") if progress is not None and progress.get("field") in self.metas else None
        self.bar_colors: dict[str, str] = json.loads(progress.get("colors") or "{}") if self.bar_field else {}
        if not self.handle_field and "sequence" in self.metas:
            self.handle_field = "sequence"
        if self.handle_field and self.handle_field not in self.fields:
            self.fields[self.handle_field] = self._field_info(self.handle_field)
        self.lanes: list[Lane] = []
        self.lane = 0
        self.folds: dict[str, bool] = {}  #: columns the user folded or unfolded
        self.shape: list[tuple[int, int, int]] = []  #: (column, position, width) of what is on the screen
        self.heads = 3  #: lines above the cards

    @property
    def group(self) -> str:
        """The field that makes the columns."""
        chosen = self.search.group_by or (self.root.get("default_group_by") or "").split(",")
        return self.search.group_spec(chosen[0]) if chosen[0].split(":")[0].split(".")[0] in self.metas else ""

    @property
    def can_move(self) -> bool:
        meta = self.metas.get(self.group, {})
        return meta.get("type") in MOVABLE and not meta.get("readonly") and self.root.flag("records_draggable", True)

    @property
    def can_order(self) -> bool:
        return bool(self.handle_field) and self.root.flag("records_draggable", True) \
            and (not self.orders or self.handle_field in dict(self.orders))

    def _field_info(self, name: str) -> arch.FieldInfo:
        """For a field that is not in the view."""
        node = arch.parse("<field/>")
        node.attrs = {"name": name}
        return arch.field_info(node, self.metas[name])

    def _aggregates(self) -> list[str]:
        return [f"{self.sum_field}:sum"] if self.sum_field else []

    def reload(self) -> None:
        """Fetch the columns, and the cards of those that were shown before; the cursor stays on the same card."""
        old = {lane.key: lane for lane in self.lanes}
        here = self.lanes[self.lane].key if self.lanes else None
        self._leave()
        group = self.group
        domain, lanes = self.search.domain(), []
        for data in self.session.group(self.model, domain, [group], [*self._aggregates(), "__count"],
                                       context={**self.context, **self.call_context, "read_group_expand": True,
                                                # the browser sends this too: then a project shows its empty stages
                                                **({"project_kanban": True} if self.model == "project.task" else {})}):
            value = data.get(group)
            label = self._group_label(group.split(":")[0], value)
            key = str(value[0] if isinstance(value, (list, tuple)) else value)
            lane = Lane(key, value, label, data, expr.join(domain, data.get("__extra_domain") or []),
                        data.get("__count", 0), self.folds.get(key, bool(data.get("__fold"))))
            before = old.get(key)
            if before and before.rows is not None:
                chosen = before.rows[before.index].data.get("id") if before.index < len(before.rows) else None
                self._fill(lane, max(GROUP_LIMIT, len(before.rows)))
                lane.index = self._place(lane, chosen, before.index)
                lane.top = before.top
            lanes.append(lane)
        if self.bar_field:
            bars = self.session.call(self.model, "read_progress_bar", domain, group,
                                     {"field": self.bar_field, "colors": self.bar_colors}, context=self.call_context)
            for lane in lanes:
                lane.parts = bars.get(lane.key) or {}
        self.lanes, self.loaded = lanes, True
        self.total = sum(lane.count for lane in lanes)
        first = next((i for i, lane in enumerate(lanes) if not lane.folded), 0)
        self._enter_lane(next((i for i, lane in enumerate(lanes) if lane.key == here), first))

    def fetch(self) -> None:
        if self.side:
            self.panel.load(force=True)
        self.reload()

    def _fill(self, lane: Lane, limit: int = GROUP_LIMIT) -> None:
        """Fetch the first cards of a column, or the next ones."""
        rows = [row for row in lane.rows or [] if row.kind == "record"]
        found = self._read(lane.domain, len(rows), limit)
        rows += [Row("record", record) for record in found["records"]]
        lane.count = found["length"]
        if found["records"] and len(rows) < lane.count:
            rows.append(Row("more", count=lane.count - len(rows)))
        lane.rows = rows

    @staticmethod
    def _place(lane: Lane, record_id: int | None, otherwise: int = 0) -> int:
        rows = lane.rows or []
        found = next((i for i, row in enumerate(rows) if record_id and row.data.get("id") == record_id), otherwise)
        return max(0, min(found, len(rows) - 1))

    def _leave(self) -> None:
        if self.lanes:
            self.lanes[self.lane].index = self.index

    def _enter_lane(self, number: int) -> None:
        """Make a column the current one; ``rows`` and ``index`` are always those of the current column."""
        self.lane = number
        lane = self.lanes[number] if self.lanes else None
        if lane and lane.rows is None and not lane.folded:
            self._fill(lane)
        self.rows = lane.rows or [] if lane and not lane.folded else []
        self.index = lane.index if lane else 0

    def _to_lane(self, number: int) -> None:
        self._leave()
        self._enter_lane(max(0, min(len(self.lanes) - 1, number)))

    def _fold(self, folded: bool) -> None:
        lane = self.lanes[self.lane]
        self._leave()
        lane.folded = self.folds[lane.key] = folded
        self._enter_lane(self.lane)

    # Drawing

    def _fit(self, left: int, columns: int) -> list[tuple[int, int, int]]:
        """The columns that fit from ``left`` on, as (column, position, width)."""
        chosen, used = [], 0
        for number in range(left, len(self.lanes)):
            size = NARROW if self.lanes[number].folded else SMALL
            if chosen and used + size > columns - 1:
                break
            chosen.append(number)
            used += size
        folded = sum(self.lanes[number].folded for number in chosen)
        size = min(LARGE, (columns - 1 - folded * NARROW) // max(1, len(chosen) - folded))
        result, x = [], 0
        for number in chosen:
            result.append((number, x, NARROW if self.lanes[number].folded else size))
            x += result[-1][2]
        return result

    def prepare(self, height):
        if self.side:
            self.panel.load()
        if not self.loaded:
            self.reload()
        self.heads = 2 + bool(self.sum_field) + bool(self.bar_field)
        self.page = max(1, height - self.heads - 2)
        columns = self.app.term.size[1] - self.side
        self.left = min(self.left, self.lane)
        while self.left < self.lane and self.lane not in [number for number, *_ in self._fit(self.left, columns)]:
            self.left += 1
        while self.left and self._fit(self.left - 1, columns)[-1][0] == len(self.lanes) - 1:
            self.left -= 1
        self.shape = self._fit(self.left, columns) if self.lanes else []
        for number, *_ in self.shape:
            if self.lanes[number].rows is None and not self.lanes[number].folded:
                self._fill(self.lanes[number])

    def _card(self, row: Row, size: int) -> Card:
        """The text on a card: the name, and below it what is filled in."""
        if row.kind == "more":
            return Card(wrap(tr("... nog {count} regels (Enter)", count=row.count), size))
        fields = self.visible_columns()
        names = row_names(row.data, self.metas, self.search.names())
        name = self._cell(row.data, fields[0]) or clean(row.data.get("display_name") or tr("(leeg)"))
        title = wrap(("X " if row.data["id"] in self.marked else "") + name, size)
        if len(title) > 2:
            title = [title[0], clip(" ".join(title[1:]), size)]
        card, used = Card(title), size
        most = 3 if self.page < 24 else 5
        for column in fields[1:]:
            text = self._detail(row.data, column)
            if not text or text in name or column.name == self.group.split(":")[0]:
                continue
            text = clip(text, size)
            style = decoration(column.node, names) or "text"
            if used + 2 + width(text) <= size:
                card.lines[-1].append(("  " + text, style))
                used += 2 + width(text)
            elif len(card.lines) < most:
                card.lines.append([(text, style)])
                used = width(text)
        return card

    def _detail(self, data: dict, column: arch.Column) -> str:
        """A value on a card. There are no headings, so a bare number or a tick gets its label."""
        value, kind = data.get(column.name), column.meta["type"]
        if not value:
            return ""
        if column.widget == "priority":
            keys = [key for key, _ in column.meta.get("selection") or []]
            return "*" * keys.index(value) if value in keys else ""
        text = self._cell(data, column)
        if not text:
            return ""
        if kind == "boolean":
            return clean(column.label)
        if kind in ("integer", "float") and column.widget != "monetary" or kind in X2MANY and text.startswith("("):
            return f"{clean(column.label)}: {text.strip('()')}"
        return text

    def draw_rows(self, term, top, height):
        columns = term.size[1]
        if not self.lanes:
            term.put(top + 2, 5, tr("Geen gegevens gevonden."), "warn")
            return
        self.index = max(0, min(self.index, len(self.rows) - 1))
        self._leave()
        rule, bottom = top + self.heads - 1, top + height - 2
        for place, (number, x, size) in enumerate(self.shape):
            lane, current = self.lanes[number], number == self.lane
            term.put(rule, x, ("┼" if place else "├") + "─" * (size - 1), "box")
            term.put(bottom, x, ("┴" if place else "└") + "─" * (size - 1), "box")
            for y in (*range(top, rule), *range(rule + 1, bottom)):
                term.put(y, x, "│", "box")
            if lane.folded:
                self._draw_folded(term, top, bottom, x, lane, current)
                continue
            count = str(lane.count)
            style = "title" if current else "text"
            if current and not lane.rows:
                term.fill(top, x + 1, size - 1, "cursor")
                style = "cursor"
            term.put(top, x + 1, pad(lane.label, size - 2 - len(count)) + " " + count, style)
            if self.sum_field:
                total = lane.data.get(f"{self.sum_field}:sum") or 0
                term.put(top + 1, x + 1, pad(self.app.locale.number(total, 0), size - 1, right=True), "dim")
            if self.bar_field:
                draw_bar(term, rule - 1, x + 1, size - 1, lane.parts, self.bar_colors, lane.count)
            self._draw_cards(term, rule, bottom, x + 1, size - 1, lane, current)
        last, x, size = self.shape[-1]
        x += size
        for y in range(top, bottom + 1):
            term.put(y, x, "┤" if y == rule else "┘" if y == bottom else "│", "box")
        if self.left:
            term.put(top, 0, "«", "bright")
        if last < len(self.lanes) - 1:
            term.put(top, x, "»", "bright")
        text = f"{self.index + 1}/{self.lanes[self.lane].count}" if self.rows else ""
        if legend := self._legend(self.lanes[self.lane]):
            text = f"{legend}   {text}"
        if self.marked:
            text = tr("{number} gemarkeerd", number=len(self.marked)) + "   " + text
        term.put(bottom + 1, columns - width(text) - 1, text, "dim")
        row = self.current
        name = self._cell(row.data, self.visible_columns()[0]) if row and row.kind == "record" else \
            self.lanes[self.lane].label
        term.put(bottom + 1, 1, clip(name, columns - width(text) - 4), "bright")

    def _legend(self, lane: Lane) -> str:
        labels = dict(self.metas[self.bar_field].get("selection") or []) if self.bar_field else {}
        return "  ".join(f"{clean(labels.get(value, value))} {number}" for value, number in lane.parts.items() if number)

    def _draw_folded(self, term, top: int, bottom: int, x: int, lane: Lane, current: bool) -> None:
        """A folded column has its name from top to bottom, as in the browser."""
        style = "cursor" if current else "dim"
        term.put(top, x + 1, pad(str(lane.count), NARROW - 1, right=True), style)
        for row, y in enumerate(range(top + self.heads, bottom)):
            letter = lane.label[row] if row < len(lane.label) else ""
            term.put(y, x + 1, pad(f" {letter}", NARROW - 1), style)

    def _draw_cards(self, term, rule: int, bottom: int, x: int, size: int, lane: Lane, current: bool) -> None:
        rows, room = lane.rows or [], bottom - rule - 1
        lane.top = max(0, min(lane.top, lane.index))
        cards = {i: self._card(rows[i], size) for i in range(lane.top, min(len(rows), lane.top + room))}
        used = sum(cards[i].height + 1 for i in range(lane.top, lane.index + 1) if i in cards) - 1
        if lane.index not in cards:  # a jump further than the screen
            lane.top, used = lane.index, 0
            cards = {i: self._card(rows[i], size) for i in range(lane.top, min(len(rows), lane.top + room))}
        while used > room and lane.top < lane.index:
            used -= cards[lane.top].height + 1
            lane.top += 1
        y, shown = rule + 1, lane.top
        for i in range(lane.top, len(rows)):
            card = cards.get(i) or self._card(rows[i], size)
            if y + card.height > bottom and i > lane.top:
                break
            here = current and i == lane.index
            for line in [[(text, "bright")] for text in card.title] + card.lines:
                if y >= bottom:
                    break
                if here:
                    term.fill(y, x, size, "cursor")
                position = x
                for text, style in line:
                    position = term.put(y, position, text, "cursor" if here else style)
                y += 1
            if y < bottom:
                term.put(y, x, "-" * size, "dim")
            y, shown = y + 1, i + 1
        if lane.top:
            term.put(rule, x + 1, f"▲{lane.top}", "warn")
        if shown < lane.count:
            term.put(bottom, x + 1, f"▼{lane.count - shown}", "warn")

    # Keys

    def keys(self):
        if self.on_panel:
            return self.panel_keys()
        return [("Enter", tr("Openen")), *([("F6", tr("Nieuw"))] if self.can_create else []),
                *([("< >", tr("Verplaatsen")), ("M", tr("Naar kolom"))] if self.can_move else []),
                *([("C", tr("Kolom"))] if self.lanes else []),
                *([("P", tr("Zoekpaneel"))] if self.panel else []), ("F7", tr("Zoeken")), ("F8", tr("Groeperen")), ("F9", tr("Acties")), ("L", tr("Lijst")),
                ("F11", tr("Weergave")), ("F3", tr("Menu")), ("F12", tr("Terug"))]

    def handle(self, key):
        if self.on_panel and self._handle_panel(key):
            return
        row = self.current
        if key in ("LEFT", "RIGHT", "TAB", "BTAB"):
            self._to_lane(self.lane + (1 if key in ("RIGHT", "TAB") else -1))
        elif key in ("UP", "DOWN", "PGUP", "PGDN", "HOME", "END"):
            few = max(1, self.page // 4)
            steps = {"UP": -1, "DOWN": 1, "PGUP": -few, "PGDN": few, "HOME": -len(self.rows), "END": len(self.rows)}
            self.index = max(0, min(len(self.rows) - 1, self.index + steps[key]))
        elif key == "ENTER":
            if row and row.kind == "more":
                self._more()
            elif row:
                self.open_record(row.data["id"])
            elif self.lanes and self.lanes[self.lane].folded:
                self._fold(False)
        elif key in ("+", "-") and self.lanes:
            self._fold(key == "-")
        elif key in ("<", ">"):
            self._move_to(self.lane + (1 if key == ">" else -1))
        elif key.lower() == "m":
            self.move()
        elif key.lower() == "c" and self.lanes:
            self.column_menu()
        elif key.lower() == "l":
            self.app.actions.switch(self, "list")
        elif key == "F8":
            self._changed(self.search.ask_group())
        elif key in (" ", "F5", "F6", "F7", "F9", "F11", "/", "^N", "^E", "^P", "^V") or key.lower() in ("a", "k", "p", "r", "x"):
            super().handle(key)
        elif len(key) == 1:
            self.app.say(tr("'{key}' is geen keuzecode. F1 geeft uitleg.", key=key), "warn")

    def _more(self) -> None:
        lane = self.lanes[self.lane]
        self._fill(lane)
        self.rows = lane.rows

    def _changed(self, changed: bool) -> None:
        if not changed:
            return
        if not self.group:  # without a field for the columns there is only a list
            self.app.actions.switch(self, "list")
            return
        self.lanes, self.folds = [], {}
        super()._changed(True)

    def _other_modes(self):
        return self.app.actions.other_views(self, "kanban")

    def _new_context(self) -> dict:
        """A new record starts in the current column."""
        name, value = self.group, self.lanes[self.lane].value if self.lanes else False
        kind = self.metas.get(name, {}).get("type")
        if not value or kind not in (*MOVABLE, "many2many"):
            return {}
        value = value[0] if isinstance(value, (list, tuple)) else value
        return {f"default_{name}": [value] if kind == "many2many" else value}

    # The columns themselves

    @property
    def relation(self) -> str:
        """The model of the columns, such as the stages of a pipeline."""
        meta = self.metas.get(self.group, {})
        return meta["relation"] if meta.get("type") == "many2one" else ""

    def column_menu(self) -> None:
        """Make, change, move or delete a column, as far as the board and the rights of the user allow it."""
        lane, items = self.lanes[self.lane], []
        if self.relation and self.relation not in self.ordered:
            self.ordered[self.relation] = "sequence" in self.session.call(self.relation, "fields_get", ["sequence"], ["type"])
        # only what has an order is meant as columns; a salesperson or a customer is not made or deleted here
        stages = self.ordered.get(self.relation, False)
        if stages and self.root.flag("group_create", True):
            items.append(("new", tr("Nieuwe kolom")))
        if self.relation and lane.value and self.root.flag("group_edit", True):
            items.append(("edit", tr("Wijzigen of hernoemen")))
        if stages and lane.value and self.root.flag("groups_draggable", True):
            places = [i for i, other in enumerate(self.lanes) if other.value]
            items += [("left", tr("Naar links"))] if self.lane != places[0] else []
            items += [("right", tr("Naar rechts"))] if self.lane != places[-1] else []
        items.append(("fold", tr("Uitklappen") if lane.folded else tr("Inklappen")))
        if stages and lane.value and self.root.flag("group_delete", True):
            items.append(("delete", tr("Verwijderen")))
        choice = self.app.choose(tr("Kolom '{name}'", name=lane.label), items)
        if choice == "fold":
            self._fold(not lane.folded)
        elif choice in ("left", "right"):
            self._shift_column(-1 if choice == "left" else 1)
        elif choice:
            getattr(self, f"_{choice}_column")(lane)

    def _new_column(self, lane: Lane) -> None:
        name = self.app.ask(tr("Nieuwe kolom"), tr("Naam:"))
        if not name or not name.strip():
            return
        context = {**self.context, **self.call_context}
        number = self.session.call(self.relation, "name_create", name.strip(), context=context)[0]
        self._number_columns([*(other.value[0] for other in self.lanes if other.value), number])
        self.reload()
        self._show_column(number)

    def _edit_column(self, lane: Lane) -> None:
        from .form import edit_record
        edit_record(self.app, self.relation, lane.value[0], {}, lane.label)
        self.reload()

    def _shift_column(self, step: int) -> None:
        ids = [lane.value[0] for lane in self.lanes if lane.value]
        number = self.lanes[self.lane].value[0]
        place = ids.index(number)
        ids[place], ids[place + step] = ids[place + step], ids[place]
        self._number_columns(ids)
        self.reload()

    def _number_columns(self, ids: list[int]) -> None:
        rows = self.session.call(self.relation, "read", ids, ["sequence"])
        self.session.resequence(self.relation, ids, "sequence", min(row["sequence"] or 0 for row in rows), self.call_context)

    def _show_column(self, number: int) -> None:
        place = next((i for i, lane in enumerate(self.lanes) if lane.value and lane.value[0] == number), None)
        if place is None:
            self.app.say(tr("De kolom is gemaakt, maar staat niet op dit bord."), "warn")
        else:
            self._to_lane(place)

    def _delete_column(self, lane: Lane) -> None:
        if self.relation in WIZARDS and self.group == "stage_id":
            action = self.session.call(self.relation, "unlink_wizard", [lane.value[0]],
                                       context={**self.context, **self.call_context})
            self.app.actions.run(action)
            return
        question = tr("Kolom '{name}' verwijderen?", name=lane.label)
        if lane.count:
            question += "\n" + tr("Er staan nog {number} kaarten in.", number=lane.count)
        if self.app.confirm(question):
            self.session.call(self.relation, "unlink", [lane.value[0]])
            self.reload()
            self.app.say(tr("Kolom verwijderd."), "good")

    def move(self) -> None:
        """Choose the column to move the card or the marked cards to."""
        if self._may_move():
            number = self.app.choose(tr("Verplaatsen naar"), [(i, lane.label) for i, lane in enumerate(self.lanes)
                                                              if i != self.lane or self.marked])
            if number is not None:
                self._move_to(number)

    def _may_move(self) -> bool:
        row = self.current
        if not self.can_move:
            self.app.say(tr("Deze kaarten kunt u niet naar een andere kolom verplaatsen."), "warn")
        elif not self.marked and not (row and row.kind == "record"):
            self.app.say(tr("Kies eerst een kaart."), "warn")
        else:
            return True
        return False

    def _move_to(self, number: int) -> None:
        if not 0 <= number < len(self.lanes) or not self._may_move():
            return
        lane, name = self.lanes[number], self.group
        ids = list(self.marked) or [self.current.data["id"]]
        value = lane.value
        if self.metas[name]["type"] == "many2one":
            value = {"id": value[0], "display_name": value[1]} if value else False
        fields = dict(self.fields)
        if name not in fields:
            fields[name] = self._field_info(name)
        try:
            for record_id in ids:
                record = Record(self.session, self.model, fields, id=record_id, context=self.call_context,
                                warn=self.app.message).load()
                if record.readonly(name):
                    raise OdooError(tr("Deze kaarten kunt u niet naar een andere kolom verplaatsen."))
                record.set(name, value)
                record.save()
                self.marked.pop(record_id, None)
        except OdooError:
            self.reload()  # some of the cards may have been moved
            raise
        self.folds[lane.key] = False
        self.reload()
        place = next((i for i, other in enumerate(self.lanes) if other.key == lane.key), None)
        if place is not None:
            self._to_lane(place)
            self.index = self._place(self.lanes[place], ids[0])
        self.app.say(tr("Verplaatst naar {name}.", name=lane.label), "good")
