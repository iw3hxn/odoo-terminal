"""Base class of all full screens."""

from __future__ import annotations

import datetime as dt
import time
from typing import TYPE_CHECKING, Callable

from .. import __version__
from ..i18n import tr
from ..values import width

if TYPE_CHECKING:
    from .app import App
    from .terminal import Terminal


LOGO = """\
 ██████╗ ██████╗  ██████╗  ██████╗
██╔═══██╗██╔══██╗██╔═══██╗██╔═══██╗
██║   ██║██║  ██║██║   ██║██║   ██║
██║   ██║██║  ██║██║   ██║██║   ██║
╚██████╔╝██████╔╝╚██████╔╝╚██████╔╝
 ╚═════╝ ╚═════╝  ╚═════╝  ╚═════╝""".split("\n")
LOGO_TERMINAL = """\
████████╗███████╗██████╗ ███╗   ███╗██╗███╗   ██╗ █████╗ ██╗
╚══██╔══╝██╔════╝██╔══██╗████╗ ████║██║████╗  ██║██╔══██╗██║
   ██║   █████╗  ██████╔╝██╔████╔██║██║██╔██╗ ██║███████║██║
   ██║   ██╔══╝  ██╔══██╗██║╚██╔╝██║██║██║╚██╗██║██╔══██║██║
   ██║   ███████╗██║  ██║██║ ╚═╝ ██║██║██║ ╚████║██║  ██║███████╗
   ╚═╝   ╚══════╝╚═╝  ╚═╝╚═╝     ╚═╝╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝╚══════╝""".split("\n")


def draw_logo(term: "Terminal", top: int, height: int, style: str = "bright") -> int:
    """Draw the largest logo that fits, centred in ``height`` lines; returns the line below it."""
    columns = term.size[1]
    parts = [LOGO, LOGO_TERMINAL] if height >= 13 and columns >= 70 else [LOGO] if height >= 7 and columns >= 40 else []
    label = f"Odoo Terminal {__version__}"
    y = top + max(0, (height - sum(map(len, parts)) - 1) // 2)
    for part in parts:
        size = max(map(width, part))
        for line in part:
            term.put(y, (columns - size) // 2, line, style)
            y += 1
    if height > 0:
        term.put(y, (columns - width(label)) // 2, label, "dim")
    return y + 1


class Screen:
    title = ""
    help = ""  #: explanation for F1
    wait = 3000  #: milliseconds without a key after which ``idle`` is called
    dialog = False  #: opened as a dialog (wizard); closes after a completed command

    def __init__(self, app: "App") -> None:
        self.app = app
        self.session = app.session
        self.on_close: Callable[[], None] | None = None
        self.result = None  #: answer of screens that let the user choose something

    @property
    def search_bar(self) -> list[str] | None:
        """The active filters, for a screen with a search bar instead of a subtitle."""
        return None

    @property
    def subtitle(self) -> str:
        return ""

    def keys(self) -> list[tuple[str, str]]:
        return [("F3", tr("Menu")), ("F12", tr("Terug"))]

    def prepare(self, height: int) -> None:
        """Fetch data right before drawing; ``height`` is the number of lines."""

    def draw(self, term: "Terminal", top: int, height: int) -> None:
        raise NotImplementedError

    def handle(self, key: str) -> None:
        raise NotImplementedError

    def copies(self) -> list[tuple[str, str]]:
        """What can be copied from here, as (description, text); the most likely one first."""
        return []

    def idle(self) -> None:
        """The user has not pressed a key for a while."""

    def resume(self) -> None:
        """This screen becomes visible again; fetch current data."""

    def can_close(self) -> bool:
        return True


class LiveScreen(Screen):
    """A screen that can fetch its data again every so often, for example on a display in the warehouse."""

    every = 0  #: seconds between two times; 0 is off
    fetched = 0.0
    fetched_at = ""

    def reload(self) -> None:
        raise NotImplementedError

    def fetch(self) -> None:
        """Fetch the data again; the cursor stays where it is."""
        self.reload()

    def refresh(self) -> None:
        self.fetch()
        self.fetched = time.monotonic()
        self.fetched_at = dt.datetime.now(self.app.locale.tz).strftime("%H:%M:%S")

    def choose_refresh(self) -> None:
        choice = self.app.choose(tr("Automatisch verversen"), [
            (("every", 0), tr("Uit")), (("every", 10), tr("Elke 10 seconden")), (("every", 30), tr("Elke 30 seconden")),
            (("every", 60), tr("Elke minuut")), (("every", 300), tr("Elke 5 minuten"))], ("every", self.every))
        if choice:
            if choice[1]:
                self.refresh()
            self.every = choice[1]

    def idle(self) -> None:
        if not self.every or time.monotonic() - self.fetched < self.every:
            return
        before = dict(vars(self))
        self.session.timeout = 30
        try:
            self.refresh()
        except Exception:  # keep showing the old data, with the time they are from
            vars(self).clear()
            vars(self).update(before)
            raise
