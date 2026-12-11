#!/usr/bin/env python3
"""Engine-neutral speed and memory cells for the Splash vs omlx A/B (plans/splash-vs-omlx-ab.md).

Everything is measured on the client side, the same way for every engine: time to first token
(reasoning or content), prefill tok/s (prompt tokens / TTFT), decode tok/s (completion tokens /
time after the first token) and, with --concurrency 2, the combined tok/s of the batch. The
engine process footprint is sampled once per second during each cell; the peak is reported.

A cell is (task, context size, concurrency). Every request starts with a unique run line, so no
engine can serve it from a prefix cache: every number is a cold prefill.

Usage:
  run_engine_ab.py --engine splash --model mlx-community/Qwen4-35B-A3B-4bit --label S1 \
      --contexts 0,4000,32000,64000 --concurrency 1,2 --reps 3 --out results/splash-vs-omlx-<date>

Side effects:
  - Sends chat completions to the chosen engine (default addresses: omlx 127.0.0.1:1235,
    splash 127.0.0.1:8010). On omlx the first request LOADS the model (shared pool: may evict
    another model or get 507). Changes no server settings and calls no admin API.
  - Reads the footprint of the engine process (pgrep omlx-server / splash, or --pid).
  - Appends to <out>/<label>/cells.jsonl. The API key is never written.
"""
import argparse
import json
import re
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engines  # noqa: E402
import settings_probe as sp  # noqa: E402
from run_context_memory import filler  # noqa: E402

TASKS = {
    "prose": "Explain in continuous prose how a plate heat exchanger works. Write at least 600 words "
             "and do not stop earlier.",
    "code": "Write a complete single-file HTML template with embedded CSS for an online shop that "
            "sells phone cases, in the style of a large electronics brand's store page.",
}
# Vendor thinking values for Qwen4 (model card); sent with every request so both engines get the same.
DEFAULT_SAMPLING = {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "presence_penalty": 0.0,
                    "repetition_penalty": 1.0}
PROCESS = {"omlx": "omlx-server", "splash": "splash"}


def footprint_gb(pid):
    out = subprocess.run(["footprint", "-f", "bytes", str(pid)], capture_output=True, text=True).stdout
    m = re.search(r"phys_footprint: (\d+)", out)
    return round(int(m.group(1)) / 1e9, 2) if m else None


def engine_pid(engine):
    out = subprocess.run(["pgrep", "-x", PROCESS[engine]], capture_output=True, text=True).stdout.split()
    return int(out[0]) if out else None


def build_prompt(task, context_tokens):
    run_line = f"Run {uuid.uuid4()}."
    if not context_tokens:
        return f"{run_line}\n\n{TASKS[task]}"
    return (f"{run_line}\n\n{filler(context_tokens, seed=uuid.uuid4().int % 10**9)}\n\n"
            f"The log above is background only. Task: {TASKS[task]}")


def metrics(res):
    u = res.get("usage") or {}
    firsts = [t for t in (res["t_first_reasoning"], res["t_first_content"]) if t is not None]
    ttft = min(firsts) if firsts else None
    ptok, ctok = u.get("prompt_tokens"), u.get("completion_tokens")
    decode_s = res["wall_s"] - ttft if ttft is not None else None
    return {"ttft_s": round(ttft, 2) if ttft is not None else None,
            "prompt_tokens": ptok, "completion_tokens": ctok,
            "prefill_tps": round(ptok / ttft, 1) if ptok and ttft else None,
            "decode_tps": round(ctok / decode_s, 1) if ctok and decode_s and decode_s > 0 else None,
            "wall_s": res["wall_s"], "finish_reason": res["finish_reason"], "error": res["error"]}


def run_cell(ep, model, task, ctx, conc, effort, max_tokens, sampling, pid):
    peak = {"v": None}
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            v = footprint_gb(pid) if pid else None
            if v is not None and (peak["v"] is None or v > peak["v"]):
                peak["v"] = v
            stop.wait(1.0)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    probe = lambda: {"messages": [{"role": "user", "content": build_prompt(task, ctx)}],
                     "max_tokens": max_tokens}
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=conc) as pool:
        results = list(pool.map(lambda _: sp.request(model, probe(), effort, sampling.get("temperature"),
                                                     "top", {k: v for k, v in sampling.items()
                                                             if k != "temperature"},
                                                     endpoint=ep),
                                range(conc)))
    batch_s = time.monotonic() - t0
    stop.set()
    sampler.join()
    per = [metrics(r) for r in results]
    total = sum(m["completion_tokens"] or 0 for m in per)
    return {"per_request": per, "batch_s": round(batch_s, 2),
            "combined_tps": round(total / batch_s, 1) if batch_s else None,
            "peak_footprint_gb": peak["v"]}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Client-side speed and memory cells, identical for omlx and splash.",
        epilog="Side effects: sends requests to the chosen engine (omlx loads the model on first "
               "request; shared pool), reads the engine process footprint, appends to "
               "<out>/<label>/cells.jsonl. No server settings, no admin API. The API key is never written.")
    ap.add_argument("--engine", choices=sorted(engines.ENGINES), required=True)
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True, help="cell group name, e.g. E1, E2, S1")
    ap.add_argument("--tasks", default="prose,code")
    ap.add_argument("--contexts", default="0,4000,32000", help="filler tokens before the task")
    ap.add_argument("--concurrency", default="1", help="comma list, e.g. 1,2")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--effort", default="high", help="reasoning_effort sent top-level; 'default' sends none")
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--sampling", default=json.dumps(DEFAULT_SAMPLING),
                    help="JSON object of sampling fields sent with every request")
    ap.add_argument("--pid", type=int, default=None, help="engine process for footprint (default: pgrep)")
    ap.add_argument("--no-footprint", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    ep = engines.endpoint(args.engine, args.base_url)
    sampling = json.loads(args.sampling)
    effort = None if args.effort == "default" else args.effort
    pid = None if args.no_footprint else (args.pid or engine_pid(args.engine))
    out = Path(args.out) / args.label
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "cells.jsonl", "a") as fh:
        for task in args.tasks.split(","):
            for ctx in (int(c) for c in args.contexts.split(",")):
                for conc in (int(c) for c in args.concurrency.split(",")):
                    for rep in range(1, args.reps + 1):
                        cell = run_cell(ep, args.model, task, ctx, conc, effort, args.max_tokens,
                                        sampling, pid)
                        row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "label": args.label, "engine": ep["engine"], "base_url": ep["base_url"],
                               "model": args.model, "task": task, "context": ctx, "concurrency": conc,
                               "rep": rep, "effort": args.effort, "sampling": sampling,
                               "max_tokens": args.max_tokens, **cell}
                        fh.write(json.dumps(row) + "\n")
                        fh.flush()
                        d = [m["decode_tps"] for m in cell["per_request"]]
                        print(f"[{datetime.now():%H:%M:%S}] {args.label} {task:<5} ctx={ctx:>6} "
                              f"conc={conc} rep={rep} decode={d} combined={cell['combined_tps']} "
                              f"ttft={[m['ttft_s'] for m in cell['per_request']]} "
                              f"peak={cell['peak_footprint_gb']} GB "
                              f"err={[m['error'] for m in cell['per_request'] if m['error']]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
