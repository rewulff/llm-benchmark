#!/usr/bin/env python3
"""Requirements for the engine switch (plans/splash-vs-omlx-ab.md), unittest, stdlib only.

- settings_probe --engine splash sends its requests to the Splash endpoint, with the Splash key
  in the Authorization header, and never calls an omlx admin path.
- The API key never appears in calls.jsonl, summary.json or the console output.
- Every result row and the summary name the engine, so A/B results cannot be mixed up.
- --help names the engines and states that the key is never written.
The server is a local fake (system boundary); no real engine is needed.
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
sys.path.insert(0, str(RUNNERS))
import engines  # noqa: E402

KEY = "test-key-7f3a9c1e5b"


class FakeEngine(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeEngine.seen.append({"path": self.path, "auth": self.headers.get("Authorization"),
                                "body": body})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for ev in ({"choices": [{"delta": {"content": "4003"}}]},
                   {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                   {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 3}}):
            self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    do_GET = do_PUT = do_POST

    def log_message(self, *a):
        pass


class SettingsProbeOnSplash(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FakeEngine.seen = []
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeEngine)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "out"
        env = dict(os.environ, SPLASH_API_KEY=KEY, HOME=cls.tmp.name)
        env.pop("OMLX_API_KEY", None)
        cls.proc = subprocess.run(
            [sys.executable, "-I", str(RUNNERS / "settings_probe.py"), "--engine", "splash",
             "--base-url", f"http://127.0.0.1:{cls.srv.server_port}", "--model", "M",
             "--probes", "arith", "--out", str(cls.out)],
            env=env, capture_output=True, text=True, timeout=60)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.tmp.cleanup()

    def test_run_succeeds(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)

    def test_requests_go_to_the_splash_endpoint_with_the_splash_key(self):
        self.assertTrue(FakeEngine.seen)
        for r in FakeEngine.seen:
            self.assertEqual(r["path"], "/v1/chat/completions")
            self.assertEqual(r["auth"], f"Bearer {KEY}")

    def test_no_omlx_admin_call(self):
        self.assertFalse([r for r in FakeEngine.seen if r["path"].startswith("/admin")])

    def test_key_is_never_written(self):
        written = "".join(p.read_text() for p in self.out.iterdir())
        self.assertNotIn(KEY, written + self.proc.stdout + self.proc.stderr)

    def test_rows_and_summary_name_the_engine(self):
        rows = [json.loads(l) for l in (self.out / "calls.jsonl").read_text().splitlines()]
        self.assertTrue(rows)
        self.assertTrue(all(r["engine"] == "splash" for r in rows))
        self.assertEqual(json.loads((self.out / "summary.json").read_text())["engine"], "splash")


class Endpoints(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(engines.endpoint("omlx")["base_url"], "http://127.0.0.1:1235")
        self.assertEqual(engines.endpoint("splash")["base_url"], "http://127.0.0.1:8010")
        self.assertFalse(engines.endpoint("splash")["admin_api"])

    def test_unknown_engine_is_rejected(self):
        with self.assertRaises(ValueError):
            engines.endpoint("ollama")

    def test_missing_key_is_an_error_not_an_empty_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if k != "SPLASH_API_KEY"}
            env["HOME"] = tmp
            r = subprocess.run([sys.executable, "-I", "-c",
                                f"import sys; sys.path.insert(0, {str(RUNNERS)!r}); import engines; "
                                "engines.api_key('splash')"], env=env, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("SPLASH_API_KEY", r.stderr)

    def test_help_names_engines_and_key_handling(self):
        h = subprocess.run([sys.executable, "-I", str(RUNNERS / "settings_probe.py"), "--help"],
                           capture_output=True, text=True).stdout
        h = " ".join(h.split())  # argparse wraps lines
        self.assertIn("splash", h)
        self.assertIn("omlx", h)
        self.assertIn("key is never written", h)


if __name__ == "__main__":
    unittest.main()


class StreamErrors(unittest.TestCase):
    """Requirement: a request that fails inside the stream is reported as an error, never as a
    silent success (2026-12-11: two Metal OOM aborts were recorded with error=None)."""

    def serve(self, events):
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for ev in events:
                    self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return engines.endpoint("splash", f"http://127.0.0.1:{srv.server_port}")

    def call(self, ep):
        import settings_probe as sp
        os.environ["SPLASH_API_KEY"] = KEY
        return sp.request("M", {"messages": [{"role": "user", "content": "x"}], "max_tokens": 5},
                          None, None, endpoint=ep)

    def test_error_event_in_stream_is_an_error(self):
        ep = self.serve([{"choices": [{"delta": {"content": "par"}}]},
                         {"error": {"message": "Insufficient Memory"}}])
        self.assertIn("Insufficient Memory", self.call(ep)["error"])

    def test_stream_without_finish_reason_is_an_error(self):
        ep = self.serve([{"choices": [{"delta": {"content": "partial"}}]}])
        self.assertIn("without finish_reason", self.call(ep)["error"])

    def test_normal_stream_has_no_error(self):
        ep = self.serve([{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}])
        self.assertIsNone(self.call(ep)["error"])
