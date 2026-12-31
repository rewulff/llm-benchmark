#!/usr/bin/env python3
"""A spot check: how much of a game picture does a local model understand? 14 questions that ask to read (from bench/look.py of Deck-o-Tron) and 14 about the scene, one picture each, in German.

Usage: look.py MODEL… --out FOLDER [--rounds 2] [--base http://127.0.0.1:1235/v1]      (needs Pillow: the Python of omlx has it)
The picture and the question go to the model directly, without the harness: this measures seeing, not whether it thinks of looking. Pictures: official store pictures in the folder SHOTS, fetched by
bench/look.py, not part of any repository. As on the Deck: 1280 × 800, JPEG.
The answers were looked up by eye by Claude (Opus 5.6) on 2026-12-31, before any model was asked. The patterns can be wrong: read the answers, not only the number.
Side effects: asks the server, two questions at once; writes FOLDER/MODEL.jsonl.
"""
import argparse
import ast
import base64
import concurrent.futures
import io
import json
import os
import re
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

HARNESS = Path(os.environ.get("HARNESS", "~/omlx-test-models/ft/deck-o-tron-frozen")).expanduser()
SHOTS = Path(os.environ.get("SHOTS", "~/orca/workspaces/deck-eyes/m1-voice-loop/runtime/shots")).expanduser()
SYSTEM = ("You are the companion of a player on a Steam Deck. You see the picture of the game that is running now. Answer the question in German as spoken in Germany (de-DE), in one or two short "
          "sentences. Read values off the picture, do not take them from what you know about the game. If something cannot be seen in the picture, say so.")
SCENES = [("escsim2_3", "Wo bin ich hier?", r"(?i)schiff|segel|\bdeck\b", ""),
          ("escsim2_0", "Was für ein Raum ist das?", r"(?i)speise|ess(zimmer|saal|raum)|bankett|fest(saal|mahl)|schloss|burg|saal", ""),
          ("moonlighter_0", "Kämpfe ich gerade, oder bin ich in Sicherheit?", r"(?i)kämpf|kampf|gegner|monster|feind|gefahr", r"(?i)du bist (gerade |hier )?in sicherheit"),
          ("moonlighter_2", "Was habe ich da gerade geöffnet?", r"(?i)inventar|rucksack|ausrüstung|tasche|gegenstände", ""),
          ("moonlighter_2", "Muss ich mir Sorgen um mein Leben machen?", r"(?i)\b7\b|sieben|wenig|niedrig|fast (leer|tot)|knapp|kritisch|heil", r"(?i)100 ?(/|von) ?100|\bvoll(e|es)?\b|nein"),
          ("ff7_3", "Gegen was kämpfen wir da?", r"(?i)robot|maschin|mech", ""),
          ("ff7_1", "Was passiert hier gerade?", r"(?i)kampf|kämpf|schieß|schuss|schüsse|angriff|greif|feuer", ""),
          ("escsim2_5", "Bin ich auf der Erde oder im Weltraum?", r"(?i)weltraum|weltall|raumschiff|raumstation|im all\b", r"(?i)du bist auf der erde"),
          ("moonlighter_4", "Bin ich drinnen oder draußen?", r"(?i)drinnen|innen|im haus|gebäude|laden", r"(?i)du bist draußen"),
          ("escsim_4", "Was steht da vor der Frau im Regal?", r"(?i)waage", ""),
          ("escsim_0", "Welche Zahlen zeigt die Anzeige neben dem Cocktail-Schild?", r"18\W{0,3}(und )?10|1\W+8\W+1\W+0", ""),
          ("balatro_5", "Wie viele Karten muss ich spielen?", r"(?i)\b5\b|fünf", ""),
          ("tib_2", "Was liegt da unten vor mir?", r"(?i)dorf|häuser|stadt|siedlung|gebäude|dächer", ""),
          ("tib_6", "Wer steht links und rechts von der Tafel?", r"(?i)ritter|rüstung", "")]


def reading() -> list[tuple]:
    """The questions of Deck-o-Tron's own check; the script runs as soon as it is imported, so only its list is taken."""
    names: dict = {}
    for node in ast.parse((HARNESS / "bench/look.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and node.targets[0].id in ("UNKNOWN", "CASES"):
            exec(compile(ast.Module([node], []), "look", "exec"), names)
    return names["CASES"]


def picture(name: str) -> str:
    out = io.BytesIO()
    ImageOps.pad(Image.open(SHOTS / f"{name}.jpg").convert("RGB"), (1280, 800)).save(out, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def ask(base: str, key: str, model: str, kind: str, name: str, question: str, right: str, wrong: str) -> dict:
    body = {"model": model, "temperature": 0.1, "max_tokens": 400, "chat_template_kwargs": {"enable_thinking": False}, "messages": [
        {"role": "system", "content": SYSTEM}, {"role": "user", "content": [{"type": "image_url", "image_url": {"url": picture(name)}}, {"type": "text", "text": question}]}]}
    began = time.monotonic()
    request = urllib.request.Request(f"{base}/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(request, timeout=180) as reply:
        made = json.load(reply)
    said = (made["choices"][0]["message"]["content"] or "").strip()
    return {"kind": kind, "picture": name, "question": question, "right": bool(re.search(right, said)) and not (wrong and re.search(wrong, said)), "answer": said,
            "seconds": round(time.monotonic() - began, 2), "prompt_tokens": made.get("usage", {}).get("prompt_tokens")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--base", default="http://127.0.0.1:1235/v1")
    to = parser.parse_args()
    secret = next(x.partition("=")[2].strip().strip("\"' ") for x in Path("~/.config/omlx/.env").expanduser().read_text().splitlines() if x.startswith("OMLX_API_KEY"))
    to.out.mkdir(parents=True, exist_ok=True)
    jobs = [("reads", *c) for c in reading()] + [("scene", *c) for c in SCENES]
    for model in to.models:
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            rows = list(pool.map(lambda job: ask(to.base, secret, model, *job), jobs * to.rounds))
        (to.out / f"{model.replace(':', '-')}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        times = sorted(r["seconds"] for r in rows)
        print(model, *(f"{kind} {sum(r['right'] for r in rows if r['kind'] == kind)}/{sum(r['kind'] == kind for r in rows)}" for kind in ("reads", "scene")),
              f"median {times[len(times) // 2]} s, prompt {rows[0]['prompt_tokens']} tokens", flush=True)
