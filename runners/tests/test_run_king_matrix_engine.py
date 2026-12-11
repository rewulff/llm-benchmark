#!/usr/bin/env python3
"""Requirements for run_king_matrix.py --engine splash (unittest, stdlib only).

- Warmup goes to the Splash endpoint with the Splash key; no omlx admin path is called.
- opencode runs with the model of the splash provider and its health check points at Splash.
- A model missing from the provider stops the batch before any request.
- summary.json names engine and provider; the key is never written or printed.
The engine is a local fake HTTP server and run_opencode_test.py a fake (both system boundaries).
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RUNNERS = Path(__file__).resolve().parent.parent
KEY = "test-key-king-4d1e"

FAKE_RUNNER = r'''
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path
a = sys.argv
model, fx = a[a.index("--model") + 1], a[a.index("--fixture") + 1]
here = Path(__file__).parent
(here / "calls.jsonl").open("a").write(json.dumps(
    {"argv": a[1:], "health": os.environ.get("OPENCODE_TEST_HEALTH_URL")}) + "\n")
short = model.split("/", 1)[1]
out = here / "models" / short / "results"
out.mkdir(parents=True, exist_ok=True)
(out / f"{datetime.now(timezone.utc):%Y-%m-%d}-opencode-{fx}.json").write_text(json.dumps(
    {"status": "PASS", "oracle_exit": 0, "parser_output": {"steps": 3, "tool_calls": 2}}))
'''


class Fake(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        Fake.seen.append({"path": self.path, "auth": self.headers.get("Authorization")})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"choices":[{"message":{"content":"READY"}}],"usage":{}}')

    do_GET = do_PUT = do_POST

    def log_message(self, *a):
        pass


def run_matrix(tmp, port, model):
    d = Path(tmp) / "harness"
    d.mkdir(exist_ok=True)
    (d / "run_opencode_test.py").write_text(FAKE_RUNNER)
    (d / "opencode.json").write_text(json.dumps({"provider": {
        "omlx": {"models": {"Other": {}}}, "splash": {"models": {"M": {}}}}}))
    env = dict(os.environ, SPLASH_API_KEY=KEY, HOME=tmp,
               KING_OPENCODE_RUNNER=str(d / "run_opencode_test.py"))
    return d, subprocess.run(
        [sys.executable, "-I", str(RUNNERS / "run_king_matrix.py"), "--engine", "splash",
         "--base-url", f"http://127.0.0.1:{port}", "--model", model, "--label", "S1",
         "--fixtures", "a2-bugfix", "--out-base", str(Path(tmp) / "out"), "--unload-after",
         "--expect-settings", '{"mtp_enabled": true}'],
        env=env, capture_output=True, text=True, timeout=60)


class KingOnSplash(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        Fake.seen = []
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_batch_runs_against_splash_only(self):
        d, proc = run_matrix(self.tmp.name, self.srv.server_port, "M")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(Fake.seen)
        self.assertFalse([s for s in Fake.seen if s["path"].startswith("/admin")])
        self.assertFalse([s for s in Fake.seen if "/unload" in s["path"]])
        self.assertTrue(all(s["auth"] == f"Bearer {KEY}" for s in Fake.seen))
        call = json.loads((d / "calls.jsonl").read_text().splitlines()[0])
        self.assertIn("splash/M", call["argv"])
        self.assertEqual(call["health"], f"http://127.0.0.1:{self.srv.server_port}/v1/models")
        out = Path(self.tmp.name) / "out" / "S1"
        summary = json.loads((out / "summary.json").read_text())
        self.assertEqual((summary["engine"], summary["provider"]), ("splash", "splash"))
        self.assertEqual(summary["runs"][0]["status"], "PASS")
        written = "".join(p.read_text() for p in out.iterdir())
        self.assertNotIn(KEY, written + proc.stdout + proc.stderr)

    def test_model_missing_from_provider_stops_before_any_request(self):
        _, proc = run_matrix(self.tmp.name, self.srv.server_port, "Other")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("splash", proc.stderr)
        self.assertEqual(Fake.seen, [])

    def test_help_names_engines_and_side_effects(self):
        h = subprocess.run([sys.executable, "-I", str(RUNNERS / "run_king_matrix.py"), "--help"],
                           capture_output=True, text=True).stdout
        h = " ".join(h.split())
        for phrase in ("splash", "omlx", "Side effects", "never logged"):
            self.assertIn(phrase, h)


if __name__ == "__main__":
    unittest.main()
