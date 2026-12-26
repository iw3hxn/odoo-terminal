"""Exporting records: choose the fields, also those of linked records, and keep them as a template."""

from __future__ import annotations

import csv
import io
import re
from typing import TYPE_CHECKING

from ..i18n import tr
from ..values import Locale, clean, clip, pad
from .dialogs import Dialog, matches

if TYPE_CHECKING:
    from .app import App

FORMATS = {"xlsx": "Excel (xlsx)", "csv": "CSV"}


class ExportDialog(Dialog):
    """The fields on the left, what was chosen on the right. The result is ``True`` to export."""

    def __init__(self, app: "App", model: str, domain: list, columns: list[str]) -> None:
        super().__init__()
        self.app, self.session = app, app.session
        self.title = tr("Exporteren")
        self.model, self.domain, self.columns = model, domain, columns
        self.compatible = False  #: a file that Odoo can import again
        self.template: dict | None = None
        self.right = False
        self.filter = ""
        self.index = [0, 0]
        self.top = [0, 0]
        self.room = 10
        self._start()

    @property
    def hint(self) -> str:
        if self.right:
            return tr("Del=Weg  ^P/^V=Omhoog/omlaag  Tab=Velden  Enter=Exporteren  Esc=Terug")
        return tr("Typ=Zoeken  Spatie=Kiezen  ←→=In/uit  Tab=Volgorde  Enter=Exporteren")

    def _start(self) -> None:
        self.known: dict[str, dict] = {}  #: field path -> what Odoo tells about it
        self.below: dict[str, list[str]] = {}  #: field path -> paths of the fields of the linked record
        self.open: set[str] = set()
        self._load("")
        names = [name for name in self.columns if name in self.known]
        names += [name for name, field in self.known.items() if field.get("default_export")]
        self.chosen = [{"id": name, "string": self.known[name]["string"], "field_type": self.known[name]["field_type"]}
                       for name in dict.fromkeys(names)]

    def _load(self, path: str) -> None:
        """Fetch the fields of the model, or those of the record a field links to."""
        if path in self.below:
            return
        params: dict = {"model": self.model}
        if path:
            field = self.known[path]
            params = {**field["params"], "parent_field_type": field["field_type"], "parent_name": field["string"],
                      "parent_field": {k: v for k, v in field.items() if k != "params"}, "exclude": [field.get("relation_field")]}
        found = self.session.jsonrpc("/web/export/get_fields", {"domain": self.domain, "import_compat": self.compatible, **params})
        self.below[path] = [field["id"] for field in found]
        for field in found:
            self.known.setdefault(field["id"], field)

    def lines(self) -> list[tuple[str, int]]:
        """The visible fields as (path, level); a search also looks in what was unfolded before."""
        if self.filter:
            return [(path, 0) for path, field in self.known.items() if matches(self.filter, field["string"])]
        result: list[tuple[str, int]] = []

        def add(path: str, level: int) -> None:
            for name in self.below[path]:
                result.append((name, level))
                if name in self.open:
                    add(name, level + 1)
        add("", 0)
        return result

    def draw(self, term) -> None:
        rows, columns = term.size
        y, x, height, size = self.frame(term, rows - 4, min(110, columns - 4))
        template = self.template["name"] if self.template else tr("geen")
        term.put(y, x, tr("F6 Bestand: {format}   F8 Voor import: {answer}   F4 Sjabloon: {template}",
                          format=FORMATS[self.app.export_format], answer=tr("ja") if self.compatible else tr("nee"),
                          template=template), "text", size)
        half = (size - 3) // 2
        lines, names = self.lines(), {field["id"] for field in self.chosen}
        head = f"{tr('Zoek')}: {self.filter}_" if self.filter else tr("Velden")
        term.put(y + 1, x, clip(head, half), "bright" if self.filter else "head")
        term.put(y + 1, x + half + 3, tr("In het bestand ({number})", number=len(self.chosen)), "head", half)
        self.room = height - 2
        sides = [[self._field(path, level, path in names) for path, level in lines], [clean(f["string"]) for f in self.chosen]]
        for side, texts in enumerate(sides):
            self.index[side] = max(0, min(self.index[side], len(texts) - 1))
            self.top[side] = max(0, min(max(self.index[side] - self.room + 1, self.top[side]), self.index[side]))
            left = x + side * (half + 3)
            for row, text in enumerate(texts[self.top[side]:self.top[side] + self.room]):
                here = self.right == bool(side) and self.top[side] + row == self.index[side]
                term.put(y + 2 + row, left, pad(text, half), "cursor" if here else "text")
            if not texts:
                term.put(y + 2, left, tr("Niets gevonden.") if self.filter and not side else tr("Nog niets gekozen."), "dim", half)
        for row in range(self.room + 1):
            term.put(y + 1 + row, x + half + 1, "│", "box")

    def _field(self, path: str, level: int, chosen: bool) -> str:
        field = self.known[path]
        label = field["string"] if self.filter else field["string"].rsplit("/", 1)[-1] if "/" in path else field["string"]
        fold = "- " if path in self.open else "+ " if self._linked(path) else "  "
        return "  " * level + ("[X] " if chosen else "[ ] ") + fold + clean(label)

    def _linked(self, path: str) -> bool:
        return bool(self.known[path].get("children")) and path.count("/") < 2

    def handle(self, key: str) -> None:
        side = int(self.right)
        lines = self.lines()
        number = len(self.chosen) if self.right else len(lines)
        steps = {"UP": -1, "DOWN": 1, "PGUP": -self.room, "PGDN": self.room, "HOME": -number, "END": number}
        path = lines[self.index[0]][0] if not self.right and self.index[0] < len(lines) else ""
        if key in steps:
            self.index[side] = max(0, min(number - 1, self.index[side] + steps[key]))
        elif key in ("ESC", "F12", "F3"):
            if self.filter:
                self._search("")
            else:
                self.finish(None)
        elif key in ("ENTER", "F2"):
            if self.chosen:
                self.finish(True)
        elif key in ("TAB", "BTAB"):
            self.right = not self.right
        elif key == "F4":
            self._templates()
        elif key == "F6":
            formats = list(FORMATS)
            self.app.export_format = formats[(formats.index(self.app.export_format) + 1) % len(formats)]
        elif key == "F8":
            self.compatible, self.template, self.index, self.filter = not self.compatible, None, [0, 0], ""
            self._start()
        elif self.right:
            self._arrange(key)
        elif key in ("RIGHT", "LEFT") and path:
            self._unfold(path, key == "RIGHT")
        elif key == " " and path:
            self._toggle(path)
        elif key == "BACK":
            self._search(self.filter[:-1])
        elif len(key) == 1 and key.isprintable() and key != " ":
            self._search(self.filter + key)

    def _search(self, text: str) -> None:
        self.filter, self.index[0] = text, 0

    def _unfold(self, path: str, wanted: bool) -> None:
        if wanted and self._linked(path):
            self._load(path)
            self.open.add(path)
            if self.filter:  # leave the search and show the field where it belongs
                parts = path.split("/")
                self.open |= {"/".join(parts[:n]) for n in range(1, len(parts))}
                self.filter = ""
                self.index[0] = [name for name, _ in self.lines()].index(path)
        elif not wanted and path in self.open:
            self.open.discard(path)
        elif not wanted and "/" in path and not self.filter:
            self.index[0] = [name for name, _ in self.lines()].index(path.rsplit("/", 1)[0])

    def _toggle(self, path: str) -> None:
        if any(field["id"] == path for field in self.chosen):
            self.chosen = [field for field in self.chosen if field["id"] != path]
        else:
            field = self.known[path]
            self.chosen.append({"id": path, "string": field["string"], "field_type": field["field_type"]})

    def _arrange(self, key: str) -> None:
        """Keys on the right: the order in the file."""
        at = self.index[1]
        if key in ("DEL", "BACK", " ") and self.chosen:
            del self.chosen[at]
        elif key in ("^P", "^V") and self.chosen:
            to = max(0, min(len(self.chosen) - 1, at + (1 if key == "^V" else -1)))
            self.chosen.insert(to, self.chosen.pop(at))
            self.index[1] = to

    def _templates(self) -> None:
        rows = self.session.call("ir.exports", "search_read", [["resource", "=", self.model]], ["name"], order="name")
        items = [(("use", row), clean(row["name"])) for row in rows] + [(("save", None), tr("Bewaren als sjabloon..."))]
        if self.template:
            items.append((("delete", None), tr("Sjabloon '{name}' verwijderen", name=clean(self.template["name"]))))
        answer = self.app.choose(tr("Sjablonen"), items)
        if not answer:
            return
        if answer[0] == "use":
            self.chosen = self.session.jsonrpc("/web/export/namelist", {"model": self.model, "export_id": answer[1]["id"]})
            self.template, self.index[1] = answer[1], 0
        elif answer[0] == "delete":
            if self.app.confirm(tr("Sjabloon '{name}' verwijderen?", name=clean(self.template["name"]))):
                self.session.call("ir.exports", "unlink", [self.template["id"]])
                self.template = None
        elif self.chosen and (name := (self.app.ask(tr("Bewaren als sjabloon..."), tr("Naam:")) or "").strip()):
            created = self.session.call("ir.exports", "create", {
                "name": name, "resource": self.model, "export_fields": [[0, 0, {"name": field["id"]}] for field in self.chosen]})
            self.template = {"id": created, "name": name}


def export(app: "App", model: str, domain: list, columns: list[str], *, ids: list[int] | None = None, group_by: list[str],
           context: dict, name: str) -> None:
    """Let the user choose the fields, have Odoo make the file, and save it."""
    dialog = ExportDialog(app, model, domain, columns)
    if not app.dialog(dialog):
        return
    fields = [{"name": field["id"], "label": field["string"], "type": field["field_type"], "store": True} for field in dialog.chosen]
    if dialog.compatible and not any(field["name"] == "id" for field in fields):
        fields.insert(0, {"name": "id", "label": "id", "type": "integer", "store": True})
    kind = app.export_format
    app.busy(tr("Exporteren"))
    content = app.session.export(kind, {
        "model": model, "fields": fields, "ids": ids or False, "domain": domain, "context": context,
        "groupby": group_by if kind == "xlsx" and not dialog.compatible else [], "import_compat": dialog.compatible})
    if kind == "csv" and not dialog.compatible:
        content = localize(content, [field["type"] for field in fields], app.locale)
    app.actions.save_file(content, f"{name}.{kind}")


def localize(content: bytes, types: list[str], locale: Locale) -> bytes:
    """A CSV file that a spreadsheet opens correctly in the user's language."""
    if locale.decimal != ",":
        return b"\xef\xbb\xbf" + content
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    for row in csv.reader(io.StringIO(content.decode("utf-8-sig"))):
        writer.writerow([value.replace(".", ",") if kind in ("float", "monetary") and re.fullmatch(r"-?\d+\.\d+", value) else value
                         for kind, value in zip(types, row)])
    return buffer.getvalue().encode("utf-8-sig")
