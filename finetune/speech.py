#!/usr/bin/env python3
"""How well formed are the spoken answers? evaluate.py judges what happens to the notes and whether the figure is right; a model can win there and still talk nonsense (the first trial did).

Usage: speech.py RESULTS_FOLDER…          one line per model, from the MODEL-WAY-SET.jsonl files of evaluate.py
Counts only what needs no taste: nothing said, the user's own sentence said back, five or more words in a row out of our instruction (its examples included). Good German, wit and truth are not judged.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

import evaluate  # noqa: F401  (puts the frozen harness on the path)
from deckotron.companion import LOCALES

IN_A_ROW = 5


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def texts(what) -> list[str]:
    return [what] if isinstance(what, str) else [t for part in (what.values() if isinstance(what, dict) else what if isinstance(what, list) else ()) for t in texts(part)]


def rows_of(some: list[str]) -> set[tuple]:
    return {tuple(w[i:i + IN_A_ROW]) for w in some for i in range(len(w) - IN_A_ROW + 1)}


INSTRUCTION = rows_of([words(t) for locale in LOCALES.values() for t in texts(locale)])


def parts(answer: str) -> tuple[str, str]:
    """What is said and what the bubble shows, from the tags or from the JSON form."""
    if answer.lstrip().startswith("{"):
        try:
            made = json.loads(answer)
            return str(made.get("say", "")).strip(), str(made.get("show", "")).strip()
        except ValueError:
            return "", ""
    return tuple((re.search(rf"<{tag}>(.*?)</{tag}>", answer, re.S) or ["", ""])[1].strip() for tag in ("say", "show"))


def flaws(answer: str, said: str) -> list[str]:
    say, show = parts(answer)
    spoken, asked = words(say), set(words(said))
    found = []
    if not spoken:
        found.append("nothing said")
    elif len(spoken) > 2 and len(set(spoken) & asked) >= 0.8 * len(set(spoken)):
        found.append("said back")
    if rows_of([spoken]) & INSTRUCTION:
        found.append("instruction said")
    if rows_of([words(show)]) & INSTRUCTION:
        found.append("instruction shown")
    return found


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for folder in map(Path, sys.argv[1:]):
        models: dict[str, list] = {}
        for file in sorted(folder.glob("*.jsonl")):
            models.setdefault(re.sub(r"-(dev|final)_(notes|talks)$", "", file.stem), []).extend(json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()[1:])
        for model, rows in models.items():
            rows = [r for r in rows if r.get("answer")]
            count = Counter(flaw for r in rows for flaw in flaws(r["answer"], r["said"]))
            clean = sum(not flaws(r["answer"], r["said"]) for r in rows)
            print(f"{model[-48:]:48} well formed {clean}/{len(rows)}   " + ", ".join(f"{k} {v}" for k, v in sorted(count.items())))
