#!/usr/bin/env python3
"""Tests for runners/settings_probe.py (unittest, stdlib only).

Requirement: the probe checks are the measuring instrument. A correct answer must pass and a
typical wrong answer must fail, otherwise every settings comparison built on them is noise.
No request is sent to a server here.
"""
import sys
import unittest
from pathlib import Path

RUNNERS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RUNNERS))

import settings_probe as sp  # noqa: E402


def res(content="", tool_calls=None):
    return {"content": content, "tool_calls": tool_calls or [], "reasoning": "", "usage": {}}


def probe(pid):
    return next(p for p in sp.PROBES if p["id"] == pid)


GOOD_MERGE = """```python
def merge_intervals(intervals):
    out = []
    for start, end in sorted(intervals):
        if out and start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out
```"""
# sorts the caller's list in place and treats touching intervals as separate
BAD_MERGE = """```python
def merge_intervals(intervals):
    intervals.sort()
    out = []
    for iv in intervals:
        if out and iv[0] < out[-1][1]:
            out[-1][1] = max(out[-1][1], iv[1])
        else:
            out.append(iv)
    return out
```"""
GOOD_ROLLING = """```python
def rolling_mean(values, window):
    return [sum(values[i:i + window]) / window for i in range(len(values) - window + 1)]
```"""


class ChecksTest(unittest.TestCase):
    def test_arith_accepts_the_right_number_in_common_formats(self):
        for text in ("4003", "4,003", "There are 4.003 intact bottles."):
            self.assertTrue(probe("arith")["check"](res(text))[0], text)

    def test_arith_rejects_a_wrong_number(self):
        self.assertFalse(probe("arith")["check"](res("4032"))[0])
        self.assertFalse(probe("arith")["check"](res("I cannot tell."))[0])

    def test_logic_accepts_the_only_valid_order(self):
        for text in ("CDABE", "C, D, A, B, E", "The order is C D A B E."):
            self.assertTrue(probe("logic")["check"](res(text))[0], text)

    def test_logic_rejects_another_order(self):
        self.assertFalse(probe("logic")["check"](res("DCABE"))[0])

    def test_code_passes_a_correct_solution_and_fails_a_mutating_one(self):
        self.assertTrue(probe("code")["check"](res(GOOD_MERGE))[0])
        self.assertFalse(probe("code")["check"](res(BAD_MERGE))[0])

    def test_code_fails_on_text_that_is_not_python(self):
        self.assertFalse(probe("code")["check"](res("I would sort the list first."))[0])

    def test_debug_passes_the_fix_and_fails_the_original_bug(self):
        self.assertTrue(probe("debug")["check"](res(GOOD_ROLLING))[0])
        self.assertFalse(probe("debug")["check"](res("```python\n" + sp.BUGGY + "```"))[0])

    def test_german_passes_the_corrected_text_and_fails_the_original(self):
        good = ("Ich weiß, dass der Bericht wegen des schlechten Wetters verspätet eintrifft, und "
                "bitte deshalb um Geduld. Die Ergebnisse, die wir gestern besprochen haben, sind "
                "dem Kunden bereits bekannt.")
        self.assertTrue(probe("german")["check"](res(good))[0])
        self.assertFalse(probe("german")["check"](res(sp.GERMAN_SRC))[0])

    def test_german_de_names_germany_and_keeps_the_same_check(self):
        content = probe("german-de")["messages"][0]["content"]
        self.assertIn("Deutschland", content)
        self.assertIn(sp.GERMAN_SRC, content)
        swiss = ("Ich weiss, dass der Bericht wegen des schlechten Wetters verspätet eintrifft, und "
                 "bitte deshalb um Geduld. Die Ergebnisse, die wir gestern besprochen haben, sind "
                 "dem Kunden bereits bekannt.")
        self.assertFalse(probe("german-de")["check"](res(swiss))[0])
        self.assertTrue(probe("german-de")["check"](res(swiss.replace("weiss", "weiß")))[0])

    def test_all_keeps_the_original_seven_probes(self):
        self.assertEqual([p["id"] for p in sp.select_probes("all")],
                         ["arith", "logic", "code", "debug", "german", "tool", "tool-answer"])
        self.assertEqual([p["id"] for p in sp.select_probes("german-de")], ["german-de"])

    def test_tool_requires_one_call_with_exact_arguments(self):
        good = [{"name": "get_stock", "arguments": '{"sku": "A-1042", "warehouse": "south"}'}]
        self.assertTrue(probe("tool")["check"](res(tool_calls=good))[0])
        wrong_arg = [{"name": "get_stock", "arguments": '{"sku": "A-1042", "warehouse": "north"}'}]
        self.assertFalse(probe("tool")["check"](res(tool_calls=wrong_arg))[0])
        broken = [{"name": "get_stock", "arguments": '{"sku": "A-1042"'}]
        self.assertFalse(probe("tool")["check"](res(tool_calls=broken))[0])
        self.assertFalse(probe("tool")["check"](res("37 Einheiten."))[0])

    def test_tool_answer_must_use_the_tool_result(self):
        self.assertTrue(probe("tool-answer")["check"](res("Es liegen 37 Einheiten im Lager Süd."))[0])
        self.assertFalse(probe("tool-answer")["check"](res("Das weiß ich nicht."))[0])


class SummaryTest(unittest.TestCase):
    def test_cells_aggregate_pass_rate_time_and_caps(self):
        rows = [
            {"effort": "low", "temperature": 1.0, "probe": "arith", "ok": True, "error": None,
             "finish_reason": "stop", "wall_s": 2.0, "reasoning_tokens": 10, "completion_tokens": 20},
            {"effort": "low", "temperature": 1.0, "probe": "logic", "ok": False, "error": None,
             "finish_reason": "length", "wall_s": 8.0, "reasoning_tokens": 900, "completion_tokens": 900},
            {"effort": "high", "temperature": 1.0, "probe": "arith", "ok": True, "error": None,
             "finish_reason": "stop", "wall_s": 5.0, "reasoning_tokens": 300, "completion_tokens": 320},
        ]
        cells = sp.summarize(rows)
        low = cells[("low", 1.0)]
        self.assertEqual((low["passed"], low["n"], low["capped"]), (1, 2, 1))
        self.assertEqual(low["wall_s"], 10.0)
        self.assertEqual(low["reasoning_tokens"], 910)
        self.assertEqual(cells[("high", 1.0)]["passed"], 1)


if __name__ == "__main__":
    unittest.main()
