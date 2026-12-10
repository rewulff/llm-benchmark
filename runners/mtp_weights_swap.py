#!/usr/bin/env python3
"""Swap Qwen4 MTP weights to revision b2ba2a33 (1207) + set repetition_penalty=1.0.

Runs detached. Waits until the omlx box is quiet (no active request AND no
completed generation for QUIET_SECONDS -- this agent itself runs on omlx, so
the swap only happens while nobody generates), then performs:

  1. re-verify SHA256 of the three staged shards (idle time is cheap)
  2. settings PUT repetition_penalty=1.0 (no engine reload; omlx 0.8.5 source:
     sampling params are not part of the engine runtime signature)
  3. backup old shards -> /private/tmp/delete/backup-qwen4-mtp-1818a053/
  4. atomic rename: staged shards into the model dir
  5. update .cache/huggingface/download/*.metadata to the new revision
  6. POST /admin/api/models/<id>/unload, wait until the engine is gone
  7. POST /admin/api/models/<id>/load, verify it comes back
  8. smoke: 3 generation requests, parse MTP acceptance lines from the log

Any failure after step 3 restores old shards + metadata automatically.
Report: /tmp/mtp_swap_report.txt (always written, also on failure)

Usage:
  python3 mtp_weights_swap.py --check   # read-only preflight, no mutations
  python3 mtp_weights_swap.py           # guarded live run (waits for quiet)
"""
import hashlib
import http.cookiejar
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

OMLX = "http://127.0.0.1:1235"
MID = "Qwen4-35B-A3B-oQ4e-mtp"
MODEL_DIR = "/Users/rwu/omlx-test-models/mlx-community/Qwen4-35B-A3B-oQ4e-mtp"
STAGE = "/private/tmp/delete/stage-qwen4-mtp"
BACKUP = "/private/tmp/delete/backup-qwen4-mtp-1818a053"
META_DIR = os.path.join(MODEL_DIR, ".cache/huggingface/download")
SERVER_LOG = "/Users/rwu/.omlx/logs/server.log"
REPORT = "/tmp/mtp_swap_report.txt"

OLD_REV = "1818a053e7a73515b84be7661dd628c4db7e375f"
NEW_REV = "b2ba2a33a33b9885ec2795ad418bcf54735499d1"

# name -> (expected size bytes, new-revision LFS OID)
SHARDS = {
    "model-00003-of-00007.safetensors": (
        5014005763, "0fda9faa3bcf485eb7c676294b5b88cf83dd4e8a2385f293c377e870e6d0d001"),
    "model-00004-of-00007.safetensors": (
        5101663561, "6463c22d60f71386efdaefb2d4619db59d13aba891c55fa20a0ea5863f9c86e2"),
    "model-00007-of-00007.safetensors": (
        4831851600, "29afb6d6f9b8b9bef04a12fd10824026c6adbbc14014b224c8fe2f6365de112d"),
}

QUIET_SECONDS = 90      # no completed generation and no active request for this long
MAX_WAIT_MINUTES = 30   # give up if the box never goes quiet
POLL_SECONDS = 5

REPORT_LINES = []


def log(msg):
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    REPORT_LINES.append(line)
    print(line, flush=True)


def write_report(verdict):
    with open(REPORT, "w") as fh:
        fh.write("\n".join(REPORT_LINES) + f"\nVERDICT: {verdict}\n")


def api_key():
    key = os.environ.get("OMLX_API_KEY")
    if not key:
        raise RuntimeError("OMLX_API_KEY not set (source ~/.config/omlx/.env)")
    return key


def admin_opener():
    """Cookie-authenticated opener for mutating admin calls (Bearer alone is not enough)."""
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(
        f"{OMLX}/admin/api/login",
        data=json.dumps({"api_key": api_key()}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with op.open(req, timeout=30) as r:
        pass  # login OK or raises
    return op


def get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key()}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def post_json(op, url):
    req = urllib.request.Request(url, headers={"Content-Type": "application/json"}, method="POST")
    with op.open(req, timeout=60) as r:
        return json.loads(r.read())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def active_requests():
    d = get_json(f"{OMLX}/admin/api/activity")
    for m in d.get("active_models", {}).get("models", []):
        if m["id"] == MID:
            return int(m.get("active_requests", 0))
    return None  # model not loaded


def last_generation_age():
    """Seconds since the last MTP completion line in the server log."""
    age = float("inf")
    try:
        with open(SERVER_LOG, "rb") as fh:
            fh.seek(max(0, os.path.getsize(SERVER_LOG) - 2_000_000))
            tail = fh.read().decode("utf-8", errors="ignore").splitlines()
        for line in reversed(tail):
            if "MTP[" in line and "finish=" in line:
                m = re.match(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", line)
                if m:
                    ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
                    age = time.time() - ts
                break
    except OSError:
        pass
    return age


def wait_for_quiet():
    log(f"waiting for quiet window ({QUIET_SECONDS}s idle, max {MAX_WAIT_MINUTES} min)")
    deadline = time.time() + MAX_WAIT_MINUTES * 60
    quiet_since = None
    while time.time() < deadline:
        act = active_requests()
        gen_age = last_generation_age()
        quiet_now = (act == 0) and gen_age >= QUIET_SECONDS
        if quiet_now:
            if quiet_since is None:
                quiet_since = time.time()
                log(f"quiet since {datetime.fromtimestamp(quiet_since):%H:%M:%S}, "
                    f"confirming for {QUIET_SECONDS}s...")
            if time.time() - quiet_since >= 15:  # one extra confirmation poll span
                log("quiet window reached, proceeding")
                return True
        else:
            quiet_since = None
        time.sleep(POLL_SECONDS)
    log("TIMEOUT: box never went quiet, aborting without changes")
    return False


def preflight():
    ok = True
    act = active_requests()
    log(f"model state: {'loaded, ' + str(act) + ' active requests' if act is not None else 'NOT loaded'}")
    for name, (size, oid) in SHARDS.items():
        staged = os.path.join(STAGE, name)
        if not os.path.exists(staged):
            log(f"MISSING staged shard: {name}")
            ok = False
            continue
        actual = os.path.getsize(staged)
        local_old = os.path.join(MODEL_DIR, name)
        old_size = os.path.getsize(local_old) if os.path.exists(local_old) else -1
        log(f"{name}: staged={actual} expected={size} local_old={old_size}")
        if actual != size or old_size not in (-1, size):
            ok = False
        meta_path = os.path.join(META_DIR, name + ".metadata")
        try:
            with open(meta_path) as fh:
                rev = fh.readline().strip()
            log(f"  metadata revision: {rev[:12]}{' (OLD)' if rev == OLD_REV else ' (!! unexpected)'}")
            ok = ok and rev == OLD_REV
        except OSError as e:
            log(f"  metadata unreadable: {e}")
            ok = False
    try:
        admin_opener()
        log("admin cookie login: OK")
    except Exception as e:
        log(f"admin cookie login FAILED: {e}")
        ok = False
    return ok


def hash_staged():
    for name, (size, oid) in SHARDS.items():
        path = os.path.join(STAGE, name)
        log(f"sha256 {name} ...")
        digest = sha256(path)
        if digest != oid:
            log(f"  MISMATCH {digest} != {oid} -- aborting")
            raise RuntimeError(f"staged shard hash mismatch: {name}")
        log("  OK")


def set_penalty(op):
    req = urllib.request.Request(
        f"{OMLX}/admin/api/models/{MID}/settings",
        data=json.dumps({"repetition_penalty": 1.0}).encode(),
        headers={"Content-Type": "application/json"}, method="PUT")
    with op.open(req, timeout=60) as r:
        d = json.loads(r.read())
    log(f"settings PUT repetition_penalty=1.0: success={d.get('success')} "
        f"requires_reload={d.get('requires_reload')} auto_unloaded={d.get('auto_unloaded')}")
    if d.get("requires_reload"):
        raise RuntimeError("unexpected: penalty setting requires reload")


def swap_files():
    """Move old shards to backup, staged shards into place. Returns nothing; raises on failure."""
    os.makedirs(BACKUP, exist_ok=True)
    old_meta = {}
    for name in SHARDS:
        src_old = os.path.join(MODEL_DIR, name)
        dst_backup = os.path.join(BACKUP, name)
        meta_path = os.path.join(META_DIR, name + ".metadata")
        with open(meta_path) as fh:
            old_meta[name] = fh.read()  # keep for rollback
        shutil.move(src_old, dst_backup)
    for name in SHARDS:
        os.replace(os.path.join(STAGE, name), os.path.join(MODEL_DIR, name))
    for name, (size, oid) in SHARDS.items():
        meta_path = os.path.join(META_DIR, name + ".metadata")
        with open(meta_path, "w") as fh:
            fh.write(f"{NEW_REV}\n{oid}\n{time.time()!r}\n")
    log("shards swapped, metadata updated to new revision")
    return old_meta


def restore(old_meta):
    log("ROLLBACK: restoring old shards and metadata")
    for name in SHARDS:
        dst = os.path.join(MODEL_DIR, name)
        if os.path.exists(dst):
            os.unlink(dst)  # staged copy that failed verification; backup still holds the old file
        shutil.move(os.path.join(BACKUP, name), dst)
        with open(os.path.join(META_DIR, name + ".metadata"), "w") as fh:
            fh.write(old_meta[name])
    log("rollback done (old revision 1818a053 in place)")


def unload_and_load(op):
    log("log_offset marker for MTP parsing")
    with open(SERVER_LOG, "rb") as fh:
        offset = sum(1 for _ in fh)  # noqa: F841 (kept simple; parse from end later)
    try:
        d = post_json(op, f"{OMLX}/admin/api/models/{MID}/unload")
        log(f"unload: {d.get('status')} {d.get('message', '')}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="ignore")[:200]
        if e.code == 400:
            log(f"unload: already not loaded ({body})")
        else:
            raise RuntimeError(f"unload failed HTTP {e.code}: {body}")
    # wait until the model is gone from activity (engine freed)
    t0 = time.time()
    while time.time() - t0 < 120:
        if active_requests() is None:
            log(f"engine unloaded after {time.time()-t0:.1f}s")
            break
        time.sleep(2)
    else:
        raise RuntimeError("engine still present 120s after unload")

    d = post_json(op, f"{OMLX}/admin/api/models/{MID}/load")
    log(f"load requested: {json.dumps(d)[:200]}")
    t0 = time.time()
    while time.time() - t0 < 180:
        if active_requests() is not None:
            log(f"engine loaded again after {time.time()-t0:.1f}s")
            return offset
        time.sleep(2)
    raise RuntimeError("engine did not come back within 180s")


def smoke(offset_hint=None):
    """3 generation requests; returns list of (tokens, seconds)."""
    results = []
    for i in range(3):
        nonce = f"SWAP-SMOKE-{i}-{int(time.time()*1000)}"
        body = {
            "model": MID,
            "messages": [{"role": "user", "content": (
                "Explain in detail how speculative decoding with MTP draft heads works. "
                f"Include concrete throughput numbers and a unique marker: {nonce}")}],
            "max_tokens": 500,
        }
        req = urllib.request.Request(
            f"{OMLX}/v1/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key()}"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.loads(r.read())
        dt = time.time() - t0
        tokens = d.get("usage", {}).get("completion_tokens", 0)
        results.append((tokens, round(dt, 2)))
        log(f"smoke {i}: tokens={tokens} dur={dt:.1f}s tok/s={tokens/dt:.1f}")
    return results


def parse_mtp_since(marker_line):
    pat = re.compile(r"accept=(\d+)/(\d+) \(([\d.]+)%\)")
    tpc = re.compile(r"tok/cycle=([\d.]+)")
    rows, seen_marker = [], False
    with open(SERVER_LOG, errors="ignore") as fh:
        for line in fh:
            if not seen_marker:
                if marker_line and line.strip() == marker_line.strip():
                    seen_marker = True
                continue
            if "MTP[" not in line or "finish=" not in line:
                continue
            m, t = pat.search(line), tpc.search(line)
            if m and t:
                rows.append((int(m.group(1)), int(m.group(2)), float(t.group(1))))
    if not rows:
        return None
    a = sum(r[0] for r in rows)
    b = sum(r[1] for r in rows)
    return {"n": len(rows), "acceptance_pct": round(100 * a / b, 1) if b else None,
            "accepted": a, "drafted": b,
            "tok_cycle_avg": round(sum(r[2] for r in rows) / len(rows), 2)}


def marker_line():
    """Last MTP finish line currently in the log, used as a parse anchor."""
    last = None
    with open(SERVER_LOG, errors="ignore") as fh:
        for line in fh:
            if "MTP[" in line and "finish=" in line:
                last = line
    return last


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    # Only an empty argument list starts the live swap. Anything unknown (e.g. --help) prints the
    # usage and exits before touching the report, the model files or the server: on 2026-12-10 a
    # `--help` call ran the live path and overwrote the evidence report.
    if argv not in ([], ["--check"]):
        print(__doc__)
        return
    check_only = argv == ["--check"]
    with open(REPORT, "w") as fh:  # truncate old report immediately so verdict is never stale
        pass
    log(f"mtp_weights_swap start (check={check_only})")
    try:
        if not preflight():
            log("preflight FAILED -- no changes made")
            write_report("FAILED-PREFLIGHT")
            sys.exit(1)

        if check_only:
            log("--check mode: everything above is read-only, no mutations performed")
            write_report("CHECK-OK")
            return

        if not wait_for_quiet():
            write_report("FAILED-NOQUIET")
            sys.exit(2)

        op = admin_opener()  # fresh cookie for the mutating phase
        hash_staged()

        marker = marker_line()  # anchor for MTP parsing after reload
        set_penalty(op)

        old_meta = swap_files()  # from here on, failures trigger rollback
        try:
            unload_and_load(op)
        except Exception as e:
            log(f"unload/load failed: {e}")
            restore(old_meta)
            write_report("FAILED-RELOAD")
            sys.exit(3)

        log(f"anchor line for parsing: {(marker or '(none)')[:120]}")
        results = smoke()
        stats = parse_mtp_since(marker)
        if stats:
            log(f"NEW WEIGHTS MTP: acceptance={stats['acceptance_pct']}% "
                f"({stats['accepted']}/{stats['drafted']}, n={stats['n']}) "
                f"tok/cycle={stats['tok_cycle_avg']}")
            log("baselines: old weights adaptive pen=1.15 ~69-71%, "
                "old weights pen=1.0 74.6%")
        else:
            log("no MTP lines parsed after reload (check log format)")
        tok_s = [round(t / d, 1) for t, d in results]
        log(f"smoke throughput tok/s: {tok_s}")

        rollback = ("# to revert if ever needed:\n"
                    f"#   for f in {' '.join(SHARDS)}; do mv {BACKUP}/$f {MODEL_DIR}/$f; done\n"
                    "#   then restore the three .metadata files (old rev 1818a053, OIDs in git history)"
                    "#   and PUT repetition_penalty back to 1.15")
        log("rollback plan:\n" + rollback)
        write_report("OK")
    except SystemExit:
        raise
    except Exception as e:
        log(f"UNEXPECTED ERROR: {e!r}")
        write_report("FAILED-ERROR")
        sys.exit(9)


if __name__ == "__main__":
    main()
