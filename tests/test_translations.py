"""The translations (en, ro, hu) say the same things as strings.json."""

from __future__ import annotations

import json
from pathlib import Path
import re
import string

import pytest

COMPONENT = Path(__file__).parent.parent / "custom_components" / "casomes"
LANGUAGES = sorted(p.stem for p in (COMPONENT / "translations").glob("*.json"))


def flatten(node: object, prefix: str = "") -> dict[str, str]:
    if isinstance(node, dict):
        out: dict[str, str] = {}
        for key, value in node.items():
            out.update(flatten(value, f"{prefix}.{key}" if prefix else key))
        return out
    assert isinstance(node, str), prefix
    return {prefix: node}


def load(path: Path) -> dict[str, str]:
    return flatten(json.loads(path.read_text(encoding="utf-8")))


def placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


STRINGS = load(COMPONENT / "strings.json")


def test_languages() -> None:
    assert LANGUAGES == ["en", "hu", "ro"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_same_keys_and_placeholders(language: str) -> None:
    translated = load(COMPONENT / "translations" / f"{language}.json")
    assert translated.keys() == STRINGS.keys()
    for key, text in translated.items():
        assert placeholders(text) == placeholders(STRINGS[key]), key
        # Markdown links and inline code survive translation.
        assert len(re.findall(r"\]\(\{", text)) == len(re.findall(r"\]\(\{", STRINGS[key])), key
        assert text.count("`") == STRINGS[key].count("`"), key


def test_english_is_strings_json() -> None:
    assert load(COMPONENT / "translations" / "en.json") == STRINGS
