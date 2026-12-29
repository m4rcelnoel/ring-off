"""Texts in the user's language.

One JSON file per language in locales/, shared with the frontend. The backend
translates only what it sends out itself (push notifications). API responses
carry the English text plus a key and its values, and the browser translates
them, because only the browser knows which language its user picked.
"""

import json
import re
from pathlib import Path

from fastapi import HTTPException

LOCALES_DIR = Path(__file__).parent / "locales"
FALLBACK = "en"


def _flatten(tree: dict, prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in tree.items():
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{prefix}{key}."))
        elif isinstance(value, str) and value:   # "" means not translated yet
            flat[f"{prefix}{key}"] = value
    return flat


def _load() -> dict[str, dict[str, str]]:
    languages = {}
    for path in sorted(LOCALES_DIR.glob("*.json")):
        try:
            languages[path.stem] = _flatten(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, AttributeError) as e:
            # One broken translation must not take the app down.
            print(f"Ignoring language file {path.name}: {e}")
    return languages


LANGUAGES = _load()


def translate(language: str, key: str, /, **params: object) -> str:
    """The text for `key`, in English where the language does not have it."""
    text = LANGUAGES.get(language, {}).get(key) or LANGUAGES.get(FALLBACK, {}).get(key, key)
    # Not str.format: "{x.__class__}" in a contributed file must stay text.
    return re.sub(r"\{(\w+)\}", lambda m: str(params.get(m[1], m[0])), text)


class Message(str):
    """An English text that remembers its key, so the browser can translate it."""

    code: str
    params: dict

    def __new__(cls, code: str, /, **params: object) -> "Message":
        self = super().__new__(cls, translate(FALLBACK, code, **params))
        self.code = code
        self.params = params
        return self

    def payload(self) -> dict:
        return {"code": self.code,
                "params": {k: v.payload() if isinstance(v, Message) else v
                           for k, v in self.params.items()}}


def payload(text: str | None) -> dict | None:
    """Key and values of a text, or None when it is just a string."""
    return text.payload() if isinstance(text, Message) else None


class ApiError(HTTPException):
    """An error for the user: answers {"detail": English, "code": …, "params": …}."""

    def __init__(self, status_code: int, message: str | Message, /, **params: object) -> None:
        self.message = message if isinstance(message, Message) else Message(message, **params)
        super().__init__(status_code, str(self.message))

    def body(self) -> dict:
        return {"detail": self.detail, **self.message.payload()}
