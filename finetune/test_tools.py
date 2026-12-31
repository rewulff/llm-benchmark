"""What the test sets and the tools around them promise. Usage: pytest test_tools.py (needs the frozen harness, no model)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SETS = sorted((HERE / "testsets").glob("*.jsonl"))


def run(script, *args):
    return subprocess.run([sys.executable, str(HERE / script), *map(str, args)], capture_output=True, text=True)


def results(folder, model, name):
    return [json.loads(line) for line in (folder / f"{model}-{name}.jsonl").read_text().splitlines()][1:]


@pytest.mark.parametrize("file", SETS, ids=lambda f: f.stem)
def test_every_question_can_be_answered(file, tmp_path):
    assert run("evaluate.py", "oracle", file, "--out", tmp_path).returncode == 0
    assert [r["id"] for r in results(tmp_path, "oracle", file.stem) if not r["right"]] == []


@pytest.mark.parametrize("way", ["nothing", "always"])
@pytest.mark.parametrize("file", SETS, ids=lambda f: f.stem)
def test_acting_blindly_gets_a_third_at_most(way, file, tmp_path):
    run("evaluate.py", way, file, "--out", tmp_path)
    rows = results(tmp_path, way, file.stem)
    assert sum(r["right"] for r in rows) / len(rows) < 0.34


def test_sets_do_not_overlap():
    assert run("leakcheck.py", "--self").returncode == 0


@pytest.mark.parametrize("record", [
    {"game": "Hades", "said": "Merk dir, der Weg ist links."},                                              # a reserved game
    {"game": "Portal", "said": "Scratch that one, please."},                                                # a reserved wording
    {"game": "Portal", "intent": "count", "said": "Und wie lang ist die Liste jetzt?"},                       # a reserved intent
    {"game": "Portal", "said": "Die Zahl an der Wand ist 6154."},                                           # a code of the tests
    {"game": "Portal", "said": "Merk dir, der Schlüssel passt nur in die Kellertür."},                      # nearly a sentence of the tests
    {"messages": [{"role": "user", "content": 'Notes\n\nThat was the background. The user says now: "Merk dir bitte, das rechte Hinterrad hat einen Platten."'}]}])
def test_leaks_are_found(record, tmp_path):
    (tmp_path / "train.jsonl").write_text(json.dumps(record, ensure_ascii=False) + "\n")
    assert run("leakcheck.py", tmp_path / "train.jsonl").returncode == 1


def test_clean_data_passes(tmp_path):
    (tmp_path / "train.jsonl").write_text(json.dumps({"game": "Portal", "said": "Merk dir, der Würfel liegt im dritten Raum."}, ensure_ascii=False) + "\n")
    assert run("leakcheck.py", tmp_path / "train.jsonl").returncode == 0
