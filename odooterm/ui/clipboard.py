"""Copying to the clipboard of the computer the user sits at, also over SSH."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

from ..i18n import tr
from ..rpc import OdooError
from ..values import clean, clip

if TYPE_CHECKING:
    from .app import App

TOOLS = (("WAYLAND_DISPLAY", ["wl-copy"]), ("DISPLAY", ["xclip", "-selection", "clipboard"]), ("DISPLAY", ["xsel", "-b", "-i"]))
LIMIT = 70_000  #: bytes that terminals accept through an escape code


def _with_tool(text: str) -> bool:
    """Use a program of the desktop, if there is one."""
    for variable, command in TOOLS:
        if os.environ.get(variable) and shutil.which(command[0]):
            try:
                done = subprocess.run(command, input=text.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            except (OSError, subprocess.SubprocessError):
                continue
            if done.returncode == 0:
                return True
    return False


def copy(app: "App", text: str) -> None:
    if _with_tool(text):
        app.say(tr("Gekopieerd: {text}", text=clip(clean(" ".join(text.split())), 50)), "good")
        return
    if os.environ.get("TERM", "") in ("linux", "dumb", ""):
        raise OdooError(tr("Deze terminal heeft geen klembord."))
    if len(text.encode()) > LIMIT:
        raise OdooError(tr("Dit is te veel voor het klembord van de terminal. Exporteer het met ^E."))
    app.term.clipboard(text)
    # the terminal does not tell whether it accepted this
    app.say(tr("Naar het klembord van uw terminal gestuurd; niet elke terminal staat dat toe."), "good")


def table(rows: list[list[str]]) -> str:
    """Lines with tabs, which a spreadsheet pastes into separate cells."""
    return "\n".join("\t".join(clean(" ".join(str(cell).split())) for cell in row) for row in rows) + "\n"


def record_link(app: "App", model: str, record_id: int) -> str:
    """The address of a record in the browser."""
    return f"{app.session.url}/odoo/{model if '.' in model else f'm-{model}'}/{record_id}"


def ask(app: "App") -> None:
    """Let the user choose what to copy from this screen."""
    items = [(text, label) for label, text in app.screen.copies() if text.strip()]
    if not items:
        app.say(tr("Hier valt niets te kopiëren."), "warn")
        return
    text = items[0][0] if len(items) == 1 else app.choose(tr("Kopiëren"), items)
    if text is not None:
        copy(app, text)
