"""Requirements for runners/settings_fingerprint.py (unittest, stdlib only).

- The same server state gives the same id, whatever the key order.
- Any change a client cannot see (a sampling value, the global fallback, the weights) gives a new id.
- A field the model leaves unset takes the global fallback value.
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from settings_fingerprint import effective_sampling, fingerprint  # noqa: E402

MODEL = {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "repetition_penalty": 1.0,
         "chat_template_kwargs": {"reasoning_effort": "high"}}
GLOBAL = {"temperature": 0.7, "top_p": 0.9, "top_k": 40, "repetition_penalty": 1.15}
REVS = ["b2ba2a33", "1818a053"]


class Fingerprint(unittest.TestCase):
    def test_same_state_same_id_regardless_of_order(self):
        reordered = dict(reversed(list(MODEL.items())))
        self.assertEqual(fingerprint(MODEL, GLOBAL, REVS),
                         fingerprint(reordered, GLOBAL, list(reversed(REVS))))

    def test_hidden_changes_give_a_new_id(self):
        base = fingerprint(MODEL, GLOBAL, REVS)
        self.assertNotEqual(base, fingerprint(dict(MODEL, repetition_penalty=1.15), GLOBAL, REVS))
        self.assertNotEqual(base, fingerprint(MODEL, dict(GLOBAL, repetition_penalty=1.0), REVS))
        self.assertNotEqual(base, fingerprint(MODEL, GLOBAL, ["b2ba2a33"]))

    def test_unset_fields_take_the_global_fallback(self):
        eff = effective_sampling({"temperature": 1.0}, GLOBAL)
        self.assertEqual(eff["temperature"], 1.0)
        self.assertEqual(eff["repetition_penalty"], 1.15)
        self.assertEqual(eff["top_k"], 40)
        self.assertIsNone(eff["min_p"])


if __name__ == "__main__":
    unittest.main()
