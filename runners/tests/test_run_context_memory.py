#!/usr/bin/env python3
"""Tests for runners/run_context_memory.py (unittest, stdlib only, no server).

Requirement: the filler prompt is reproducible (same size and seed -> same text, so two models
get the identical prompt) and grows with the requested size.
"""
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import run_context_memory as rcm  # noqa: E402


class FillerTest(unittest.TestCase):
    def test_same_request_gives_the_same_text(self):
        self.assertEqual(rcm.filler(2000, seed=7), rcm.filler(2000, seed=7))

    def test_different_seed_gives_different_text(self):
        self.assertNotEqual(rcm.filler(2000, seed=7), rcm.filler(2000, seed=8))

    def test_text_grows_with_requested_size(self):
        small, large = rcm.filler(2000, seed=1), rcm.filler(20000, seed=1)
        self.assertGreater(len(large), 8 * len(small))


class OmlxPidTest(unittest.TestCase):
    """Requirement: the footprint is read from the omlx server, never from a process that only
    mentions 'omlx-server' in its command line."""

    def test_pid_is_the_process_named_omlx_server_not_a_decoy(self):
        decoy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "omlx-server"])
        try:
            time.sleep(0.3)
            try:
                pid = rcm.omlx_pid()
            except IndexError:
                return  # no omlx-server running: nothing may be picked, the decoy was not
            self.assertNotEqual(pid, decoy.pid)
            name = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True,
                                  text=True).stdout.strip()
            self.assertTrue(name.endswith("omlx-server"), name)
        finally:
            decoy.kill()


if __name__ == "__main__":
    unittest.main()
