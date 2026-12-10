"""Requirement: asking the swap script for help must not start anything.

The live path writes the report, swaps model shards and unloads the engine. Any argument other
than none or --check must only print the usage. The test runs the script as a subprocess with no
API key and a report path it watches: nothing may be written there.
"""
import os
import pathlib
import subprocess
import sys
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "mtp_weights_swap.py"


def run(*args):
    env = {k: v for k, v in os.environ.items() if k != "OMLX_API_KEY"}
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                          env=env, timeout=30)


class HelpDoesNotStartTheSwap(unittest.TestCase):
    def test_help_prints_usage_and_writes_no_report(self):
        report = pathlib.Path("/tmp/mtp_swap_report.txt")
        before = report.stat().st_mtime_ns if report.exists() else None
        for args in (["--help"], ["-h"], ["--dry-run"], ["--check", "--extra"]):
            p = run(*args)
            assert p.returncode == 0, (args, p.stderr)
            assert "Usage:" in p.stdout, args
            assert "mtp_weights_swap start" not in p.stdout, args
        after = report.stat().st_mtime_ns if report.exists() else None
        assert before == after


if __name__ == "__main__":
    unittest.main()
