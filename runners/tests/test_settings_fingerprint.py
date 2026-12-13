"""Requirements for runners/settings_fingerprint.py (unittest, stdlib only).

- The same server state gives the same id, whatever the key order.
- Any change a client cannot see (a sampling value, the global fallback, the weights) gives a new id.
- A field the model leaves unset takes the global fallback value (temperature, top_p, top_k,
  repetition_penalty) or 0.0 (min_p, presence and frequency penalty), as omlx 0.8.5 does.
- --osa-declaration writes a private file in the documented OSA format.
"""
import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "settings_fingerprint.py"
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

    def test_min_p_and_penalties_default_to_zero_not_to_the_global_value(self):
        eff = effective_sampling({}, dict(GLOBAL, min_p=0.1, presence_penalty=1.5))
        self.assertEqual((eff["min_p"], eff["presence_penalty"], eff["frequency_penalty"]),
                         (0.0, 0.0, 0.0))


class OsaDeclaration(unittest.TestCase):
    """Format osa-server-declaration/1 as documented in the OSA production README."""
    KEYS = {"format", "model", "settings_fingerprint", "computed_at", "declared_by", "weights", "effective"}
    EFFECTIVE = {"temperature", "top_p", "top_k", "min_p", "repetition_penalty", "presence_penalty",
                 "frequency_penalty", "reasoning_effort"}

    def run_cli(self, tmp):
        home = pathlib.Path(tmp)
        (home / ".omlx").mkdir()
        (home / ".omlx" / "model_settings.json").write_text(json.dumps(
            {"models": {"M": dict(MODEL, forced_ct_kwargs=["reasoning_effort"])}}))
        (home / ".omlx" / "settings.json").write_text(json.dumps({"sampling": GLOBAL}))
        meta = home / "models" / "org" / "M" / ".cache" / "huggingface" / "download"
        meta.mkdir(parents=True)
        for i, r in enumerate(REVS):
            (meta / f"s{i}.safetensors.metadata").write_text(r + "\nx\n")
        out = home / "decl" / "m.json"
        env = dict(os.environ, HOME=str(home))
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "M", "--models-root", str(home / "models"),
                            "--osa-declaration", str(out)], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return out, json.loads(r.stdout)

    def test_file_has_exactly_the_documented_keys_and_types(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, printed = self.run_cli(tmp)
            doc = json.loads(out.read_text())
            self.assertEqual(set(doc), self.KEYS)
            self.assertEqual(doc["format"], "osa-server-declaration/1")
            self.assertEqual(doc["model"], "M")
            self.assertEqual(doc["settings_fingerprint"], printed["fingerprint"])
            self.assertRegex(doc["settings_fingerprint"], r"^[0-9a-f]{12}$")
            self.assertRegex(doc["computed_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?Z$")
            self.assertTrue(1 <= len(doc["weights"]) <= 4)
            self.assertTrue(all(re.fullmatch(r"[0-9a-f]+", w) for w in doc["weights"]))
            self.assertEqual(set(doc["effective"]), self.EFFECTIVE)
            for k in self.EFFECTIVE - {"reasoning_effort"}:
                self.assertIsInstance(doc["effective"][k], (int, float), k)
            self.assertEqual(doc["effective"]["reasoning_effort"], "high (forced)")

    def test_file_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, _ = self.run_cli(tmp)
            self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)


class GgufWeights(unittest.TestCase):
    """GGUF models imported by omlx (~/.omlx/gguf/<model>-<hash>/ links to HF cache blobs):
    the weights revision is the HF snapshot holding those files; without any revision the CLI
    must fail instead of printing an id that leaves the weights out."""
    REV = "3260a77d6f04ad2a5b227b1915b6a1d148140fad"

    def make_home(self, tmp, link_snapshot=True):
        home = pathlib.Path(tmp)
        (home / ".omlx").mkdir()
        (home / ".omlx" / "model_settings.json").write_text(json.dumps({"models": {"G-Q4": MODEL}}))
        (home / ".omlx" / "settings.json").write_text(json.dumps({"sampling": GLOBAL}))
        hub = home / ".cache" / "huggingface" / "hub"
        blob = hub / "blobs" / "ab" / "abcdef"
        blob.parent.mkdir(parents=True)
        blob.write_bytes(b"GGUF")
        other = hub / "blobs" / "cd" / "cdef01"
        other.parent.mkdir(parents=True)
        other.write_bytes(b"GGUF2")
        snap = hub / "models--org--G-GGUF" / "snapshots" / self.REV / "Q4"
        snap.mkdir(parents=True)
        (snap / "G-Q4-00001-of-00001.gguf").symlink_to(blob if link_snapshot else other)
        old = hub / "models--org--G-GGUF" / "snapshots" / "0000aaaa" / "Q4"
        old.mkdir(parents=True)
        (old / "G-Q4-00001-of-00001.gguf").symlink_to(other)
        split = home / ".omlx" / "gguf" / "G-Q4-89afd847dccf" / "split"
        split.mkdir(parents=True)
        (split / "G-Q4-00001-of-00001.gguf").symlink_to(blob)
        return home

    def run_cli(self, home):
        env = {k: v for k, v in os.environ.items() if k not in ("HF_HOME", "HF_HUB_CACHE")}
        env["HOME"] = str(home)
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "G-Q4", "--models-root",
                               str(home / "models")], env=env, capture_output=True, text=True)

    def test_gguf_model_gets_the_revision_of_the_snapshot_holding_its_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_cli(self.make_home(tmp))
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout)
            self.assertEqual(out["weights_revisions"], [self.REV])
            self.assertEqual(out["fingerprint"], fingerprint(MODEL, GLOBAL, [self.REV]))

    def test_no_fingerprint_without_a_weights_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = self.make_home(tmp, link_snapshot=False)
            (home / ".omlx" / "gguf" / "G-Q4-89afd847dccf" / "split" / "G-Q4-00001-of-00001.gguf").unlink()
            r = self.run_cli(home)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(r.stdout, "")
            self.assertIn("no weights revision", r.stderr)


if __name__ == "__main__":
    unittest.main()
