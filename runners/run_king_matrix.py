#!/usr/bin/env python3
"""King-Eval-Matrix: fährt alle opencode-Fixtures seriell gegen EIN Modell auf omlx oder Splash.

Ausgabe: results/king-eval-2026-09-30/<label>/<fixture>.json + matrix.log
Betriebsregeln (MODELLWAHL.md): Warmup vor Batch, serieller Betrieb, Unload am Ende.

Engines (--engine, see engines.py): omlx (default) uses its admin API for cache reset, settings
drift check and unload. splash has no admin API: those steps are skipped and logged, so a cold
start needs Splash started without persistent cache. The opencode provider of the same name must
list the model in opencode.json next to the runner.

Side effects: sends a warmup request (omlx: loads the model), runs opencode per fixture in
~/opencode-jobs/<slug>, writes <out-base>/<label>/ (matrix.log, per-fixture JSON, summary.json);
on omlx clears hot and SSD prefix caches unless --keep-cache, and unloads with --unload-after.
The API key is passed in headers only and never logged.
KING_OPENCODE_RUNNER (env) replaces the path of run_opencode_test.py (used by the tests).
"""
import argparse, json, os, shutil, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engines  # noqa: E402

RUNNER = Path(os.environ.get(
    "KING_OPENCODE_RUNNER",
    "/Users/rwu/Arbeitsverzeichnis/lib/local-llm/benchmark/opencode/run_opencode_test.py"))
JOBS_BASE = Path.home() / "opencode-jobs"
RESULT_SRC = RUNNER.parent / "models"
# Results belong to the checkout this script runs from: a git worktree must write into itself,
# not into the main checkout (which sits on another branch). Override with --out-base.
DEFAULT_OUT_BASE = Path(__file__).resolve().parent.parent / "results" / "king-eval-2026-09-30"
FIXTURES = ["a2-bugfix", "v6-quick-nqueens", "v6-debug-unmarked", "c1-dependent-pipeline",
            "v6-custom-constraint", "v6-ambiguity-probe", "v6-produktiv-fqdn-bug",
            "r1-offline-research", "v6-architecture-choice", "a5-long-edit"]
API = engines.ENGINES["omlx"]["base_url"]
ENGINE = "omlx"  # set from --engine in main()


def api_call(path, payload=None, method="GET"):
    key = engines.api_key(ENGINE)
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(f"{API}{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return r.status, json.loads(r.read() or b"{}")


def admin_post(path, payload=None):
    """Admin-Endpoint mit Cookie-Login (Bearer reicht dort nicht)."""
    import http.cookiejar
    key = engines.api_key(ENGINE)
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    op.open(urllib.request.Request(f"{API}/admin/api/login",
            data=json.dumps({"api_key": key}).encode(),
            headers={"Content-Type": "application/json"}, method="POST"))
    r = op.open(urllib.request.Request(f"{API}{path}", data=json.dumps(payload or {}).encode(),
                headers={"Content-Type": "application/json"}, method="POST"))
    return r.status, r.read()[:200].decode(errors="replace")


def resolve_out_base(arg=None):
    """Directory that receives the <label>/ result folders.

    Without an argument: results/king-eval-2026-09-30 inside the checkout this script lives in.
    With an argument: that directory (relative paths resolve against the current directory).
    """
    return Path(arg).expanduser().resolve() if arg else DEFAULT_OUT_BASE


def log(fh, msg):
    line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    fh.write(line + "\n")
    fh.flush()


def main():
    global API, ENGINE
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 epilog="Side effects: see the module docstring (warmup loads the "
                                        "model on omlx; opencode jobs in ~/opencode-jobs; omlx cache "
                                        "reset unless --keep-cache). The API key is never logged.")
    ap.add_argument("--model", required=True, help="Modell-ID der Engine (ohne Provider-Präfix)")
    ap.add_argument("--engine", choices=sorted(engines.ENGINES), default="omlx",
                    help="omlx (admin API: cache reset, drift check, unload) or splash (none of these)")
    ap.add_argument("--base-url", default=None, help="override the engine's default base URL")
    ap.add_argument("--provider", default=None,
                    help="opencode provider name in opencode.json (default: same as --engine)")
    ap.add_argument("--label", required=True, help="Ordnername, z.B. ornith15-mxfp4-think")
    ap.add_argument("--fixtures", default="all")
    ap.add_argument("--timeout", type=int, default=1800, help="Sekunden pro Fixture")
    ap.add_argument("--unload-after", action="store_true")
    ap.add_argument("--out-base", default="",
                    help="Directory receiving the <label>/ result folders (summary.json, per-fixture "
                         "JSON, matrix.log). Default: results/king-eval-2026-09-30 of the checkout "
                         "this script lives in. Side effect: the directory is created if missing.")
    ap.add_argument("--expect-settings", default="",
                    help='JSON-Objekt der Soll-Settings (z.B. \'{"enable_thinking":true,"mtp_enabled":true}\'). '
                         "Wird nach JEDER Fixture per Admin-API rueckgelesen; weicht ein Wert ab, gilt die "
                         "Fixture als SETTINGS-DRIFT. Anlass 01.10.: WebUI-Aenderung waehrend des Laufs "
                         "(Thinking aus, MTP an) — im omlx-Log unsichtbar, nur Datei-mtime.")
    ap.add_argument("--prompt-prefix-map", default="",
                    help="fx=TEXT,fx=TEXT — Text, der der prompt.md der Fixture vorangestellt wird. "
                         "Fuer In-Chat-Modus-Tags wie {REASON:artemis} (Solstice/DavidAU-Merges): "
                         "so laeuft ein Modell ueber opencode in SEINEM vorgesehenen Modus statt im "
                         "Raster des Basismodells (rwu, 01.10.2026).")
    ap.add_argument("--keep-cache", action="store_true",
                    help="KEIN Hot-/SSD-Cache-Reset vor dem Batch. Default misst Kaltstart (jede Fixture "
                         "zahlt den Erst-Prefill des ~15k-System-Prompts: 50-80 %% der Laufzeit, dense 4x "
                         "teurer als MoE). Mit --keep-cache ist der System-Prompt ab Fixture 2 warm = "
                         "Produktionsfall 'Knecht laeuft seit Stunden' (rwu 01.10.2026).")
    ap.add_argument("--one-session", action="store_true",
                    help="Alle Fixtures nacheinander in EINER opencode-Session und EINEM Arbeitsverzeichnis "
                         "(Session-ID aus run.jsonl der Vorgaenger-Fixture, opencode run --session). "
                         "Realitaetsnah: Kontext waechst ueber die Aufgaben (10 Fixtures -> 40-60k), "
                         "fruehere Dateien bleiben sichtbar. Impliziert --keep-cache. Eingabedateien der "
                         "Fixtures kollidieren nicht (geprueft 01.10.). Oracle laeuft weiter je Fixture.")
    args = ap.parse_args()
    if args.one_session:
        args.keep_cache = True
    ep = engines.endpoint(args.engine, args.base_url)
    API, ENGINE = ep["base_url"], args.engine
    provider = args.provider or args.engine

    fixtures = FIXTURES if args.fixtures == "all" else args.fixtures.split(",")
    prefix_map = {}
    for item in filter(None, args.prompt_prefix_map.split(",")):
        fx_name, _, text = item.partition("=")
        prefix_map[fx_name.strip()] = text.strip()
    expect = json.loads(args.expect_settings) if args.expect_settings else {}

    def settings_drift():
        """Liest die Modell-Settings per Admin-API und meldet Abweichungen vom Soll."""
        if not expect:
            return []
        if not ep["admin_api"]:
            return [f"(Drift-Check uebersprungen: {args.engine} hat keine Admin-API)"]
        try:
            key = engines.api_key(ENGINE)
            cj = __import__("http.cookiejar").cookiejar.CookieJar()
            op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            op.open(urllib.request.Request(f"{API}/admin/api/login",
                    data=json.dumps({"api_key": key}).encode(),
                    headers={"Content-Type": "application/json"}, method="POST"))
            ms = json.loads(op.open(f"{API}/admin/api/models", timeout=30).read())
            ms = ms.get("models", ms)
            cur = next((m for m in ms if isinstance(m, dict) and m.get("id") == args.model), {})
            # Settings haengen je nach omlx-Version direkt am Modell oder unter 'settings'
            cur = cur.get("settings", cur)
            return [f"{k}: soll={v!r} ist={cur.get(k)!r}" for k, v in expect.items()
                    if cur.get(k) != v]
        except Exception as exc:  # Drift-Check darf den Lauf nie selbst stoppen
            return [f"(Drift-Check fehlgeschlagen: {exc})"]

    # Vorab-Gate: opencode bricht bei unbekanntem Modell pro Fixture in ~1s ab
    # ("Model not found") — ohne diesen Check verbrennt ein Tippfehler den ganzen Batch.
    cfg = json.loads((RUNNER.parent / "opencode.json").read_text())
    known = cfg.get("provider", {}).get(provider, {}).get("models", {})
    if args.model not in known:
        print(f"FEHLER: '{args.model}' steht nicht im {provider}-Provider von "
              f"{RUNNER.parent / 'opencode.json'} — Batch nicht gestartet.\n"
              f"Bekannt sind u.a.: {', '.join(list(known)[:5])} …", file=sys.stderr)
        return 1
    out_dir = resolve_out_base(args.out_base) / args.label
    out_dir.mkdir(parents=True, exist_ok=True)
    short = args.model  # same rule as run_opencode_test.model_short("<provider>/<model>")
    child_env = dict(os.environ, OPENCODE_TEST_HEALTH_URL=ep["base_url"] + "/v1/models")

    with open(out_dir / "matrix.log", "a") as fh:
        log(fh, f"=== START {args.label} | engine={args.engine} ({ep['base_url']}) | "
                f"model={args.model} | {len(fixtures)} fixtures ===")

        # Prefix-Cache leeren: ein zweiter Lauf derselben Fixtures ist sonst bis zu 3x
        # schneller als der erste, allein durch Cache-Treffer (Vorfall 30.09.:
        # v6-debug-unmarked 86s -> 29s bei identischen Settings). Ohne das sind
        # Zeitvergleiche zwischen Laeufen wertlos.
        if not ep["admin_api"]:
            log(fh, f"Cache-Reset UEBERSPRUNGEN: {args.engine} hat keine Admin-API — Kaltstart nur, "
                    "wenn die Engine ohne persistenten Cache frisch gestartet wurde")
        elif args.keep_cache:
            log(fh, "Cache-Reset UEBERSPRUNGEN (--keep-cache): Zeiten sind Steady-State mit warmem "
                    "Prefix-Cache, nicht mit Kaltstart-Laeufen vergleichbar")
        else:
            for ep in ("/admin/api/hot-cache/clear", "/admin/api/ssd-cache/clear"):
                try:
                    st, body = admin_post(ep)
                    log(fh, f"Cache-Reset {ep}: HTTP {st} {str(body)[:80]}")
                except Exception as exc:
                    log(fh, f"Cache-Reset {ep} fehlgeschlagen: {exc}")
        session_slug = f"king-{args.label}-session-{int(time.time())}" if args.one_session else None
        session_id = None
        if args.one_session:
            log(fh, f"ONE-SESSION: gemeinsamer Job {session_slug}, Session-ID wird aus run.jsonl uebernommen")

        # Warmup (Cold-Load raus aus der ersten Messung)
        t0 = time.time()
        try:
            st, body = api_call("/v1/chat/completions", {
                "model": args.model,
                "messages": [{"role": "user", "content": "Reply with: READY"}],
                "max_tokens": 8}, "POST")
            log(fh, f"Warmup: HTTP {st} | load={body.get('usage', {}).get('model_load_duration')}s "
                    f"| wall={time.time() - t0:.1f}s")
        except Exception as exc:
            log(fh, f"Warmup FEHLER: {exc} — Abbruch")
            return 1

        summary = []
        for fx in fixtures:
            # Bis zu 2 Versuche: ein Lauf mit steps=0 ist kein Modellergebnis, sondern
            # ein abgewiesener Request (omlx 507 memory ceiling o.ä.) — Vorfall 30.09.
            for attempt in (1, 2):
                slug = session_slug or f"king-{args.label}-{fx}-{int(time.time())}"
                log(fh, f"--> {fx} (slug={slug}, Versuch {attempt}" + (f", session={session_id}" if session_id else "") + ")")
                t = time.time()
                extra = []
                if session_id:
                    extra += ["--session-id", session_id]
                if fx in prefix_map:
                    # Praefix + Original-Prompt in eine Datei, die run_opencode_test.py per
                    # --prompt-file statt fixtures/<fx>/prompt.md liest. Original bleibt unberuehrt.
                    orig = (RUNNER.parent / "fixtures" / fx / "prompt.md").read_text()
                    pf = out_dir / f"{fx}.prompt.md"
                    pf.write_text(prefix_map[fx] + "\n\n" + orig)
                    extra = ["--prompt-file", str(pf)]
                    log(fh, f"    Prompt-Praefix: {prefix_map[fx]!r}")
                cmd = [sys.executable, str(RUNNER), "--model", f"{provider}/{args.model}",
                       "--fixture", fx, "--job-slug", slug, *extra]
                log(fh, f"    CMD: {' '.join(cmd)}")
                try:
                    proc = subprocess.run(
                        cmd, stdin=subprocess.DEVNULL,  # s. run_opencode_test.py: opencode liest offenes stdin
                        cwd=str(RUNNER.parent), capture_output=True, text=True,
                        timeout=args.timeout, env=child_env)
                    tail = (proc.stdout or "")[-600:]
                    rc = proc.returncode
                except subprocess.TimeoutExpired:
                    tail, rc = "TIMEOUT", -9
                dur = time.time() - t
                if args.one_session:
                    # Session-ID der ersten Fixture uebernehmen; opencode schreibt sie in jedes Event
                    try:
                        for line in (JOBS_BASE / slug / "output" / "run.jsonl").read_text().splitlines():
                            if '"sessionID"' in line:
                                sid = json.loads(line).get("sessionID") or json.loads(line).get("part", {}).get("sessionID")
                                if sid:
                                    if session_id and sid != session_id:
                                        log(fh, f"    WARNUNG: Session-ID gewechselt {session_id} -> {sid} (Fortsetzung fehlgeschlagen?)")
                                    session_id = sid
                                    break
                    except Exception as exc:
                        log(fh, f"    Session-ID nicht lesbar: {exc}")
                drift = settings_drift()
                if drift:
                    log(fh, f"    SETTINGS-DRIFT nach {fx}: {'; '.join(drift)} — Fixture nicht belastbar")

                src = RESULT_SRC / short / "results" / f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')}-opencode-{fx}.json"
                # Die Ergebnisdatei ist je Modell+Tag+Fixture — ein Timeout/Abbruch laesst die Datei
                # des VORIGEN Laufs stehen, die dann als "PASS" eingelesen wurde (Vorfall 01.10.
                # 21:53-22:33: vier gehaengte Laeufe meldeten PASS mit rc=-9). Nur Dateien, die
                # nach dem Start dieser Fixture geschrieben wurden, zaehlen.
                if src.exists() and src.stat().st_mtime < t:
                    log(fh, f"    Ergebnisdatei ist aelter als dieser Lauf ({datetime.fromtimestamp(src.stat().st_mtime):%H:%M:%S}) — ignoriert")
                    src = src.with_name(src.name + ".stale-ignored")
                probe = json.loads(src.read_text()) if src.exists() else {}
                po = probe.get("parser_output", {})
                if po.get("steps") or po.get("tool_calls"):
                    break
                if attempt == 1:
                    log(fh, "    steps=0 — kein Modellergebnis (507/Speicher, unbekanntes "
                            "Modell, oder Engine-Pool-Reset durch /admin/api/reload waehrend "
                            "des Laufs), Warmup + zweiter Versuch")
                    try:
                        api_call("/v1/chat/completions", {
                            "model": args.model,
                            "messages": [{"role": "user", "content": "READY"}],
                            "max_tokens": 4}, "POST")
                    except Exception as exc:
                        log(fh, f"    Warmup vor Retry fehlgeschlagen: {exc}")
            status = "NO_RESULT"
            rec = {}
            if src.exists():
                rec = json.loads(src.read_text())
                status = rec.get("status", "?")
                shutil.copy2(src, out_dir / f"{fx}.json")
            log(fh, f"<-- {fx}: {status} | rc={rc} | {dur:.0f}s | "
                    f"steps={rec.get('parser_output', {}).get('steps')} "
                    f"tools={rec.get('parser_output', {}).get('tool_calls')} "
                    f"oracle={rec.get('oracle_exit')}")
            if status == "NO_RESULT":
                log(fh, f"    stdout-tail: {tail[-300:]}")
            if rec.get("parser_output", {}).get("steps") == 0:
                status = "INVALID"
                rec_path = out_dir / f"{fx}.json"
                if rec_path.exists():
                    rec["status"] = "INVALID"
                    rec["invalid_reason"] = ("steps=0 nach 2 Versuchen — Request abgewiesen "
                                             "(omlx 507 memory ceiling o.ä.), kein Modellergebnis")
                    rec_path.write_text(json.dumps(rec, indent=2, ensure_ascii=False))
                log(fh, f"    -> als INVALID markiert (kein Modellergebnis)")
            summary.append({"fixture": fx, "status": status, "rc": rc,
                            "duration_s": round(dur, 1),
                            "steps": rec.get("parser_output", {}).get("steps"),
                            "tool_calls": rec.get("parser_output", {}).get("tool_calls"),
                            "oracle_exit": rec.get("oracle_exit"),
                            "reasoning_tokens": rec.get("parser_output", {}).get("tokens", {}).get("reasoning_sum")})

        (out_dir / "summary.json").write_text(json.dumps(
            {"label": args.label, "engine": args.engine, "base_url": ep["base_url"],
             "provider": provider, "model": args.model,
             "finished_utc": datetime.now(timezone.utc).isoformat(),
             "runs": summary}, indent=2))
        passed = sum(1 for s in summary if s["status"] == "PASS")
        log(fh, f"=== ENDE {args.label}: {passed}/{len(summary)} PASS ===")

        if args.unload_after and not ep["admin_api"]:
            log(fh, f"Unload uebersprungen: {args.engine} hat keinen Unload-Endpunkt")
        elif args.unload_after:
            try:
                st, _ = api_call(f"/v1/models/{args.model}/unload", {}, "POST")
                log(fh, f"Unload: HTTP {st}")
            except Exception as exc:
                log(fh, f"Unload FEHLER: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
