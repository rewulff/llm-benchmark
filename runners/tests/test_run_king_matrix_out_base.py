#!/usr/bin/env python3
"""Tests for the result location of runners/run_king_matrix.py (unittest, stdlib only).

Requirement: a run started from a git worktree stores its results inside that worktree,
unless the caller names another directory with --out-base.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNERS = HERE.parent
CHECKOUT = RUNNERS.parent
sys.path.insert(0, str(RUNNERS))

import run_king_matrix  # noqa: E402


class OutBaseTest(unittest.TestCase):
    def test_default_is_inside_the_checkout_of_the_script(self):
        out = run_king_matrix.resolve_out_base()
        self.assertEqual(out, CHECKOUT / "results" / "king-eval-2026-09-30")
        self.assertTrue(out.is_relative_to(CHECKOUT))

    def test_explicit_directory_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = run_king_matrix.resolve_out_base(tmp)
            self.assertEqual(out, Path(tmp).resolve())

    def test_help_documents_the_option(self):
        proc = subprocess.run([sys.executable, str(RUNNERS / "run_king_matrix.py"), "--help"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--out-base", proc.stdout)


if __name__ == "__main__":
    unittest.main()
