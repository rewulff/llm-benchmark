#!/usr/bin/env python3
"""Which tool does a sentence mean? A sentence embedding and a logistic regression, trained on the teacher's scenes, no language model.

Usage: sorter.py SCENES.jsonl… --sets testsets/dev_notes.jsonl… --out shortlist.json
Writes for every sentence of the sets the tools, the best first, for `evaluate.py --twist few --shortlist`, and prints how often the right one is among the first 1, 3 and 5.
Side effects: none but the file; the first run fetches the embedding model (MIT, 470 MB) from Hugging Face into the usual cache. CPU only, 4 threads, under a minute for 800 sentences.
Needs scikit-learn and torch; the Python of omlx has both: /opt/homebrew/Cellar/omlx/<version>/libexec/bin/python. It sees the sentence alone, not the notes and not what was said before.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from transformers import AutoModel, AutoTokenizer

FUNCTIONS = {"start": "start_game", "stop": "stop_game", "performance": "change_performance", "place": "show_place", "plugin": "decky_plugin", "self": "change_yourself", "storage": "storage_report",
             "trouble": "game_trouble", "options": "launch_options", "look": "look_at_screen", "tour": "start_tour", "undo": "undo_last_change", "nothing": "just_talk"}
SCENES = {**FUNCTIONS, "write_game": "write_note", "write_user": "write_note", "misheard": "write_note", "write_that": "write_note", "change": "change_note", "delete_one": "delete_notes",
          "delete_place": "delete_notes", "ask": "just_talk", "ask_unknown": "just_talk", "idiom": "just_talk", "chat": "just_talk"}
SETS = {**FUNCTIONS, "note_game": "write_note", "note_user": "write_note", "garbled": "write_note", "correct": "change_note", "forget_one": "delete_notes", "forget_many": "delete_notes",
        "recall": "just_talk", "recall_unknown": "just_talk", "no_request": "just_talk", "worth_noting": "just_talk", "near_miss": "just_talk"}          # the others mean different tools
parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("scenes", nargs="+", type=Path)
parser.add_argument("--sets", nargs="+", type=Path, required=True)
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--model", default="intfloat/multilingual-e5-small")
to = parser.parse_args()
torch.set_num_threads(4)
tokenizer, network = AutoTokenizer.from_pretrained(to.model), AutoModel.from_pretrained(to.model).eval()


def turns(file: Path):
    for line in file.read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        yield from case.get("turns", [case])


def embed(sentences: list[str]) -> np.ndarray:
    parts = []
    for start in range(0, len(sentences), 32):
        batch = tokenizer(["query: " + s for s in sentences[start:start + 32]], padding=True, truncation=True, max_length=96, return_tensors="pt")
        with torch.no_grad():
            hidden = network(**batch).last_hidden_state
        mask = batch["attention_mask"][..., None]
        parts.append(torch.nn.functional.normalize((hidden * mask).sum(1) / mask.sum(1), dim=1).numpy())
    return np.concatenate(parts)


known = [(t["said"], "change_performance" if t["intent"] == "first" else SCENES[t["intent"]]) for f in to.scenes for t in turns(f)
         if t["intent"] in SCENES or (t["intent"] == "first" and t.get("calls"))]          # "first" only leads up to the turn that is meant
vectors, tools = embed([s for s, _ in known]), [t for _, t in known]
folds = StratifiedKFold(5, shuffle=True, random_state=0)
share, c = max((cross_val_score(LogisticRegression(C=c, max_iter=3000, class_weight="balanced"), vectors, tools, cv=folds).mean(), c) for c in (3, 10, 30, 100, 300))
sorter = LogisticRegression(C=c, max_iter=3000, class_weight="balanced").fit(vectors, tools)
print(f"{len(known)} sentences for {len(set(tools))} tools, right in cross validation {share:.0%} (C={c})")
ranked = {}
for file in to.sets:
    asked = list(turns(file))
    for turn, chances in zip(asked, sorter.predict_proba(embed([t["said"] for t in asked])), strict=True):
        ranked[turn["said"]] = [str(sorter.classes_[i]) for i in np.argsort(-chances)]
    judged = [t for t in asked if t["intent"] in SETS]
    print(f"{file.stem}: of {len(judged)} sentences", *(f"{sum(SETS[t['intent']] in ranked[t['said']][:n] for t in judged)} among the first {n}" for n in (1, 3, 5)), sep=", ")
to.out.write_text(json.dumps(ranked, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
