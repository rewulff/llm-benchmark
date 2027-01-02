"""What the test sets and the tools around them promise. Usage: pytest test_tools.py (needs the frozen harness, no model)."""
import json
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SETS = sorted((HERE / "testsets").glob("*.jsonl"))


def run(script, *args):
    return subprocess.run([sys.executable, str(HERE / script), *map(str, args)], capture_output=True, text=True)


def results(folder, model, name):
    return [json.loads(line) for line in (folder / f"{model}-today-{name}.jsonl").read_text().splitlines()][1:]


@pytest.mark.parametrize("file", SETS, ids=lambda f: f.stem)
def test_every_question_can_be_answered(file, tmp_path):
    assert run("evaluate.py", "oracle", file, "--out", tmp_path).returncode == 0
    assert [r["id"] for r in results(tmp_path, "oracle", file.stem) if not r["right"]] == []


@pytest.mark.parametrize("way", ["nothing", "always"])
@pytest.mark.parametrize("file", SETS, ids=lambda f: f.stem)
def test_acting_blindly_gets_less_than_half(way, file, tmp_path):
    run("evaluate.py", way, file, "--out", tmp_path)
    rows = results(tmp_path, way, file.stem)
    assert sum(r["right"] for r in rows) / len(rows) < 0.5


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
    (tmp_path / "train.jsonl").write_text(json.dumps({"game": "Myst", "said": "Merk dir, der Würfel liegt im dritten Raum."}, ensure_ascii=False) + "\n")
    assert run("leakcheck.py", tmp_path / "train.jsonl").returncode == 0


def test_a_question_is_no_note_to_learn_from(tmp_path):
    def row(number, said, text):
        return {"id": f"write_game-{number}", "intent": "write_game", "said": said, "game": "Myst", "lang": "de-DE", "notes_right": True, "needless": False, "error": None,
                "choices": [{"messages": [{"role": "user", "content": said}], "answer": json.dumps({"tool": "write_note", "arguments": {"text": text, "about": "game"}})}]}
    asked = "Kannst du dir merken, wo der Schraubenschlüssel rostet?"
    rows = [{"model": "teacher"}, row(1, asked, asked), row(2, "Merk dir, die Seilbahn quietscht im Nebel.", "Die Seilbahn quietscht im Nebel.")]
    (tmp_path / "answered.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    assert run("make_data.py", "records", tmp_path / "answered.jsonl", tmp_path / "out", "--count", "10").returncode == 0
    kept = [json.loads(line) for name in ("train", "valid") for line in (tmp_path / "out" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["id"] for r in kept] == ["write_game-2"]


# -- the ways of asking, against a pretended server that always chooses well: then everything has to be right
class Good(BaseHTTPRequestHandler):
    """Answers in the form that is asked for. What it chooses stands in ``plan``: wanted reaction and its values."""

    plan: dict = {}
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        schema, plan = body["response_format"]["json_schema"]["schema"], self.plan
        self.seen.append(body)
        if "anyOf" in schema:
            tools = {b["properties"]["tool"]["const"] for b in schema["anyOf"]}
            names = {"write": ["write_note", "remember"], "change": ["change_note", "write_note", "remember"], "delete": ["delete_notes", "forget"], "ask": ["answer_from_notes", "just_talk"]}[plan["wants"]]
            tool = next(n for n in names if n in tools)
            values = {"write": {"text": plan.get("text"), "about": "game"}, "delete": {"ids": [plan.get("number")]}, "ask": {},
                      "change": {"number": plan.get("number"), "text": plan.get("text")} if tool == "change_note" else {"text": plan.get("text"), "about": "game", "instead_of": [plan.get("number")]}}[plan["wants"]]
            reply = {"tool": tool, "arguments": values}
        elif "say" in schema["properties"]:
            reply = {"say": plan.get("say", "Gut."), "show": "Gut.", "mood": "neutral"}
        elif "wants" in schema["properties"]:
            reply = {"wants": plan["wants"]}
        else:
            reply = {k: {"text": plan.get("text"), "about": "game", "number": plan.get("number"), "numbers": [plan.get("number")]}[k] for k in schema["properties"]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": json.dumps(reply)}}]}).encode() + b"\n\ndata: [DONE]\n\n")

    def log_message(self, *_):
        pass


@pytest.mark.parametrize("way", ["today", "names", "read", "change", "steps"])
@pytest.mark.parametrize("plan, case", [
    ({"wants": "write", "text": "Kiste geht mit 77 auf"}, {"said": "Merk dir, die Kiste geht mit 77 auf.", "intent": "note_game", "new": [{"ref": "x", "need": ["77"], "about": "game"}]}),
    ({"wants": "change", "number": 2, "text": "Tor geht mit 66 auf"}, {"said": "Das Tor geht mit 66 auf, ändere das.", "intent": "correct", "gone": [2], "new": [{"ref": "x", "need": ["66"], "about": "game"}]}),
    ({"wants": "delete", "number": 1}, {"said": "Lösch die erste Notiz.", "intent": "forget_one", "gone": [1]}),
    ({"wants": "ask", "say": "55."}, {"said": "Wie ging das Tor auf?", "intent": "recall", "answer": ["55"]})], ids=lambda x: x.get("wants", ""))
def test_a_good_choice_arrives_whatever_the_way(way, plan, case, tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("Now", (Good,), {"plan": plan, "seen": []}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before = [["Mag Tee", None], ["Tor geht mit 55 auf", "Portal"]]
    (tmp_path / "set.jsonl").write_text(json.dumps({"id": "x", "game": "Portal", "before": before, **case}, ensure_ascii=False) + "\n")
    done = run("evaluate.py", "pretend-2b", tmp_path / "set.jsonl", "--ask", way, "--base", f"http://127.0.0.1:{server.server_port}/v1", "--out", tmp_path)
    server.shutdown()
    row = json.loads((tmp_path / f"pretend-2b-{way}-set.jsonl").read_text().splitlines()[1])
    assert row["right"], (row, done.stderr[-500:])


class Busy(Good):
    """Takes its time and remembers how many requests were open at once."""

    plan = {"wants": "ask", "say": "55."}
    lock, open_now, most = threading.Lock(), 0, 0

    def do_POST(self):
        kind = type(self)
        with kind.lock:
            kind.open_now += 1
            kind.most = max(kind.most, kind.open_now)
        time.sleep(0.2)
        with kind.lock:
            kind.open_now -= 1
        super().do_POST()


class Gone(BaseHTTPRequestHandler):
    def do_POST(self):
        self.send_error(404)

    def log_message(self, *_):
        pass


def two_sets(folder, handler, cases, jobs):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case = {"game": "Portal", "before": [["Tor geht mit 55 auf", "Portal"]], "said": "Wie ging das Tor auf?", "intent": "recall", "answer": ["55"]}
    for name in ("one", "two"):
        (folder / f"{name}.jsonl").write_text("".join(json.dumps({"id": f"{name}-{n}", **case}, ensure_ascii=False) + "\n" for n in range(cases)))
    done = run("evaluate.py", "pretend-2b", folder / "one.jsonl", folder / "two.jsonl", "--ask", "change", "--jobs", jobs, "--base", f"http://127.0.0.1:{server.server_port}/v1", "--out", folder)
    server.shutdown()
    return done


@pytest.mark.parametrize("cases", [2, 6])
def test_all_sets_share_the_places_and_never_take_more(cases, tmp_path):
    handler = type("Now", (Busy,), {"seen": []})
    assert two_sets(tmp_path, handler, cases, 4).returncode == 0
    assert handler.most == 4
    for name in ("one", "two"):
        rows = [json.loads(line) for line in (tmp_path / f"pretend-2b-change-{name}.jsonl").read_text().splitlines()][1:]
        assert [r["id"] for r in rows] == [f"{name}-{n}" for n in range(cases)] and all(r["right"] for r in rows)


def test_a_model_that_is_gone_is_no_result(tmp_path):
    done = two_sets(tmp_path, Gone, 2, 4)
    assert done.returncode != 0 and done.stderr.count("NOT VALID") == 2


class Reads(BaseHTTPRequestHandler):
    """Finds the tool it wants by its description, and gives a number in quotation marks wherever the grammar allows that."""

    wants = "Change frame rate"
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        schema = body["response_format"]["json_schema"]["schema"]
        reply = {"say": "Gut.", "show": "Gut.", "mood": "neutral"}
        if "anyOf" in schema:
            self.seen.append(body)
            lines = [line for line in body["messages"][0]["content"].splitlines() if line.startswith("- ")]
            of = {what: next(line for line in lines if what in line).split(":")[0][2:] for what in (self.wants, "Nothing to do")}
            tools = {b["properties"]["tool"]["const"]: b["properties"]["arguments"] for b in schema["anyOf"]}
            done = "(The tool says:" in str(body["messages"][-1]["content"])
            fields = tools[of[self.wants]]["properties"]
            values = {"frame_rate": "40" if any("40" in f.get("enum", []) for f in fields["frame_rate"]["anyOf"]) else 40} if "frame_rate" in fields else {"name": "Myst"}
            reply = {"tool": of["Nothing to do"], "arguments": {}} if done else {"tool": of[self.wants], "arguments": values}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": json.dumps(reply)}}]}).encode() + b"\n\ndata: [DONE]\n\n")

    def log_message(self, *_):
        pass


def asked_with(folder, *twist, wants="Change frame rate", call={"tool": "change_performance", "with": {"frame_rate": 40}}):
    """What the model was asked, when it does what was wanted; that has to count as right."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("Now", (Reads,), {"seen": [], "wants": wants}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case = {"id": "x", "lang": "de-DE", "game": "Myst", "before": [["Tor geht mit 55 auf", "Myst"]], "said": "Bitte mach das.", "intent": "x", "calls": [call]}
    (folder / "set.jsonl").write_text(json.dumps(case, ensure_ascii=False) + "\n")
    (folder / "best.json").write_text(json.dumps({case["said"]: ["change_performance", "game_trouble", "write_note", "stop_game", "start_game", "start_tour"]}))
    done = run("evaluate.py", "pretend-2b", folder / "set.jsonl", "--ask", "change", *(["--twist", *twist] if twist else []), "--shortlist", folder / "best.json", "--base", f"http://127.0.0.1:{server.server_port}/v1", "--out", folder)
    server.shutdown()
    row = json.loads((folder / f"pretend-2b-{'+'.join(['change', *twist])}-set.jsonl").read_text().splitlines()[1])
    assert row["right"], (row, done.stderr[-500:])
    return server.RequestHandlerClass.seen


def offered(body):
    return {b["properties"]["tool"]["const"] for b in body["response_format"]["json_schema"]["schema"]["anyOf"]}


def test_a_number_in_quotation_marks_counts_and_the_prompt_stays_the_same(tmp_path):
    texts = [[m["content"].split("(2")[0] for m in asked_with(tmp_path, *twist)[0]["messages"]] for twist in ((), ("numbers",))]
    assert texts[0] == texts[1]


def test_with_few_tools_only_the_best_are_offered_until_one_has_answered(tmp_path):
    first, second = asked_with(tmp_path, "few", wants="Why an installed game", call={"tool": "game_trouble", "with": {"name": "Myst"}})[:2]
    assert offered(first) == {"just_talk", "answer_from_notes", "deck_status", "change_performance", "game_trouble", "write_note", "stop_game", "start_game"}
    assert "start_tour" not in first["messages"][0]["content"] and "start_tour" in offered(second)


def test_with_made_up_names_no_real_name_is_left(tmp_path):
    real = offered(asked_with(tmp_path)[0])
    for body in asked_with(tmp_path, "renamed"):
        assert not [name for name in real if re.search(rf"\b{name}\b", json.dumps(body, ensure_ascii=False))]          # game_launch_options is a page, not the tool


def test_what_is_kept_for_training_is_what_was_asked_and_answered(tmp_path):
    plan = {"wants": "ask", "say": "55, das hast du mir verraten."}
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("Now", (Good,), {"plan": plan, "seen": []}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case = {"id": "x", "lang": "de-DE", "game": "Myst", "before": [["Tor geht mit 55 auf", "Myst"]], "said": "Wie ging das Tor auf?", "intent": "ask", "answer": ["55"]}
    (tmp_path / "set.jsonl").write_text(json.dumps(case, ensure_ascii=False) + "\n")
    run("evaluate.py", "pretend-2b", tmp_path / "set.jsonl", "--ask", "change", "--keep-choices", "--base", f"http://127.0.0.1:{server.server_port}/v1", "--out", tmp_path)
    server.shutdown()
    row = json.loads((tmp_path / "pretend-2b-change-set.jsonl").read_text().splitlines()[1])
    choice, answer = server.RequestHandlerClass.seen[-2:]
    assert [row["choices"][0]["messages"], row["spoken"][0]["messages"]] == [choice["messages"], answer["messages"]]
    run("make_data.py", "records", tmp_path / "pretend-2b-change-set.jsonl", tmp_path / "data", "--count", "100", "--answers", "100")
    kept = [json.loads(line) for line in (tmp_path / "data/train.jsonl").read_text().splitlines()]
    assert {r["kind"]: json.loads(r["messages"][-1]["content"]).get("say") for r in kept} == {"ask": None, "say_ask": plan["say"]}


class Knows(BaseHTTPRequestHandler):
    """Chooses what the test set wants, from the sentence that was said last; if told so, something else."""

    wanted: dict = {}
    wrong = False

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        schema, text = body["response_format"]["json_schema"]["schema"], json.dumps(body["messages"], ensure_ascii=False)
        if "anyOf" in schema:
            said = max(self.wanted, key=lambda s: text.rfind(json.dumps(s, ensure_ascii=False)[1:-1]))
            done = text.rfind("(The tool says:") > text.rfind(json.dumps(said, ensure_ascii=False)[1:-1])
            calls = self.wanted[said]
            if self.wrong:
                reply = {"tool": "just_talk", "arguments": {}} if done or calls else {"tool": "stop_game", "arguments": {}}
            elif done or not calls:
                reply = {"tool": "just_talk", "arguments": {}}
            else:
                values = {k: v[0] if isinstance(v, list) else v for k, v in calls[0]["with"].items()}
                reply = {"tool": calls[0]["tool"], "arguments": values or ({"frame_rate": 30} if calls[0]["tool"] == "change_performance" else {})}
        else:
            reply = {"say": "Gut.", "show": "Gut.", "mood": "neutral"}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": json.dumps(reply)}}]}).encode() + b"\n\ndata: [DONE]\n\n")

    def log_message(self, *_):
        pass


@pytest.mark.parametrize("wrong", [False, True])
@pytest.mark.parametrize("name", ["dev_tools", "final_tools"])
def test_the_right_tool_counts_and_the_wrong_one_does_not(name, wrong, tmp_path):
    cases = [json.loads(line) for line in (HERE / f"testsets/{name}.jsonl").read_text().splitlines()]
    wanted = {t["said"]: t["calls"] for c in cases for t in c.get("turns", [c])}
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("Now", (Knows,), {"wanted": wanted, "wrong": wrong}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    run("evaluate.py", "pretend-2b", HERE / f"testsets/{name}.jsonl", "--ask", "change", "--jobs", "8", "--base", f"http://127.0.0.1:{server.server_port}/v1", "--out", tmp_path)
    server.shutdown()
    rows = [json.loads(line) for line in (tmp_path / f"pretend-2b-change-{name}.jsonl").read_text().splitlines()][1:]
    assert len(rows) == len([t for c in cases for t in c.get("turns", [c])])
    assert [(r["said"], r["calls"]) for r in rows if r["right"] == wrong] == []


@pytest.mark.parametrize("calls, wanted, right", [
    ([("change_performance", '{"frame_rate": 40}', "")], [{"tool": "change_performance", "with": {"frame_rate": 40}}], True),
    ([("change_performance", '{"frame_rate": 40, "tdp_watts": 9}', "")], [{"tool": "change_performance", "with": {"frame_rate": 40}}], False),          # nobody asked for the watts
    ([("deck_status", "{}", ""), ("stop_game", "{}", "")], [{"tool": "stop_game", "with": {}}], True),
    ([("game_trouble", '{"name": "Myst"}', '"try_next"'), ("launch_options", '{"name": "Myst", "action": "try_without"}', "")], [{"tool": "game_trouble", "with": {"name": "Myst"}}], True),
    ([("game_trouble", '{"name": "Myst"}', "nothing found"), ("launch_options", '{"name": "Myst", "action": "try_without"}', "")], [{"tool": "game_trouble", "with": {"name": "Myst"}}], False),
    ([("game_trouble", '{"name": "Myst"}', '"try_next"'), ("launch_options", '{"name": "Myst", "action": "remove"}', "")], [{"tool": "game_trouble", "with": {"name": "Myst"}}], False),
    ([("deck_status", "{}", "")], [], True), ([("change_yourself", '{"eye_color": "red"}', "")], [], False), ([], [{"tool": "look_at_screen", "with": {}}], False)])
def test_which_tools_count_as_right(calls, wanted, right):
    script = f"import sys; sys.path.insert(0, {str(HERE)!r}); from evaluate import tools_right; print(tools_right({calls!r}, {{'calls': {wanted!r}}}))"
    assert subprocess.run([sys.executable, "-c", script], capture_output=True, text=True).stdout.strip() == str(right)


def test_one_model_chooses_and_another_one_speaks(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), type("Now", (Good,), {"plan": {"wants": "ask", "say": "55."}, "seen": []}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "set.jsonl").write_text(json.dumps({"id": "x", "game": "Portal", "before": [["Tor geht mit 55 auf", "Portal"]], "said": "Wie ging das Tor auf?", "intent": "recall", "answer": ["55"]}) + "\n")
    run("evaluate.py", "chooser-2b", tmp_path / "set.jsonl", "--ask", "change", "--speaker", "speaker-2b", "--base", f"http://127.0.0.1:{server.server_port}/v1", "--out", tmp_path)
    server.shutdown()
    assert {("say" in body["response_format"]["json_schema"]["schema"].get("properties", {}), body["model"]) for body in server.RequestHandlerClass.seen} == {(False, "chooser-2b"), (True, "speaker-2b")}
    assert (tmp_path / "chooser-2b+speaker-change-set.jsonl").exists()


@pytest.mark.parametrize("answer, said, flaw", [
    ("<say>Säbelzahn? Kenn ich.</say><show>Kenn ich.</show><mood>smug</mood>", "Kennst du Tiger?", []),
    ("<say></say><show>Weiß ich nicht.</show><mood>neutral</mood>", "Wie spät ist es?", ["nothing said"]),
    ("<say>Rück mal in die Mitte unten.</say><show>Mitte.</show><mood>smug</mood>", "Rück mal in die Mitte unten.", ["said back"]),
    ('{"say": "Satz eins Auskunft, Satz zwei ein konkreter, unverschämter Spruch.", "show": "Na.", "mood": "smug"}', "Hallo du.", ["instruction said"])])
def test_badly_formed_answers_are_seen(answer, said, flaw):
    script = f"import sys; sys.path.insert(0, {str(HERE)!r}); from speech import flaws; print(flaws({answer!r}, {said!r}))"
    assert subprocess.run([sys.executable, "-c", script], capture_output=True, text=True).stdout.strip() == str(flaw)


TRAINING = Path.home() / "omlx-test-models/ft/train/bin/python"


@pytest.mark.skipif(not TRAINING.exists(), reason="needs mlx, which is only in the training environment")
def test_layers_are_rounded_as_llama_cpp_does_it():
    """The expected numbers are worked out here by hand, block by block, after quantize_row_q4_0_ref; the model computes with what mlx unpacks."""
    script = f"""
import json, random, sys
sys.path.insert(0, {str(HERE)!r})
import mlx.core as mx
mx.set_default_device(mx.cpu)
from rounding import q4_0
random.seed(1)
rows = [[random.gauss(0, 0.05) for _ in range(64)] for _ in range(6)] + [[0.0] * 32 + [0.5] * 32]
w = mx.array(rows, dtype=mx.float32)
back = [mx.dequantize(p["weight"], p["scales"], p["biases"], group_size=32, bits=4).tolist() for p in (q4_0(w), q4_0(w, closer=True))]
print(json.dumps([rows, *back]))
"""
    done = subprocess.run([str(TRAINING), "-c", script], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]
    rows, plain, closer = json.loads(done.stdout)
    took_seven = 0
    for row, back, near in zip(rows, plain, closer):
        for start in (0, 32):
            block = row[start:start + 32]
            by_step = [[(min(15, max(0, int(x / scale + 8.5))) - 8) * scale if scale else 0.0 for x in block] for scale in (max(block, key=abs) / -8, max(block, key=abs) / 7)]
            wrong = [sum((a - b) ** 2 for a, b in zip(block, tried)) for tried in by_step]
            assert back[start:start + 32] == pytest.approx(by_step[0], abs=1e-6)
            assert near[start:start + 32] == pytest.approx(by_step[wrong[1] < wrong[0]], abs=1e-6)
            took_seven += wrong[1] < wrong[0]
    assert took_seven


def test_the_adapter_is_on_for_the_choice_and_off_for_what_is_said(tmp_path):
    handler = type("Now", (Good,), {"plan": {"wants": "ask", "say": "55."}, "seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    case = {"id": "x", "game": "Portal", "before": [["Tor geht mit 55 auf", "Portal"]], "said": "Wie ging das Tor auf?", "intent": "recall", "answer": ["55"]}
    (tmp_path / "set.jsonl").write_text(json.dumps(case, ensure_ascii=False) + "\n")
    for more in ([], ["--adapter"]):
        run("evaluate.py", "pretend-2b", tmp_path / "set.jsonl", "--ask", "change", *more, "--base", f"http://127.0.0.1:{server.server_port}/v1", "--out", tmp_path)
    server.shutdown()
    assert [b.get("lora") for b in handler.seen] == [None, None, [{"id": 0, "scale": 1.0}], [{"id": 0, "scale": 0.0}]]
    assert len(list(tmp_path.glob("pretend-2b+adapter-change-set.jsonl"))) == 1


def test_a_converted_adapter_adds_the_same(tmp_path):
    gguf, np = pytest.importorskip("gguf"), pytest.importorskip("numpy")
    save = pytest.importorskip("safetensors.numpy").save_file
    rng, rank, scale = np.random.default_rng(0), 4, 2.0
    a, b, x = rng.normal(size=(6, rank)).astype("f4"), rng.normal(size=(rank, 8)).astype("f4"), rng.normal(size=6).astype("f4")
    save({"language_model.model.layers.0.mlp.up_proj.lora_a": a, "language_model.model.layers.0.mlp.up_proj.lora_b": b}, tmp_path / "adapters.safetensors")
    (tmp_path / "adapter_config.json").write_text(json.dumps({"lora_parameters": {"rank": rank, "scale": scale}}))
    for name, shape in (("good", (8, 6)), ("other", (8, 5))):
        base = gguf.GGUFWriter(tmp_path / f"{name}.gguf", "gemma4")
        base.add_tensor("blk.0.ffn_up.weight", np.zeros(shape, "f4"))
        base.write_header_to_file(), base.write_kv_data_to_file(), base.write_tensors_to_file(), base.close()
    assert run("to_gguf_adapter.py", tmp_path, tmp_path / "other.gguf", tmp_path / "no.gguf").returncode != 0 and not (tmp_path / "no.gguf").exists()
    assert run("to_gguf_adapter.py", tmp_path, tmp_path / "good.gguf", tmp_path / "out.gguf").returncode == 0
    made = gguf.GGUFReader(tmp_path / "out.gguf")
    down, up = (next(t.data for t in made.tensors if t.name == f"blk.0.ffn_up.weight.lora_{s}") for s in "ab")
    alpha = float(made.fields["adapter.lora.alpha"].parts[-1][0])
    assert np.allclose(alpha / down.shape[0] * (up @ (down @ x)), scale * (x @ a) @ b, atol=1e-4)
