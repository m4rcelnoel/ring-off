#!/usr/bin/env python3
"""Check the language files in webapp/locales against en.json.

    python3 scripts/check_locales.py

Errors (exit code 1) are things that would break or garble the app: invalid
JSON, unknown keys, wrong placeholders or tags. Missing texts are only reported,
the app shows them in English. Needs nothing but Python; CI runs it for every
pull request.
"""

import json
import os
import re
import sys
from pathlib import Path

LOCALES = Path(__file__).resolve().parents[1] / "webapp" / "locales"
SOURCE = "en"
FILE_NAME = re.compile(r"[a-z]{2,3}(-[A-Z][a-z]{3})?(-[A-Z]{2})?")
PLURAL = re.compile(r"_(zero|one|two|few|many|other)$")
PLACEHOLDER = re.compile(r"\{\w+\}")
TAG = re.compile(r"</?[A-Za-z][^>]*>")


def _no_duplicates(pairs: list) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'"{key}" appears twice in the same section')
        result[key] = value
    return result


def flatten(tree: object, prefix: str = "") -> dict[str, object]:
    if not isinstance(tree, dict):
        return {prefix[:-1]: tree}
    flat: dict[str, object] = {}
    for key, value in tree.items():
        flat.update(flatten(value, f"{prefix}{key}."))
    return flat


def load(path: Path) -> dict[str, object]:
    tree = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    if not isinstance(tree, dict):
        raise ValueError("the file must contain one JSON object")
    return flatten(tree)


def check(source: dict[str, object], texts: dict[str, object]) -> tuple[list[str], list[str]]:
    """(errors, missing keys) of one language."""
    # Languages differ in their plural forms (Polish has four, Japanese one), so
    # any form is fine where English has a plural.
    plurals = {PLURAL.sub("", k): k for k in source if k.endswith("_other")}
    errors, done = [], set()

    for key, text in texts.items():
        stem = PLURAL.sub("", key)
        original = source.get(key, source.get(plurals.get(stem, "")) if stem != key else None)
        if original is None:
            errors.append(f"{key}: unknown key, it does not exist in {SOURCE}.json")
            continue
        if not isinstance(text, str):
            errors.append(f"{key}: must be a text in quotes")
            continue
        if not text.strip():
            continue   # not translated yet
        done.add(key)

        want, have = set(PLACEHOLDER.findall(original)), set(PLACEHOLDER.findall(text))
        if stem in plurals and stem != key:
            have.add("{count}")   # "one camera" is a fine way to say it
            want.add("{count}")
        if lost := sorted(want - have):
            errors.append(f"{key}: {', '.join(lost)} is missing")
        if extra := sorted(have - want):
            errors.append(f"{key}: {', '.join(extra)} does not exist in the English text")
        if sorted(TAG.findall(text)) != sorted(TAG.findall(original)):
            tags = " ".join(TAG.findall(original)) or "none"
            errors.append(f"{key}: tags must be the same as in English ({tags})")

    missing = []
    for key in source:
        stem = PLURAL.sub("", key)
        if stem in plurals and key != stem:
            # Every language has the "other" form, the rest depends on it.
            if key.endswith("_other") and key not in done:
                missing.append(key)
        elif key not in done:
            missing.append(key)
    return errors, missing


def main(folder: Path = LOCALES) -> int:
    source = load(folder / f"{SOURCE}.json")
    in_ci = os.getenv("GITHUB_ACTIONS") == "true"
    failed = False
    summary = ["### Translations", "", "| Language | Missing texts | Errors |", "|---|---|---|"]

    for path in sorted(p for p in folder.iterdir() if not p.name.startswith(".")):
        name = path.name
        if path.suffix != ".json" or not FILE_NAME.fullmatch(path.stem):
            errors, missing = ["file name must be a language code like fr.json or pt-BR.json"], []
        else:
            try:
                errors, missing = check(source, load(path))
            except ValueError as e:   # covers JSON and encoding errors
                errors, missing = [f"not valid JSON: {e}"], []

        failed |= bool(errors)
        print(f"{name}: {len(errors)} errors, {len(missing)} of {len(source)} texts missing")
        for error in errors:
            print(f"::error file=webapp/locales/{name}::{error}" if in_ci else f"  ERROR    {error}")
        if missing and in_ci:
            print(f"::warning file=webapp/locales/{name}::"
                  f"{len(missing)} texts missing, shown in English: {', '.join(missing)}")
        elif missing:
            for key in missing:
                print(f"  missing  {key}")
        summary.append(f"| `{name}` | {len(missing)} | {len(errors)} |")

    if summary_file := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write("\n".join(summary) + "\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
