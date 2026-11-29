#!/usr/bin/env python3
"""Decode-throughput cells for Inkling 2 Mini on omlx: which server setting moves tok/s?

Each cell PUTs a set of model settings (MTP, LoopCD, FP16 activations), then streams a prose
and a code prompt `--reps` times. Reported per cell: server-side generation tok/s, prefill tok/s,
TTFT and the MTP evidence from the server log (tokens per cycle, acceptance, parked requests).
A cell whose settings do not read back as requested is skipped, not measured.

Side effects:
  - Changes server-side settings of --model through the admin API (engine fields trigger a
    model reload) and leaves the LAST cell's settings in place unless --restore is given.
  - Loads the model (shared pool: may evict another model or get 507).
  - Writes <out>/cells.jsonl (appended) and prints a table.
"""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings_probe as sp  # noqa: E402
from run_070_throughput import Admin, CODE_PROMPT, PROMPT, logsize, server_log_path  # noqa: E402

BASELINE = {"mtp_enabled": True, "mtp_fixed_depth": None, "mtp_adaptive_max_depth": None,
            "loopcd_enabled": False, "loopcd_skip_thinking": False,
            "activation_fp16_enabled": False, "turboquant_kv_enabled": False,
            "repetition_penalty": None, "temperature": 1.0}
CELLS = {
    "mtp-adaptive": {},
    "mtp-off": {"mtp_enabled": False},
    "mtp-adaptive-max3": {"mtp_adaptive_max_depth": 3},
    "mtp-fixed2": {"mtp_fixed_depth": 2},
    "loopcd-answer-only": {"loopcd_enabled": True, "loopcd_skip_thinking": True},
    "loopcd-all": {"loopcd_enabled": True, "loopcd_skip_thinking": False},
    "fp16-activations": {"activation_fp16_enabled": True},
}
PROMPTS = {"prose": PROMPT, "code": CODE_PROMPT}


def mtp_summary(logp, since):
    with logp.open("rb") as fh:
        fh.seek(since)
        tail = fh.read().decode("utf-8", "replace")
    acc = re.findall(r"accept=(\d+)/(\d+)", tail)
    cyc = [float(x) for x in re.findall(r"tok/cycle=([\d.]+)", tail)]
    return {"mtp_lines": len(cyc), "parked": len(re.findall(r"finish=parked", tail)),
            "tok_per_cycle": round(statistics.median(cyc), 2) if cyc else None,
            "accept_pct": round(100 * sum(int(a) for a, _ in acc) / max(1, sum(int(b) for _, b in acc)), 1) if acc else None,
            "activated": "MTP path activated" in tail}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog="Side effects: PUTs model settings (reloads the model), "
                                        "loads the model, appends to <out>/cells.jsonl.")
    ap.add_argument("--model", default="Inkling-2-Mini-oQ4e-mtp")
    ap.add_argument("--cells", default="mtp-adaptive,mtp-off", help=f"Comma list of: {', '.join(CELLS)}")
    ap.add_argument("--temps", default="1.0")
    ap.add_argument("--effort", default="low")
    ap.add_argument("--max-tokens", type=int, default=1200)
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--restore", action="store_true", help="PUT the baseline settings again at the end")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    unknown = set(args.cells.split(",")) - set(CELLS)
    if unknown:
        ap.error(f"unknown cells: {sorted(unknown)}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    adm = Admin(sp.api_key())
    logp = server_log_path()
    rows = []
    with open(out / "cells.jsonl", "a") as fh:
        for cell in args.cells.split(","):
            want = {**BASELINE, **CELLS[cell]}
            got = adm.settings(args.model, want)
            bad = {k: (v, got.get(k)) for k, v in want.items() if got.get(k) != v}
            if bad:
                print(f"SKIP {cell}: settings not applied (want, got): {bad}", flush=True)
                continue
            time.sleep(8)  # engine-field changes reload the model asynchronously
            warm = sp.request(args.model, {"messages": [{"role": "user", "content": "Reply with: READY"}],
                                           "max_tokens": 64}, "none", 1.0)
            if warm["error"]:
                print(f"SKIP {cell}: warmup failed: {warm['error']}", flush=True)
                continue
            for temp in [float(t) for t in args.temps.split(",")]:
                for kind, prompt in PROMPTS.items():
                    for rep in range(1, args.reps + 1):
                        since = logsize(logp)
                        res = sp.request(args.model, {"messages": [{"role": "user", "content": prompt}],
                                                      "max_tokens": args.max_tokens}, args.effort, temp)
                        u = res["usage"]
                        time.sleep(0.5)
                        row = {"cell": cell, "settings": CELLS[cell], "temperature": temp, "prompt": kind,
                               "rep": rep, "effort": args.effort, "error": res["error"],
                               "gen_tps": u.get("generation_tokens_per_second"),
                               "prefill_tps": u.get("prompt_tokens_per_second"),
                               "ttft_s": u.get("time_to_first_token"),
                               "completion_tokens": u.get("completion_tokens"),
                               "reasoning_tokens": sp.reasoning_tokens(res)[0],
                               "finish_reason": res["finish_reason"], "wall_s": res["wall_s"],
                               **mtp_summary(logp, since)}
                        rows.append(row)
                        fh.write(json.dumps(row) + "\n")
                        fh.flush()
                        print(f"[{time.strftime('%H:%M:%S')}] {cell:<20} T={temp} {kind:<5} rep={rep} "
                              f"{row['gen_tps']} tok/s compl={row['completion_tokens']} "
                              f"reason={row['reasoning_tokens']} mtp[tok/cycle={row['tok_per_cycle']} "
                              f"accept={row['accept_pct']}% parked={row['parked']}] {res['error'] or ''}", flush=True)
    if args.restore:
        adm.settings(args.model, BASELINE)
        print("baseline settings restored")
    print("\n| cell | temp | prompt | n | gen tok/s median | min-max | tok/cycle | accept % | parked |")
    print("|---|---|---|---|---|---|---|---|---|")
    keys = []
    for r in rows:
        k = (r["cell"], r["temperature"], r["prompt"])
        if k not in keys:
            keys.append(k)
    for k in keys:
        sel = [r for r in rows if (r["cell"], r["temperature"], r["prompt"]) == k and r["gen_tps"]]
        if not sel:
            continue
        tps = [r["gen_tps"] for r in sel]
        tc = [r["tok_per_cycle"] for r in sel if r["tok_per_cycle"]]
        ac = [r["accept_pct"] for r in sel if r["accept_pct"] is not None]
        print(f"| {k[0]} | {k[1]} | {k[2]} | {len(sel)} | {statistics.median(tps):.1f} | "
              f"{min(tps):.1f}-{max(tps):.1f} | {statistics.median(tc) if tc else '-'} | "
              f"{statistics.median(ac) if ac else '-'} | {sum(r['parked'] for r in sel)} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
