"""Base class of all full screens."""

from __future__ import annotations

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

    def resume(self) -> None:
        """This screen becomes visible again; fetch current data."""

    def can_close(self) -> bool:
        return True

    help = ""
