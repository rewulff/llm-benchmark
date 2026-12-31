#!/usr/bin/env python3
"""Does the training data contain anything of the tests? Exits with 1 if it does. Run it before every training.

Usage: leakcheck.py TRAIN.jsonl… [--limit 0.6]      records in the chat form, or cases like our test sets
       leakcheck.py --self                          compares the sets with each other
Only reads. Looks for reserved games, reserved wordings, reserved intents (only in records that name their "intent"), the same number or code of three digits and more, and for sentences that are nearly the same:
the share of common pieces of four letters, after numbers are made equal. A sentence of the instructions that stands in many records is not compared.
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent / "testsets"
SAID = re.compile(r'The user says now: "(.*)"', re.S)


def pieces(text: str) -> set[str]:
    text = re.sub(r"\W+", " ", re.sub(r"\d+", "0", text.casefold())).strip()
    return {text[i:i + 4] for i in range(max(1, len(text) - 3))}


def alike(a: set[str], b: set[str]) -> float:
    return len(a & b) / max(1, len(a | b))


def sentences(record: dict) -> list[str]:
    """What the user says, and the notes: of a case as in our sets, or of a training record in the chat form."""
    if "messages" in record:
        out = []
        for m in record["messages"]:
            if m["role"] == "user" and isinstance(m["content"], str):
                out += SAID.findall(m["content"]) or [m["content"].split("\n(")[0].rpartition("\n\n")[2]]
        return out
    turns = record.get("turns") or [record]
    return [t["said"] for t in turns] + [n["ref"] for t in turns for n in t.get("new", [])] + [text for text, _ in record.get("before", [])]


def read(file: Path) -> list[dict]:
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("train", nargs="*", type=Path)
    parser.add_argument("--limit", type=float, default=0.6)
    parser.add_argument("--self", action="store_true")
    to = parser.parse_args()
    if not to.train and not to.self:
        parser.error("name the training data, or --self")
    rules = json.loads((HERE / "reserved.json").read_text(encoding="utf-8"))
    tests = {file.stem: [s for r in read(file) for s in sentences(r)] for file in sorted(HERE.glob("*.jsonl"))}
    known = [(name, s, pieces(s)) for name, texts in tests.items() for s in dict.fromkeys(texts)]
    found = 0

    def tell(kind: str, text: str, other: str) -> None:
        nonlocal found
        found += 1
        print(f"{kind}: {text!r}  ~  {other}")
    if to.self:
        for name, text, a in known:
            for other, second, b in known:
                if name.split("_")[0] < other.split("_")[0] and alike(a, b) >= to.limit:
                    tell("nearly the same", text, f"{other}: {second!r}")
    games = [g for group in rules["games"].values() for g in group]
    names = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, games)) + r")(?!\w)", re.I)
    wordings = re.compile("|".join(rules["wordings"]), re.I)
    codes = {c for texts in tests.values() for s in texts for c in re.findall(r"\d{3,}", s)}
    count = 0
    for file in to.train:
        for number, record in enumerate(read(file), 1):
            count += 1
            if hit := names.search(json.dumps(record, ensure_ascii=False)):
                tell(f"{file.name}:{number} reserved game", hit[0], "reserved.json")
            for intent in {record.get("intent"), *(t.get("intent") for t in record.get("turns", []))} & set(rules["intents"]):
                tell(f"{file.name}:{number} reserved intent", intent, "reserved.json")
            for text in sentences(record):
                if hit := wordings.search(text):
                    tell(f"{file.name}:{number} reserved wording", text, hit[0])
                if hit := codes & set(re.findall(r"\d{3,}", text)):
                    tell(f"{file.name}:{number} number of a test", text, ", ".join(sorted(hit)))
                mine = pieces(text)
                score, name, near = max(((alike(mine, p), n, s) for n, s, p in known), default=(0, "", ""))
                if score >= to.limit:
                    tell(f"{file.name}:{number} nearly the same ({score:.2f})", text, f"{name}: {near!r}")
    print(f"{'sets against each other' if to.self else f'{count} records'}: {found} findings, {len(known)} sentences of the tests, limit {to.limit}")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())
