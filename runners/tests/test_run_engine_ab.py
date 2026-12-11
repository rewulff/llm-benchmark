#!/usr/bin/env python3
"""Requirements for runners/run_engine_ab.py (unittest, stdlib only; fake engine at the HTTP boundary).

- --concurrency 2 really has two requests in flight at the same time.
- No two requests share a prompt prefix (cold prefill on every engine).
- The vendor sampling values go with every request.
- Each row names engine, label, context and concurrency and has numeric decode/prefill rates.
- No admin API call, and the API key is never written.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RUNNERS = Path(__file__).resolve().parent.parent
KEY = "test-key-ab-91c2"


class Fake(BaseHTTPRequestHandler):
    seen, lock, inflight, max_inflight = [], threading.Lock(), 0, 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with Fake.lock:
            Fake.seen.append({"path": self.path, "body": body})
            Fake.inflight += 1
            Fake.max_inflight = max(Fake.max_inflight, Fake.inflight)
        time.sleep(0.3)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b'data: {"choices":[{"delta":{"reasoning_content":"hm"}}]}\n\n')
        time.sleep(0.2)
        for ev in ({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]},
                   {"choices": [], "usage": {"prompt_tokens": 400, "completion_tokens": 20}}):
            self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")
        with Fake.lock:
            Fake.inflight -= 1

    do_GET = do_PUT = do_POST

    def log_message(self, *a):
        pass


class EngineAB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.tmp = tempfile.TemporaryDirectory()
        env = dict(os.environ, SPLASH_API_KEY=KEY, HOME=cls.tmp.name)
        cls.proc = subprocess.run(
            [sys.executable, "-I", str(RUNNERS / "run_engine_ab.py"), "--engine", "splash",
             "--base-url", f"http://127.0.0.1:{cls.srv.server_port}", "--model", "M", "--label", "S1",
             "--tasks", "prose", "--contexts", "0,200", "--concurrency", "1,2", "--reps", "1",
             "--no-footprint", "--out", cls.tmp.name],
            env=env, capture_output=True, text=True, timeout=120)
        cls.rows = [json.loads(l) for l in (Path(cls.tmp.name) / "S1" / "cells.jsonl").read_text().splitlines()]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.tmp.cleanup()

    def test_run_succeeds(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)

    def test_concurrency_two_has_two_requests_in_flight(self):
        self.assertEqual(Fake.max_inflight, 2)

    def test_every_prompt_starts_differently(self):
        firsts = [r["body"]["messages"][0]["content"].split("\n")[0] for r in Fake.seen]
        self.assertEqual(len(firsts), 6)  # 2 contexts x (1 + 2 requests)
        self.assertEqual(len(set(firsts)), len(firsts))

    def test_vendor_sampling_goes_with_every_request(self):
        for r in Fake.seen:
            b = r["body"]
            self.assertEqual((b["temperature"], b["top_p"], b["top_k"], b["presence_penalty"],
                              b["repetition_penalty"]), (1.0, 0.95, 20, 0.0, 1.0))

    def test_rows_name_the_cell_and_have_rates(self):
        self.assertEqual(len(self.rows), 4)
        self.assertEqual({(r["context"], r["concurrency"]) for r in self.rows},
                         {(0, 1), (0, 2), (200, 1), (200, 2)})
        for r in self.rows:
            self.assertEqual((r["engine"], r["label"]), ("splash", "S1"))
            for m in r["per_request"]:
                self.assertIsInstance(m["decode_tps"], float)
                self.assertIsInstance(m["prefill_tps"], float)
                self.assertGreater(m["ttft_s"], 0.2)

    def test_no_admin_call_and_key_not_written(self):
        self.assertFalse([r for r in Fake.seen if r["path"].startswith("/admin")])
        written = (Path(self.tmp.name) / "S1" / "cells.jsonl").read_text()
        self.assertNotIn(KEY, written + self.proc.stdout + self.proc.stderr)

    def test_help_names_side_effects(self):
        h = subprocess.run([sys.executable, "-I", str(RUNNERS / "run_engine_ab.py"), "--help"],
                           capture_output=True, text=True).stdout
        h = " ".join(h.split())
        for phrase in ("Side effects", "loads the model", "No server settings", "key is never written"):
            self.assertIn(phrase, h)


if __name__ == "__main__":
    unittest.main()
