"""Files that go with a note, a message or a record."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import TYPE_CHECKING

from ..i18n import tr
from ..rpc import OdooError
from ..values import clean
from .dialogs import existing_file

if TYPE_CHECKING:
    from .app import App


def ask_file(app: "App") -> Path | None:
    """Ask for a file that is small enough for this server."""
    path = app.ask(tr("Bijlage toevoegen"), tr("Pad naar het bestand:"), check=existing_file)
    if path:
        limit = app.session.info.get("max_file_upload_size") or 128 * 1024 * 1024
        if path.stat().st_size > limit:
            raise OdooError(tr("Het bestand is groter dan {limit} MB.", limit=limit // 1024 ** 2))
    return path


def upload(app: "App", path: Path, model: str, record_id: int) -> int:
    """Store the file with a record; returns the id of the attachment."""
    result = app.session.call("ir.attachment", "create", {
        "name": path.name, "raw" if app.session.major >= 20 else "datas": base64.b64encode(path.read_bytes()).decode(),
        "res_model": model, "res_id": record_id})
    return result[0] if isinstance(result, list) else result


def open_attachment(app: "App", attachment_id: int) -> None:
    row = app.session.call("ir.attachment", "read", [attachment_id], ["name", "type", "url"])[0]
    if row["type"] == "url":
        app.actions.url({"url": row["url"]})
    else:
        content, name = app.session.download(f"/web/content/{attachment_id}?download=true")
        app.actions.show_file(content, row["name"] or name)


class Attachments:
    """The files with a text that is being written. They are sent together with it, not before."""

    def __init__(self, app: "App", stored: list[tuple[int, str]] | None = None) -> None:
        self.app = app
        self.stored = list(stored or [])  #: files that already belong to the message
        self.removed: list[int] = []
        self.files: list[Path] = []

    def __bool__(self) -> bool:
        return bool(self.stored or self.files)

    @property
    def text(self) -> str:
        names = [name for _, name in self.stored] + [clean(path.name) for path in self.files]
        return tr("Bijlagen: {name}", name=", ".join(names)) if names else ""

    def change(self) -> None:
        """Add a file, or take one away."""
        choice = None
        if self:
            choice = self.app.choose(tr("Bijlagen"), [
                ("add", tr("Bijlage toevoegen")),
                *((("stored", item), tr("Weghalen: {name}", name=item[1])) for item in self.stored),
                *((("file", path), tr("Weghalen: {name}", name=clean(path.name))) for path in self.files)])
            if choice is None:
                return
        if choice in (None, "add"):
            path = ask_file(self.app)
            if path and path not in self.files:
                self.files.append(path)
        elif choice[0] == "stored":
            self.stored.remove(choice[1])
            self.removed.append(choice[1][0])
        else:
            self.files.remove(choice[1])

    def send(self) -> list[int]:
        """Send the files to Odoo; returns the ids for the message, which Odoo then links to them."""
        while self.files:
            number = upload(self.app, self.files[0], "mail.compose.message", 0)
            self.stored.append((number, clean(self.files.pop(0).name)))  # not twice if the next one fails
        return [number for number, _ in self.stored]
