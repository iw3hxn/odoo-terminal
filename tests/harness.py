"""The real application without a terminal: keys in, screen text out."""

from __future__ import annotations

from collections import deque

from odooterm.config import Config
from odooterm.ui.app import App
from odooterm.ui.terminal import ALIASES, Terminal
from odooterm.values import char_width, clean, clip


class FakeWindow:
    def clear(self): pass
    def refresh(self): pass


class FakeTerminal(Terminal):
    """Draws in a grid. When the keys run out, the main loop stops."""

    def __init__(self, columns: int = 80, rows: int = 24) -> None:
        self.window, self.theme, self.styles = FakeWindow(), "green", {}
        self.columns, self.rows = columns, rows
        self.keys: deque[str] = deque()
        self.cursor = None
        self.on_empty = None
        self.begin()

    @property
    def size(self):
        return self.rows, self.columns

    def resize(self, columns: int, rows: int) -> None:
        self.columns, self.rows = columns, rows
        self.begin()

    def bell(self):
        self.bells = getattr(self, "bells", 0) + 1

    def clipboard(self, text):
        self.copied = text

    def set_theme(self, name):
        self.theme = name

    def begin(self):
        self.grid = [[" "] * self.columns for _ in range(self.rows)]
        self.cursor = None

    def end(self):
        pass

    def put(self, y, x, text, style="text", limit=None):
        room = self.columns - x if limit is None else min(limit, self.columns - x)
        if not 0 <= y < self.rows or x < 0 or room <= 0:
            return x
        for char in clip(clean(text), room):
            size = char_width(char)
            if size:
                self.grid[y][x] = char
                if size == 2 and x + 1 < self.columns:
                    self.grid[y][x + 1] = ""
            x += size
        return x

    def key(self, timeout=-1):
        if self.keys:
            key = self.keys.popleft()
            return "" if key == "IDLE" else ALIASES.get(key, key)
        return self.on_empty()

    @property
    def text(self) -> str:
        return "\n".join("".join(row).rstrip() for row in self.grid)


class Stop(BaseException):
    pass


class Driver:
    """Drives the application. ``send("F6", "=text", "ENTER")``."""

    def __init__(self, session, tmp_path, columns: int = 80, rows: int = 24) -> None:
        self.app = App(Config(tmp_path / "config.ini"), session)
        self.term = self.app.term = FakeTerminal(columns, rows)
        self.term.on_empty = self._empty
        self.crashes: list[Exception] = []
        self.shown: list[str] = []
        self.app._crash = self.crashes.append
        self.auto_escape = False
        self.app.start_session(session)

    def _empty(self):
        if self.app.dialogs and self.auto_escape:
            self.shown.append(self.term.text)
            self.app.dialogs[-1].finish(None)
            return ""
        raise Stop

    def send(self, *keys: str) -> str:
        """Process keys and return the screen. An open dialog must close within the same call."""
        for key in keys:
            self.term.keys.extend(key[1:] if key.startswith("=") and len(key) > 1 else [key])
        depth = len(self.app.dialogs)
        try:
            self.app.loop()
        except Stop:
            pass
        text = self.term.text
        del self.app.dialogs[depth:]
        if self.crashes:
            raise self.crashes[0]
        return text

    def do(self, work) -> None:
        self.app.guard(work)
        if self.crashes:
            raise self.crashes[0]
