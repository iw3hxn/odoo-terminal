"""Activity overview: a line per record and a column per type of activity."""

from __future__ import annotations

from typing import Any

from .. import expr
from ..i18n import Text, tr
from ..values import clean, clip, pad, width
from .bars import draw_bar
from .chatter import ChatterScreen, schedule
from .screen import LiveScreen
from .search import SearchState

LIMIT = 100  #: records per fetch
STATES = {"overdue": "danger", "today": "warning", "planned": "success"}
STYLES = {"overdue": "danger", "today": "warn", "planned": "good"}
SMALL = 13  #: smallest width of a column


class ActivityScreen(LiveScreen):
    help = Text("Elke regel is een record, elke kolom een soort activiteit; in het vak staat de eerste datum en "
                "tussen haakjes het aantal. De balk erboven verdeelt ze in te laat, vandaag en gepland.\n"
                "Pijlen kiezen een vak. Enter in de eerste kolom opent het record, in een vak de activiteiten "
                "ervan, waar u ze afrondt. F8 plant een activiteit bij dit record, F6 bij een ander. L toont de lijst, "
                "R ververst vanzelf.")

    def __init__(self, app, action: dict, *, search: SearchState | None = None) -> None:
        super().__init__(app)
        self.action, self.model = action, action["res_model"]
        self.context = action.get("context") or {}
        self.search = search or SearchState(app, action)
        self.views = dict((mode, view_id) for view_id, mode in reversed(action["views"]))
        self.types: list[dict] = []  #: the types of activity that are in use
        self.rows: list[dict] = []  #: id and name of the records, the most urgent first
        self.cells: dict[int, dict[int, dict]] = {}
        self.total = 0
        self.index = self.column = self.top = self.left = 0
        self.room = 1
        self.loaded = False

    @property
    def title(self):
        return tr("{name}: activiteiten", name=self.action.get("name") or self.model)

    @property
    def search_bar(self):
        return self.search.labels()

    def keys(self):
        return [("Enter", tr("Openen")), ("F8", tr("Activiteit plannen")), ("F6", tr("Bij ander record")), ("F7", tr("Zoeken")),
                ("L", tr("Lijst")), ("F11", tr("Weergave")), ("F5", tr("Verversen")), ("F3", tr("Menu")), ("F12", tr("Terug"))]

    # Data

    @property
    def domain(self) -> list:
        return expr.join(self.search.domain(), [["activity_ids.active", "in", [True, False]]])

    def reload(self) -> None:
        self._load(max(LIMIT, len(self.rows)))

    def _load(self, limit: int) -> None:
        context = {**{k: v for k, v in self.context.items() if not k.startswith("search_default_") and k != "group_by"},
                   **self.search.extra_context}
        here = self.current["id"] if self.current else None
        found = self.session.call("mail.activity", "get_activity_data", self.model, self.domain, limit, 0, False, context=context)
        self.total = self.session.call(self.model, "search_count", self.domain, context=context)
        self.cells = {int(record): {int(kind): cell for kind, cell in cells.items()}
                      for record, cells in found["grouped_activities"].items()}
        used = {kind for cells in self.cells.values() for kind in cells}
        self.types = [kind for kind in found["activity_types"] if kind["id"] in used]
        ids = found["activity_res_ids"]
        names = {row["id"]: clean(row["display_name"] or "").split("\n")[0]
                 for row in self.session.call(self.model, "read", ids, ["display_name"], context=context)} if ids else {}
        self.rows = [{"id": i, "name": names[i]} for i in ids if i in names]
        self.index = next((n for n, row in enumerate(self.rows) if row["id"] == here), min(self.index, max(0, len(self.rows) - 1)))
        self.column = min(self.column, len(self.types))
        self.loaded = True

    def resume(self):
        self.reload()

    @property
    def current(self) -> dict | None:
        return self.rows[self.index] if 0 <= self.index < len(self.rows) else None

    @property
    def kind(self) -> dict | None:
        """The type of activity under the cursor."""
        return self.types[self.column - 1] if 0 < self.column <= len(self.types) else None

    # Drawing

    def prepare(self, height):
        if not self.loaded:
            self.reload()

    def draw(self, term, top, height):
        columns = term.size[1]
        first = max(16, min(max([width(row["name"]) for row in self.rows] + [0]) + 1, columns * 2 // 5))
        fit = max(1, (columns - first - 2) // SMALL)
        self.left = max(0, min(self.left, len(self.types) - fit))
        if self.column:
            self.left = min(max(self.left, self.column - fit), self.column - 1)
        shown = self.types[self.left:self.left + fit]
        size = min(24, (columns - first - 2) // max(1, len(shown)))
        self.room = max(1, height - 4)
        self.index = max(0, min(self.index, len(self.rows) - 1))
        self.top = max(0, min(max(self.index - self.room + 1, self.top), self.index))
        term.put(top, 1, tr("Naam"), "head")
        for number, kind in enumerate(shown):
            x = 1 + first + number * size
            term.put(top, x, pad(clip(clean(kind["name"]), size - 1), size - 1), "head")
            counts = self._counts(kind["id"])
            draw_bar(term, top + 1, x, size - 1, counts, STATES, sum(counts.values()))
        if self.left:
            term.put(top, first, "«", "bright")
        if self.left + fit < len(self.types):
            term.put(top, columns - 1, "»", "bright")
        for line, row in enumerate(self.rows[self.top:self.top + self.room]):
            y, here = top + 2 + line, self.top + line == self.index
            term.put(y, 1, pad(clip(row["name"], first - 1), first - 1), "cursor" if here and not self.column else "bright" if here else "text")
            for number, kind in enumerate(shown):
                text, style = self._cell(self.cells.get(row["id"], {}).get(kind["id"]))
                chosen = here and self.column == self.left + number + 1
                term.put(y, 1 + first + number * size, pad(text, size - 1), "cursor" if chosen else style)
        if not self.rows:
            term.put(top + 3, 2, tr("Er zijn geen activiteiten. F6 plant er een."), "dim")
        self._draw_footer(term, top + height - 1, columns)

    def _draw_footer(self, term, y: int, columns: int) -> None:
        text = tr("{first}-{last} van {total}", first=1, last=len(self.rows), total=self.total) if self.rows else ""
        term.put(y, columns - width(text) - 1, text, "dim")
        kind, row = self.kind, self.current
        cell = self.cells.get(row["id"], {}).get(kind["id"]) if kind and row else None
        if cell:
            summary = "  ".join(clean(s) for s in cell.get("summaries") or [] if s)
            term.put(y, 1, clip(f"{clean(kind['name'])}: {self._cell(cell)[0]}  {summary}", columns - width(text) - 4), "bright")
        elif row:
            term.put(y, 1, clip(row["name"], columns - width(text) - 4), "bright")

    def _counts(self, kind: int) -> dict[str, int]:
        cells = [cells[kind]["count_by_state"] for cells in self.cells.values() if kind in cells]
        return {state: sum(cell.get(state, 0) for cell in cells) for state in STATES}

    def _cell(self, cell: dict | None) -> tuple[str, str]:
        if not cell:
            return "", "text"
        number = sum(cell["count_by_state"].values())
        date: Any = cell.get("reporting_date")
        return (self.app.locale.date(date) if date else "") + (f" ({number})" if number > 1 else ""), STYLES.get(cell["state"], "dim")

    # Keys

    def handle(self, key):
        steps = {"UP": -1, "DOWN": 1, "PGUP": -self.room, "PGDN": self.room, "HOME": -len(self.rows), "END": len(self.rows)}
        if key in steps:
            if steps[key] > 0 and self.index + steps[key] >= len(self.rows) and len(self.rows) < self.total and key != "END":
                self._load(len(self.rows) + LIMIT)
            self.index = max(0, min(len(self.rows) - 1, self.index + steps[key]))
        elif key in ("LEFT", "RIGHT", "TAB", "BTAB"):
            self.column = max(0, min(len(self.types), self.column + (1 if key in ("RIGHT", "TAB") else -1)))
        elif key == "ENTER" and self.current:
            self.open()
        elif key == "F8" and self.current:
            schedule(self.app, self.model, self.current["id"], self.kind["id"] if self.kind else None)
        elif key in ("F6", "^N"):
            self.schedule_other()
        elif key in ("F7", "/"):
            if self.search.ask():
                self.index = self.top = 0
                self.rows = []
                self.reload()
        elif key == "F5":
            self.refresh()
        elif key.lower() == "r":
            self.choose_refresh()
        elif key.lower() == "l":
            self.app.actions.switch(self, "list")
        elif key == "F11":
            mode = self.app.choose(tr("Weergave"), self.app.actions.other_views(self, "activity"))
            if mode:
                self.app.actions.switch(self, mode)

    def open(self) -> None:
        row, kind = self.current, self.kind
        if kind and kind["id"] in self.cells.get(row["id"], {}):
            screen = ChatterScreen(self.app, self.model, row["id"], row["name"])
            screen.index = next((n for n, activity in enumerate(screen.activities)
                                 if activity["activity_type_id"] and activity["activity_type_id"][0] == kind["id"]), 0)
            self.app.push(screen)
            return
        from .form import FormScreen
        context = {k: v for k, v in self.context.items() if not k.startswith("search_default_")}
        self.app.push(FormScreen(self.app, self.model, row["id"], action={**self.action, "context": context},
                                 ids=[row["id"] for row in self.rows]))

    def schedule_other(self) -> None:
        """Plan an activity for a record that has none yet."""
        from .list import lookup
        row = lookup(self.app, self.model, self.action.get("domain") or [], self.context, tr("Activiteit plannen bij"), create=False)
        if row:
            schedule(self.app, self.model, row["id"])
