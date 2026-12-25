"""Translation of the program's own texts.

The Dutch text in the code is the key. ``lang/<language>.json`` holds the translations;
a language without a file falls back to English. Texts from Odoo arrive translated.
"""

from __future__ import annotations

import json
from pathlib import Path

SOURCE, FALLBACK = "nl", "en"
FOLDER = Path(__file__).with_name("lang")

_language = SOURCE
_catalog: dict[str, str] = {}


def languages() -> list[str]:
    return sorted([SOURCE, *(path.stem for path in FOLDER.glob("*.json"))])


def load(language: str) -> dict[str, str]:
    return json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))


def use(code: str | None) -> str:
    """Choose a language by a code such as ``de_CH`` or ``fr``. Returns the language really used."""
    global _language, _catalog
    language = (code or "").replace("-", "_").split("_")[0].split(".")[0].lower()
    if language not in languages():
        language = FALLBACK
    if language != _language:
        _catalog = {} if language == SOURCE else load(language)
        _language = language
    return language


def tr(text: str, /, **values) -> str:
    """The translation of ``text``; ``{name}`` is replaced by the value passed in."""
    text = _catalog.get(text, text)
    return text.format(**values) if values else text


class Text:
    """Fixed text of a class (title, help), translated only when it is shown."""

    def __init__(self, text: str) -> None:
        self.text = text

    def __get__(self, instance, owner=None) -> str:
        return tr(self.text)


def month(number: int) -> str:
    return tr("januari februari maart april mei juni juli augustus september oktober november december").split()[number - 1]


def weekday(number: int) -> str:
    """Name of a weekday; Monday is 0."""
    return tr("maandag dinsdag woensdag donderdag vrijdag zaterdag zondag").split()[number]
