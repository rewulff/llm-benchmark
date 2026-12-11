#!/usr/bin/env python3
"""Memory and speed of one omlx model at growing context: what does a long prompt cost?

For each prompt size the script clears the prefix caches, sends one cold prompt of roughly
that many tokens and records: actual prompt tokens, prefill tok/s, decode tok/s, time to first
token, and the omlx process footprint (phys_footprint, sampled once per second during the
request; the maximum is reported). Footprint before the model is loaded and after the load are
recorded too, so weights and context cost can be told apart.

Side effects:
  - Unloads every loaded non-TTS model before the first measurement (the pool does not evict).
    Do not run while another session uses omlx.
  - PUTs --settings on the model and restores the previous values of those keys at the end.
  - Clears omlx hot and SSD prefix caches before every request.
  - Appends to <out>/context.jsonl and unloads the model at the end.
"""
import argparse
import json
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings_probe as sp  # noqa: E402
from run_070_throughput import Admin, BASE  # noqa: E402

WORDS = ("server backup invoice customer network storage update license cluster report database "
         "gateway printer contract ticket meeting schedule firewall router certificate mailbox "
         "archive migration vendor budget audit password tenant domain switch cable rack").split()


def filler(target_tokens, seed):
    """Numbered pseudo-log lines; about 13 tokens per line, not repetitive enough to cache."""
    rnd = random.Random(seed)
    lines = []
    for i in range(target_tokens // 13):
        lines.append(f"{i:06d} {rnd.choice(WORDS)} {rnd.choice(WORDS)} {rnd.randint(1000, 99999)} "
                     f"{rnd.choice(WORDS)} status {rnd.choice(['ok', 'warn', 'fail'])}")
    return "\n".join(lines)


def footprint_gb(pid):
    out = subprocess.run(["footprint", "-f", "bytes", str(pid)], capture_output=True, text=True).stdout
    m = re.search(r"phys_footprint: (\d+)", out)
    return round(int(m.group(1)) / 1e9, 2) if m else None


def omlx_pid():
    """PID of the process NAMED omlx-server. Not `pgrep -f`: that also matches any shell whose
    command line merely contains the string (2026-12-11: a monitor shell was measured instead)."""
    return int(subprocess.run(["pgrep", "-x", "omlx-server"], capture_output=True, text=True).stdout.split()[0])


def models(adm):
    ms = json.loads(adm.op.open(BASE + "/admin/api/models", timeout=30).read())
    return ms.get("models", ms)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog="Side effects: unloads other non-TTS models, PUTs and restores "
                                        "--settings, clears prefix caches, appends <out>/context.jsonl.")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True, help="Row label, e.g. inkling-default")
    ap.add_argument("--sizes", default="15000,55000,100000", help="Approximate prompt tokens")
    ap.add_argument("--settings", default="{}", help="JSON model settings to PUT for this run")
    ap.add_argument("--extra-body", default="{}", help="JSON merged into the request body")
    ap.add_argument("--effort", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    adm = Admin(sp.api_key())
    pid = omlx_pid()

    for m in models(adm):
        if m.get("loaded") and "TTS" not in m["id"].upper():
            adm.unload(m["id"])
    time.sleep(25)
    base_fp = footprint_gb(pid)

    want = json.loads(args.settings)
    cur = next(m for m in models(adm) if m["id"] == args.model)["settings"]
    orig = {k: cur.get(k) for k in want}
    if want:
        got = adm.settings(args.model, want)
        bad = {k: (v, got.get(k)) for k, v in want.items() if got.get(k) != v}
        if bad:
            sys.exit(f"settings not applied (want, got): {bad}")
        time.sleep(8)
    try:
        warm = sp.request(args.model, {"messages": [{"role": "user", "content": "Reply with: READY"}],
                                       "max_tokens": 32}, args.effort, None, extra_body=json.loads(args.extra_body))
        if warm["error"]:
            sys.exit(f"warmup failed: {warm['error']}")
        time.sleep(5)
        loaded_fp = footprint_gb(pid)
        print(f"[{args.label}] footprint: idle {base_fp} GB -> loaded {loaded_fp} GB", flush=True)
        with open(out / "context.jsonl", "a") as fh:
            for i, size in enumerate(int(s) for s in args.sizes.split(",")):
                adm.clear_caches()
                prompt = (filler(size, seed=size + i) + "\n\nHow many of the lines above end with "
                          "'status fail'? Give your best estimate as one number and one sentence.")
                peak = {"v": 0.0}
                stop = threading.Event()

                def sample():
                    while not stop.is_set():
                        v = footprint_gb(pid)
                        if v:
                            peak["v"] = max(peak["v"], v)
                        stop.wait(1.0)
                th = threading.Thread(target=sample, daemon=True)
                th.start()
                res = sp.request(args.model, {"messages": [{"role": "user", "content": prompt}],
                                              "max_tokens": 400}, args.effort, None,
                                 extra_body=json.loads(args.extra_body), timeout=3600)
                stop.set()
                th.join()
                u = res["usage"]
                row = {"label": args.label, "model": args.model, "settings": want, "target_tokens": size,
                       "prompt_tokens": u.get("prompt_tokens"), "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
                       "prefill_tps": u.get("prompt_tokens_per_second"), "gen_tps": u.get("generation_tokens_per_second"),
                       "ttft_s": u.get("time_to_first_token"), "completion_tokens": u.get("completion_tokens"),
                       "wall_s": res["wall_s"], "footprint_idle_gb": base_fp, "footprint_loaded_gb": loaded_fp,
                       "footprint_peak_gb": peak["v"], "footprint_after_gb": footprint_gb(pid),
                       "finish_reason": res["finish_reason"], "error": res["error"]}
                fh.write(json.dumps(row) + "\n")
                fh.flush()
                print(f"[{args.label}] ~{size}: prompt={row['prompt_tokens']} prefill={row['prefill_tps']} tok/s "
                      f"ttft={row['ttft_s']}s gen={row['gen_tps']} tok/s footprint peak={row['footprint_peak_gb']} GB "
                      f"after={row['footprint_after_gb']} GB {res['error'] or ''}", flush=True)
                if res["error"]:
                    break
    finally:
        adm.unload(args.model)
        time.sleep(25)
        if want:
            back = adm.settings(args.model, orig)
            bad = {k: (v, back.get(k)) for k, v in orig.items() if back.get(k) != v}
            print(f"[{args.label}] settings restored: {'ok' if not bad else bad}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
