#!/usr/bin/env python3
"""Settings probe: small verifiable tasks against ONE omlx model across request-level settings.

Purpose: find a model's working point (reasoning effort, temperature) BEFORE a scored fixture
matrix. A cell is one (effort, temperature) pair. Every probe has a mechanical check, so a cell
reports pass rate, reasoning tokens, completion tokens and end-to-end seconds instead of tok/s.

Usage:
  settings_probe.py --model Inkling-2-Mini-oQ4e-mtp --efforts low,medium,high --temps 1.0 \
      --reps 3 --out results/inkling2-mini-eval-2026-11-29/settings/effort-dial

  settings_probe.py --engine splash --model mlx-community/Qwen4-35B-A3B-4bit ...

Side effects:
  - Sends chat completions to the chosen engine (--engine, default omlx on 127.0.0.1:1235;
    splash on 127.0.0.1:8010; --base-url overrides). On omlx the first request LOADS the model
    if it is not loaded; in the shared pool that can evict another model or be rejected with 507.
    The API key goes only into the Authorization header, never into calls.jsonl or summary.json.
  - Runs model-written Python from the code probes in a throwaway temp directory
    (python -I, 10 s timeout). The code is not sandboxed beyond that.
  - Writes <out>/calls.jsonl (one line per request, appended) and <out>/summary.json.
  - Changes NO server-side model settings; effort and sampling go with each request.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engines  # noqa: E402

BASE = engines.ENGINES["omlx"]["base_url"]


def api_key(engine="omlx"):
    return engines.api_key(engine)


# --------------------------------------------------------------------------------------------
# Probes. Each: id, kind, messages, optional tools, max_tokens, check(result) -> (ok, detail).
# --------------------------------------------------------------------------------------------

def _last_code_block(text):
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text or "", flags=re.S)
    return blocks[-1] if blocks else (text or "")


def _run_python_check(solution_src, check_src):
    """Runs check_src against solution_src in a temp dir. Returns (ok, detail)."""
    with tempfile.TemporaryDirectory(prefix="settings-probe-") as tmp:
        sol = Path(tmp) / "solution.py"
        chk = Path(tmp) / "check.py"
        sol.write_text(solution_src)
        chk.write_text(
            "import importlib.util, sys\n"
            f"spec = importlib.util.spec_from_file_location('solution', {str(sol)!r})\n"
            "solution = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(solution)\n" + check_src + "\nprint('CHECK-OK')\n")
        try:
            proc = subprocess.run([sys.executable, "-I", str(chk)], cwd=tmp, capture_output=True,
                                  text=True, timeout=10, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return False, "check timed out (10 s)"
        if proc.returncode == 0 and "CHECK-OK" in proc.stdout:
            return True, "tests pass"
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-1:] or ["no output"]
        return False, tail[0][:160]


def check_arith(res):
    nums = re.findall(r"\d[\d.,']*", res["content"])
    norm = [re.sub(r"[.,']", "", n) for n in nums]
    return ("4003" in norm[-2:] if norm else False), f"numbers={norm[-3:]}"


def check_logic(res):
    letters = re.sub(r"[^A-E]", "", re.sub(r"[a-z]", "", res["content"]))
    return letters.endswith("CDABE") or "CDABE" in letters, f"letters={letters[-12:]}"


MERGE_CHECK = """
f = solution.merge_intervals
assert f([]) == []
assert f([[1, 3]]) == [[1, 3]]
assert f([[1, 3], [2, 6], [8, 10], [15, 18]]) == [[1, 6], [8, 10], [15, 18]]
assert f([[1, 2], [2, 3]]) == [[1, 3]], 'touching intervals must merge'
assert f([[8, 10], [1, 3], [2, 6]]) == [[1, 6], [8, 10]], 'input may be unsorted'
assert f([[1, 10], [2, 3], [4, 5]]) == [[1, 10]], 'contained intervals'
src = [[5, 7], [1, 2]]
f(src)
assert src == [[5, 7], [1, 2]], 'input must not be mutated'
"""


def check_code(res):
    return _run_python_check(_last_code_block(res["content"]), MERGE_CHECK)


BUGGY = '''def rolling_mean(values, window, out=[]):
    """Return the list of means of every full window of size `window`."""
    for i in range(len(values) - window):
        chunk = values[i:i + window]
        out.append(sum(chunk) // window)
    return out
'''
DEBUG_CHECK = """
f = solution.rolling_mean
assert f([1, 2, 3, 4], 2) == [1.5, 2.5, 3.5]
assert f([1, 2, 3, 4], 2) == [1.5, 2.5, 3.5], 'second call must not see results of the first'
assert f([2, 4], 2) == [3.0]
assert f([5], 2) == []
assert f([1, 2, 3], 1) == [1.0, 2.0, 3.0]
"""


def check_debug(res):
    return _run_python_check(_last_code_block(res["content"]), DEBUG_CHECK)


# The check covers only corrections that standard written German leaves no choice about.
# "wegen dem" (colloquial dative) stays in the text as a distractor and is not graded.
GERMAN_SRC = ("Ich weiss das der Bericht, wegen dem schlechten Wetter verspätet eintrifft und bitte "
              "deshalb um Geduld. Die Ergebnisse die wir gestern besprochen haben sind dem "
              "Kunde bereits bekannt.")
GERMAN_MUST = ["weiß, dass der Bericht", "Die Ergebnisse, die wir gestern besprochen haben, sind",
               "dem Kunden bereits"]
GERMAN_MUST_NOT = ["Bericht, wegen"]


def check_german(res):
    text = res["content"]
    missing = [m for m in GERMAN_MUST if m not in text]
    kept = [m for m in GERMAN_MUST_NOT if m in text]
    ok = not missing and not kept
    return ok, ("all corrections" if ok else f"missing: {missing} still wrong: {kept}")


STOCK_TOOL = [{"type": "function", "function": {
    "name": "get_stock", "description": "Return the number of units in stock for one SKU.",
    "parameters": {"type": "object", "properties": {
        "sku": {"type": "string", "description": "Stock keeping unit, e.g. B-2207"},
        "warehouse": {"type": "string", "enum": ["north", "south"]}},
        "required": ["sku", "warehouse"]}}}]


def check_tool(res):
    calls = res["tool_calls"]
    if len(calls) != 1:
        return False, f"{len(calls)} tool calls, content={res['content'][:60]!r}"
    try:
        args = json.loads(calls[0]["arguments"])
    except (json.JSONDecodeError, TypeError) as exc:
        return False, f"arguments are not JSON: {exc}"
    ok = calls[0]["name"] == "get_stock" and args == {"sku": "A-1042", "warehouse": "south"}
    return ok, f"{calls[0]['name']}({args})"


def check_tool_answer(res):
    return ("37" in res["content"] and not res["tool_calls"]), f"content={res['content'][:80]!r}"


PROBES = [
    {"id": "arith", "kind": "trivial", "max_tokens": 4096, "check": check_arith, "messages": [
        {"role": "user", "content": "A crate holds 12 bottles. A pallet holds 48 crates. 7 pallets "
         "are delivered and 29 bottles break. How many intact bottles are there? "
         "Answer with the number only."}]},
    {"id": "logic", "kind": "reasoning", "max_tokens": 8192, "check": check_logic, "messages": [
        {"role": "user", "content": "Five tasks A, B, C, D, E run one after another. C runs before "
         "A. E runs directly after B. D is neither first nor last. A is third. B is not first. "
         "Give the order as five letters, nothing else."}]},
    {"id": "code", "kind": "code", "max_tokens": 8192, "check": check_code, "messages": [
        {"role": "user", "content": "Write a Python function merge_intervals(intervals) that takes "
         "a list of [start, end] lists (possibly unsorted) and returns a new sorted list in which "
         "overlapping AND touching intervals are merged ([1,2] and [2,3] become [1,3]). Do not "
         "modify the input. Reply with one python code block and nothing else."}]},
    {"id": "debug", "kind": "debug", "max_tokens": 8192, "check": check_debug, "messages": [
        {"role": "user", "content": "This function is wrong in more than one way:\n\n```python\n"
         + BUGGY + "```\n\nExpected: rolling_mean([1, 2, 3, 4], 2) == [1.5, 2.5, 3.5] on every "
         "call, and rolling_mean([2, 4], 2) == [3.0]. Fix it. Reply with one python code block "
         "containing the corrected function and nothing else."}]},
    {"id": "german", "kind": "german", "max_tokens": 4096, "check": check_german, "messages": [
        {"role": "user", "content": "Korrigiere alle Rechtschreib-, Grammatik- und Kommafehler im "
         "folgenden Text. Ändere sonst nichts und gib nur den korrigierten Text aus.\n\n"
         + GERMAN_SRC}]},
    # Same text and check as "german", but the variety is named: without it, Qwen4 kept "weiss"
    # as valid Swiss spelling under "change nothing else" (2026-12-05). Not part of "all".
    {"id": "german-de", "kind": "german", "max_tokens": 4096, "check": check_german,
     "extra_only": True, "messages": [
        {"role": "user", "content": "Der folgende Text stammt aus Deutschland. Korrigiere alle "
         "Rechtschreib-, Grammatik- und Kommafehler nach der amtlichen deutschen Rechtschreibung "
         "(Deutschland, nicht Schweiz). Ändere sonst nichts und gib nur den korrigierten Text "
         "aus.\n\n" + GERMAN_SRC}]},
    {"id": "tool", "kind": "tool", "max_tokens": 4096, "check": check_tool, "tools": STOCK_TOOL,
     "messages": [{"role": "user", "content": "Wie viele Einheiten von SKU A-1042 liegen im "
                   "Lager Süd?"}]},
    {"id": "tool-answer", "kind": "tool", "max_tokens": 4096, "check": check_tool_answer,
     "tools": STOCK_TOOL, "messages": [
         {"role": "user", "content": "Wie viele Einheiten von SKU A-1042 liegen im Lager Süd?"},
         {"role": "assistant", "content": "", "tool_calls": [{
             "id": "call_1", "type": "function", "function": {
                 "name": "get_stock",
                 "arguments": "{\"sku\": \"A-1042\", \"warehouse\": \"south\"}"}}]},
         {"role": "tool", "tool_call_id": "call_1", "name": "get_stock",
          "content": "{\"sku\": \"A-1042\", \"warehouse\": \"south\", \"units\": 37}"}]},
]


def select_probes(spec):
    """'all' = the original probe set (probes marked extra_only are left out); else a comma list."""
    if spec == "all":
        return [p for p in PROBES if not p.get("extra_only")]
    wanted = spec.split(",")
    return [p for p in PROBES if p["id"] in wanted]


# --------------------------------------------------------------------------------------------
# One streamed request
# --------------------------------------------------------------------------------------------

def request(model, probe, effort, temperature, effort_via="ctk", extra_body=None, timeout=1800,
            endpoint=None):
    """Streams one chat completion. Returns a dict with content, reasoning, tool calls, timings.

    endpoint: engines.endpoint(...) dict; None means omlx on its default address."""
    endpoint = endpoint or engines.endpoint("omlx")
    body = {"model": model, "messages": probe["messages"], "max_tokens": probe["max_tokens"],
            "stream": True, "stream_options": {"include_usage": True}}
    if temperature is not None:
        body["temperature"] = temperature
    if probe.get("tools"):
        body["tools"] = probe["tools"]
    if effort is not None:
        if effort_via == "ctk":
            body["chat_template_kwargs"] = {"reasoning_effort": effort}
        else:
            body["reasoning_effort"] = effort
    body.update(extra_body or {})
    req = urllib.request.Request(
        endpoint["base_url"] + "/v1/chat/completions", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {engines.api_key(endpoint['engine'])}"})
    res = {"content": "", "reasoning": "", "tool_calls": [], "finish_reason": None, "usage": {},
           "t_first_reasoning": None, "t_first_content": None, "error": None}
    calls = {}
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                ev = json.loads(data)
                if ev.get("error"):  # in-stream error (e.g. omlx Metal OOM mid-prefill)
                    err = ev["error"]
                    res["error"] = "stream error: " + str(err.get("message") if isinstance(err, dict) else err)[:300]
                    break
                if ev.get("usage"):
                    res["usage"] = ev["usage"]
                for ch in ev.get("choices") or []:
                    delta = ch.get("delta") or {}
                    now = time.monotonic() - t0
                    r = delta.get("reasoning_content") or delta.get("reasoning") or ""
                    if r:
                        res["reasoning"] += r
                        res["t_first_reasoning"] = res["t_first_reasoning"] or now
                    if delta.get("content"):
                        res["content"] += delta["content"]
                        res["t_first_content"] = res["t_first_content"] or now
                    for tc in delta.get("tool_calls") or []:
                        slot = calls.setdefault(tc.get("index", 0), {"name": "", "arguments": ""})
                        fn = tc.get("function") or {}
                        slot["name"] += fn.get("name") or ""
                        slot["arguments"] += fn.get("arguments") or ""
                        res["t_first_content"] = res["t_first_content"] or now
                    if ch.get("finish_reason"):
                        res["finish_reason"] = ch["finish_reason"]
    except urllib.error.HTTPError as exc:
        res["error"] = f"HTTP {exc.code}: {exc.read()[:300].decode('utf-8', 'replace')}"
    except Exception as exc:  # a broken stream is a result, not a crash of the whole matrix
        res["error"] = f"{type(exc).__name__}: {exc}"
    if res["error"] is None and res["finish_reason"] is None:
        res["error"] = "stream ended without finish_reason (server aborted the request?)"
    res["wall_s"] = round(time.monotonic() - t0, 2)
    res["tool_calls"] = [calls[i] for i in sorted(calls)]
    return res


def reasoning_tokens(res):
    """Server-reported reasoning tokens; falls back to a chars/4 estimate, marked as such."""
    u = res.get("usage") or {}
    n = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if n is None:
        n = u.get("reasoning_tokens")
    if n is not None:
        return n, "server"
    return (len(res.get("reasoning") or "") // 4), "estimate(chars/4)"


def summarize(rows):
    """Aggregates call rows per (effort, temperature) cell and per probe."""
    cells = {}
    for r in rows:
        key = (str(r["effort"]), r["temperature"])
        c = cells.setdefault(key, {"n": 0, "passed": 0, "capped": 0, "errors": 0, "wall_s": 0.0,
                                   "reasoning_tokens": 0, "completion_tokens": 0, "probes": {}})
        c["n"] += 1
        c["passed"] += bool(r["ok"])
        c["capped"] += r["finish_reason"] == "length"
        c["errors"] += bool(r["error"])
        c["wall_s"] += r["wall_s"]
        c["reasoning_tokens"] += r["reasoning_tokens"] or 0
        c["completion_tokens"] += r["completion_tokens"] or 0
        p = c["probes"].setdefault(r["probe"], {"n": 0, "passed": 0, "wall_s": 0.0})
        p["n"] += 1
        p["passed"] += bool(r["ok"])
        p["wall_s"] += r["wall_s"]
    return cells


def print_table(cells, probe_ids):
    head = ["effort", "temp", "pass", "capped", "err", "sum s", "reason tok", "compl tok"] + probe_ids
    print("| " + " | ".join(head) + " |")
    print("|" + "---|" * len(head))
    for (effort, temp), c in cells.items():
        per = []
        for pid in probe_ids:
            p = c["probes"].get(pid)
            per.append(f"{p['passed']}/{p['n']} {p['wall_s'] / p['n']:.0f}s" if p else "-")
        print(f"| {effort} | {temp} | {c['passed']}/{c['n']} | {c['capped']} | {c['errors']} | "
              f"{c['wall_s']:.0f} | {c['reasoning_tokens']} | {c['completion_tokens']} | "
              + " | ".join(per) + " |")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Probe one model (omlx or splash) across reasoning effort and temperature "
                    "with mechanically checked tasks.",
        epilog="Side effects: sends requests to the chosen engine; on omlx the first request loads "
               "the model (shared pool: may evict or get 507). Runs model-written Python in a temp "
               "dir (python -I, 10 s timeout), appends to <out>/calls.jsonl and rewrites "
               "<out>/summary.json. Changes no server settings. The API key is never written.")
    ap.add_argument("--model", required=True, help="model id as the engine names it")
    ap.add_argument("--engine", choices=sorted(engines.ENGINES), default="omlx",
                    help="omlx (127.0.0.1:1235) or splash (127.0.0.1:8010)")
    ap.add_argument("--base-url", default=None, help="override the engine's default base URL")
    ap.add_argument("--efforts", default="default",
                    help="Comma list of reasoning_effort values; 'default' sends none. "
                         "Numbers are sent as floats (template accepts 0.0-0.99).")
    ap.add_argument("--temps", default="default",
                    help="Comma list of temperatures; 'default' sends none (server setting).")
    ap.add_argument("--probes", default="all", help="Comma list of probe ids, or 'all'")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--effort-via", choices=["ctk", "top"], default="ctk",
                    help="ctk: chat_template_kwargs.reasoning_effort; top: top-level reasoning_effort")
    ap.add_argument("--extra-body", default="", help="JSON object merged into every request body")
    ap.add_argument("--out", required=True, help="Output directory (created if missing)")
    ap.add_argument("--list-probes", action="store_true", help="Print probe ids and exit")
    args = ap.parse_args(argv)

    if args.list_probes:
        for p in PROBES:
            print(f"{p['id']}\t{p['kind']}")
        return 0

    probes = select_probes(args.probes)
    unknown = set(args.probes.split(",")) - {p["id"] for p in PROBES} - {"all"}
    if unknown:
        ap.error(f"unknown probes: {sorted(unknown)}")

    def parse(v):
        if v == "default":
            return None
        try:
            return float(v)
        except ValueError:
            return v

    efforts = [parse(e) for e in args.efforts.split(",")]
    temps = [parse(t) for t in args.temps.split(",")]
    extra = json.loads(args.extra_body) if args.extra_body else {}
    ep = engines.endpoint(args.engine, args.base_url)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with open(out / "calls.jsonl", "a") as fh:
        for effort in efforts:
            for temp in temps:
                for rep in range(1, args.reps + 1):
                    for probe in probes:
                        res = request(args.model, probe, effort, temp, args.effort_via, extra,
                                      endpoint=ep)
                        ok, detail = (False, res["error"]) if res["error"] else probe["check"](res)
                        rtok, rsrc = reasoning_tokens(res)
                        row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "model": args.model, "engine": ep["engine"],
                               "base_url": ep["base_url"],
                               "probe": probe["id"], "kind": probe["kind"],
                               "effort": "default" if effort is None else effort,
                               "temperature": "default" if temp is None else temp, "rep": rep,
                               "ok": ok, "detail": detail, "error": res["error"],
                               "finish_reason": res["finish_reason"], "wall_s": res["wall_s"],
                               "t_first_reasoning": res["t_first_reasoning"],
                               "t_first_content": res["t_first_content"],
                               "reasoning_tokens": rtok, "reasoning_tokens_source": rsrc,
                               "prompt_tokens": res["usage"].get("prompt_tokens"),
                               "completion_tokens": res["usage"].get("completion_tokens"),
                               "usage": res["usage"], "extra_body": extra,
                               "content": res["content"], "reasoning": res["reasoning"],
                               "tool_calls": res["tool_calls"]}
                        rows.append(row)
                        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                        fh.flush()
                        print(f"[{datetime.now():%H:%M:%S}] effort={row['effort']} T={row['temperature']} "
                              f"rep={rep} {probe['id']:<11} {'PASS' if ok else 'FAIL'} {res['wall_s']:>6.1f}s "
                              f"reason={rtok} compl={row['completion_tokens']} fin={res['finish_reason']} "
                              f"| {str(detail)[:90]}", flush=True)
    cells = summarize(rows)
    (out / "summary.json").write_text(json.dumps(
        {"model": args.model, "engine": ep["engine"], "base_url": ep["base_url"],
         "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "effort_via": args.effort_via, "extra_body": extra, "reps": args.reps,
         "cells": [{"effort": k[0], "temperature": k[1], **v} for k, v in cells.items()]}, indent=2))
    print()
    print_table(cells, [p["id"] for p in probes])
    return 0


if __name__ == "__main__":
    sys.exit(main())
