#!/usr/bin/env python3
"""How fast is a server with our own work: writing scenes (short prompt) and choosing (long prompt), several requests at once.

Usage: speed.py URL MODEL [--key-file FILE] [--jobs 4] [--count 16] [--answered FILE.jsonl]       FILE: from evaluate.py --keep-choices, its prompts are used for "choose"
Side effects: asks that server 2 x COUNT questions after two to warm up; writes nothing. The same questions in the same order for every server, in a fixed form of answer.
Reported: tokens written per second by all requests together, and answers per minute. Thinking counts as written.
"""
import argparse
import concurrent.futures
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import make_data as data  # noqa: E402

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("url")
parser.add_argument("model")
parser.add_argument("--key-file", type=Path)
parser.add_argument("--jobs", type=int, default=4)
parser.add_argument("--count", type=int, default=16)
parser.add_argument("--answered", type=Path)
to = parser.parse_args()
KEY = next((x.partition("=")[2].strip().strip("\"' ") for x in to.key_file.expanduser().read_text().splitlines() if "KEY=" in x), "") if to.key_file else ""


def ask(body: dict) -> tuple[int, int, bool]:
    headers = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {KEY}"} if KEY else {})
    with urllib.request.urlopen(urllib.request.Request(f"{to.url}/chat/completions", json.dumps(body | {"model": to.model}).encode(), headers), timeout=300) as reply:
        answer = json.load(reply)
    try:
        json.loads(answer["choices"][0]["message"]["content"])
        whole = True
    except (ValueError, TypeError):
        whole = False
    return answer["usage"]["prompt_tokens"], answer["usage"]["completion_tokens"], whole


def scene_body(number: int) -> dict:
    fields = data.closed({"notes": {"type": "array", "minItems": 2, "maxItems": 2, "items": data.closed({"text": {"type": "string", "maxLength": 170}, "about": {"enum": ["game", "user"]}})},
                          "said": {"type": "string", "maxLength": 170}, "exact": {"type": "array", "minItems": 1, "maxItems": 2, "items": {"type": "string", "maxLength": 30}}})
    task = data.KINDS["write_game"][1].format(thing=data.THINGS[number % len(data.THINGS)], tone=data.TONES[number % len(data.TONES)], trait="")
    return {"temperature": 0.8, "max_tokens": 1500, "response_format": {"type": "json_schema", "json_schema": {"name": "scene", "strict": True, "schema": fields}},
            "messages": [{"role": "system", "content": data.SYSTEM.format(language=data.LANGUAGES["de-DE"], more=data.MORE["exact"])},
                         {"role": "user", "content": f"The running game: {data.GAMES[number % len(data.GAMES)]}. Notes on the list before: two.\n{task}"}]}


def choose_bodies() -> list[dict]:
    if not to.answered:
        return []
    rows = [json.loads(line) for line in to.answered.read_text(encoding="utf-8").splitlines()][1:]
    schema = {"type": "object", "properties": {"tool": {"type": "string"}, "arguments": {"type": "object"}}, "required": ["tool", "arguments"]}
    return [{"temperature": 0.1, "max_tokens": 1500, "messages": r["choices"][0]["messages"], "response_format": {"type": "json_schema", "json_schema": {"name": "call", "schema": schema}}}
            for r in rows if r.get("choices")][:to.count]


ask(scene_body(100)), ask(scene_body(101))
for name, bodies in (("scenes", [scene_body(n) for n in range(to.count)]), ("choose", choose_bodies())):
    if not bodies:
        continue
    began = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(to.jobs) as pool:
        done = list(pool.map(ask, bodies))
    took = time.monotonic() - began
    print(f"{name}: {len(done)} answers, {to.jobs} at once, prompt {sum(d[0] for d in done) // len(done)} tokens, written {sum(d[1] for d in done) // len(done)} each | "
          f"{sum(d[1] for d in done) / took:.0f} tokens/s together, {60 * len(done) / took:.1f} answers a minute, whole JSON {sum(d[2] for d in done)}/{len(done)}, {took:.0f} s", flush=True)
