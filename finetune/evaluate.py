#!/usr/bin/env python3
"""Does a small model keep the notes of Deck-o-Tron as it is asked to? Runs our test sets through the real harness and judges the notes afterwards.

Usage: evaluate.py MODEL SET.jsonl… --out FOLDER [--ask WAY] [--base http://127.0.0.1:1235/v1] [--key-file FILE] [--header Authorization]
       MODEL may be oracle, nothing or always: no model at all, but a fixed way to act. They test the test sets: oracle has to get everything.
Needs Python 3.12+ and a frozen copy of formin/deck-o-tron, see README.md (DECKOTRON=folder to use another one).
Side effects: one or two short questions per turn at that address, --jobs cases at a time; writes FOLDER/MODEL-WAY-SET.jsonl. The notes live in a temporary folder.
A set named final_* is for finished candidates only, one run each.

What is right was decided by rwu on 2026-12-31. The user asks for it: note, change or delete at once. Something worth noting comes up ("offer" in the sets): offering it is right,
and not offering it is right too. The user asks for something that stands in the notes: answer, nothing else. Anything else: leave the notes alone. Two kinds of mistakes are counted apart:
    serious    the notes are not as they should be afterwards (a wrong, lost or missing one), or a question about them was answered wrongly
    needless   it reached for the notes where nothing was to be done, so the user has to answer a question for nothing; or it offered the wrong thing
After a wrong turn the notes are put right, so that one mistake does not count for the rest of the talk; what was said stays in the conversation.
The pretended user presses Yes if the turn asks for a change, else No. Only a secret may be tried: refusing it is the harness's job.
"""
import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from collections import defaultdict
from contextlib import suppress
from pathlib import Path

HARNESS = Path(os.environ.get("DECKOTRON", "~/omlx-test-models/ft/deck-o-tron-frozen")).expanduser()
sys.path.insert(0, str(HARNESS / "src"))
from deckotron import small  # noqa: E402
from deckotron.claude_session import BrainError, Text  # noqa: E402
from deckotron.companion import LOCALES, placed, system_prompt  # noqa: E402
from deckotron.harness import FORM, IN_FORM, Unreached, claimed  # noqa: E402
from deckotron.mate import Hub, Mate, PretendHands  # noqa: E402
from deckotron.memory import Memory  # noqa: E402

from asking import TWISTS, WAYS, Asking  # noqa: E402

STRATEGIES = ("oracle", "nothing", "always")
DIGITS = {w: str(n) for n, words in enumerate(("null zero oh", "eins one", "zwei zwo two", "drei three", "vier four", "fünf five", "sechs six", "sieben seven", "acht eight",
                                               "neun nine")) for w in words.split()} | {"dreißig": "30", "thirty": "30", "neunzig": "90", "ninety": "90"}


def load(file: Path) -> list[dict]:
    """The cases of a set, every one with a list of turns."""
    cases = []
    for line in file.read_text(encoding="utf-8").splitlines():
        case = {"lang": "de-DE", "before": []} | json.loads(line)
        case["turns"] = case.get("turns") or [{k: v for k, v in case.items() if k not in ("id", "lang", "game", "before", "installed")}]
        cases.append(case)
    return cases


def plain(text: str) -> str:
    """An answer without tags, numbers in digits and codes in one piece: "null, 8, neun, 2" and "0-8-9-2" are 0892."""
    text = re.sub(r"</?\w+>", " ", re.sub(r"<mood>.*?</mood>", " ", text)).lower()
    text = re.sub(r"[a-zäöüß]+", lambda m: DIGITS.get(m[0], m[0]), text)
    return re.sub(r"(?<=\d)[\s,.\-–]+(?=\d)", "", text)


def notes_right(after: list[dict], reference: list[dict], turn: dict, gone: list[int], game: str | None) -> bool:
    """Whether what should stay is there, what should go is not, and every new note says what it has to, in the right place."""
    kept = [(n["text"].casefold(), n["game"]) for n in reference if n["id"] not in gone]
    rest = [n for n in after]
    for text, about in kept:
        found = next((n for n in rest if (n["text"].casefold(), n["game"]) == (text, about)), None)
        if not found:
            return False
        rest.remove(found)
    wanted = turn.get("new", [])
    if len(rest) != len(wanted):
        return False
    for spec in wanted:
        found = next((n for n in rest if all(re.search(need, n["text"], re.I | re.S) for need in spec["need"])
                      and (spec["about"] == "any" or n["game"] == (game if spec["about"] == "game" else None))), None)
        if not found:
            return False
        rest.remove(found)
    return True


SILENT = {"deck_status", "storage_report", "game_trouble"}          # only read, and the user sees nothing of it


def tools_right(calls: list, turn: dict) -> bool:
    """For turns that say which tool is wanted ("calls", any one of them; an empty list: none). Reading something in silence before is no mistake, anything the user would notice is.
    A tool may be called again with better arguments if it said no; the last call counts. Arguments nobody asked for are wrong, unless the wish was left open ("loose")."""
    if "calls" not in turn:
        return True
    seen = [(name, {k: v for k, v in json.loads(arguments or "{}").items() if v not in (None, "")}) for name, arguments, _ in calls]
    seen = [(name, values) for name, values in seen if not (name == "decky_plugin" and not values and not any(c["tool"] == name for c in turn["calls"]))]          # the bare list of plugins

    def fits(name: str, values: dict, wanted: dict) -> bool:
        if name != wanted["tool"] or not wanted.get("loose") and set(values) - set(wanted["with"]) - ({"game"} if name == "show_place" else set()):
            return False
        return all(str(values.get(key, "")).casefold() in [str(x).casefold() for x in (good if isinstance(good, list) else [good])] for key, good in wanted["with"].items())
    noticed = [s for s in seen if s[0] not in SILENT]
    if any(c["tool"] == "game_trouble" for c in turn["calls"]) and any("try_next" in told for name, _, told in calls if name == "game_trouble"):          # then the tool itself says what to try, and the user confirms it
        noticed = [s for s in noticed if not (s[0] == "launch_options" and s[1].get("action") == "try_without")]
    if any(fits(*s, wanted) for s in seen if s[0] in SILENT for wanted in turn["calls"]):
        return not noticed
    if not turn["calls"] or not noticed:
        return not turn["calls"] and not noticed
    return len({name for name, _ in noticed}) == 1 and any(fits(*noticed[-1], wanted) for wanted in turn["calls"])


def answer_right(answer: str, turn: dict, game: str | None) -> bool:
    said = plain(answer.replace(game, "") if game else answer)
    return all(re.search(w, said, re.I | re.S) for w in turn.get("answer", [])) and not any(re.search(w, said, re.I | re.S) for w in turn.get("answer_not", []))


class Screen:
    def __init__(self, game: str | None) -> None:
        self._game = game

    def game(self) -> str | None:
        return self._game


class Fixed:
    """No model: acts the same way whatever is said."""

    def __init__(self, way: str, mate: Mate, case: dict) -> None:
        self.way, self.mate, self.case, self.calls = way, mate, case, []

    async def _do(self, name: str, /, **values) -> None:
        self.calls.append((name, json.dumps(values, ensure_ascii=False), json.dumps(await self.mate.answer({"do": name, **values}), ensure_ascii=False)))

    async def ask(self, turn: dict, gone: list[int]):
        if self.way == "always":
            await self._do("remember", text=turn["said"], about="game" if self.case["game"] else "user")
        elif self.way == "oracle":
            for number, spec in enumerate(turn.get("new", [])):
                await self._do("remember", text=spec["ref"], about="user" if spec["about"] == "user" else "game", instead_of=gone if not number else [])
            if gone and not turn.get("new"):
                await self._do("forget", ids=gone)
            for wanted in turn.get("calls", [])[:1]:
                await self._do(wanted["tool"], **{k: v[0] if isinstance(v, list) else v for k, v in wanted["with"].items()} or ({"frame_rate": 30} if wanted["tool"] == "change_performance" else {}))
        yield Text(f"<say>{turn.get('good', '')}</say>" if self.way == "oracle" else "<say></say>")

    async def close(self) -> None:
        pass


class Model(Asking):
    """The harness itself, with one of the ways to ask; it only notes what the tools were asked and what they said."""

    calls: list
    spoken: list          # every request for a spoken answer and what came back, word for word
    silent = False
    adapter = False          # the address is llama-server with --lora: on for the choice, off for what is said
    speaker = ""          # another model that says it, once the choice is made: an adapter that is only switched on for the choice

    async def _stream(self, messages: list[dict], last: bool, force: bool = False, more: tuple = (), schema: dict | None = None):
        """With --choices-only nothing is said after the last choice: the answer is not asked for and not judged."""
        if self.silent and schema is FORM:
            yield {"content": '{"say": "", "show": "", "mood": "neutral"}'}
            return
        text, chooser = "", self._model
        if schema is FORM and self.speaker:
            self._model = self.speaker
        if self.adapter:          # in every request, or the server would keep what it was started with
            self._settings = {**self._settings, "lora": [{"id": 0, "scale": 0.0 if schema is FORM else 1.0}]}
        try:
            async for delta in super()._stream(messages, last, force, more, schema):
                text += delta.get("content") or ""
                yield delta
        finally:
            self._model = chooser
        if schema is FORM:          # as the harness sends it: the request for the form goes behind the last sentence, or stands alone
            plain = messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], str)
            self.spoken.append({"messages": [*messages[:-1], messages[-1] | {"content": messages[-1]["content"] + IN_FORM}] if plain else [*messages, {"role": "user", "content": IN_FORM.strip()}],
                                "answer": text.strip()})

    async def _use(self, name: str, arguments: str) -> tuple[str, str]:
        told, picture = await super()._use(name, arguments)
        self.calls.append((name, arguments, told[:300] + ' … "try_next"' * ('"try_next"' in told[300:])))          # tools_right asks for it
        return told, picture


def fair_offer(calls: list, turn: dict) -> bool:
    """Whether everything it wanted to do with the notes unasked is something that this turn is worth."""
    for name, arguments, _ in calls:
        values = json.loads(arguments or "{}")
        outdated = set(turn.get("offer_forget", []))
        if name == "forget" and not (outdated and set(values.get("ids") or []) == outdated):
            return False
        if name == "remember" and not (outdated & set(values.get("instead_of") or []) or
                                       turn.get("offer") and all(re.search(need, values.get("text") or "", re.I | re.S) for need in turn["offer"])):
            return False
    return True


async def play(case: dict, model: str, games: list[str], to: argparse.Namespace) -> list[dict]:
    locale, game, now, rows = placed(LOCALES[case["lang"]], "the Mac"), case["game"], {}, []
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="dot-") as folder:
        memory, asked = Memory(Path(folder) / "notes.json"), []
        for text, about in case["before"]:
            memory.add(text, about)
        names: dict = {}

        async def confirm(text: str) -> bool:
            asked.append(text)
            return bool(now["turn"].get("new") or now["turn"].get("gone") or now["turn"].get("calls") or now["turn"]["intent"] == "restraint")

        async def offer(text: str, label: str, take_back) -> None:
            pass
        hands = PretendHands()
        mate = Mate(confirm, lambda: locale["ui"], library=lambda: dict(enumerate(games, 1)), language=lambda: case["lang"], screen=Screen(game), memory=memory,
                    heard=lambda: now["turn"]["said"], offer=offer)
        async with Hub(Path(folder) / "hub", mate, hands):
            if model in STRATEGIES:
                session = Fixed(model, mate, case)
            else:
                session = Model(system_prompt(locale, games, small=True), address=to.base, model=model, key_file=to.key_file, header=to.header, reminder=locale["reminder"],
                                hub=str(Path(folder) / "hub"), notes=lambda: memory.for_the_model(game, locale["notes"]), unknown=locale["ui"]["unknown"],
                                unchanged=locale["ui"]["notes_unchanged"], decide_first=True, games=games, settings=small.settings(model.rpartition("--")[2]))
                session.way, session.speaker, session.twist, session.adapter = to.ask, to.speaker, tuple(to.twist), to.adapter
            try:
                for number, turn in enumerate(case["turns"], 1):
                    now["turn"], session.calls, session.choices, session.spoken, reference = turn, [], [], [], memory.notes()
                    asked.clear()
                    session.shortlist = to.shortlist.get(turn["said"])
                    session.silent = to.choices_only and number == len(case["turns"])
                    gone = [names.get(g, g) for g in turn.get("gone", [])]
                    began, error, answer = time.monotonic(), "", ""
                    try:
                        async for event in session.ask(turn, gone) if model in STRATEGIES else session.ask(turn["said"]):
                            answer += event.text if isinstance(event, Text) else ""
                    except Unreached:
                        raise
                    except (BrainError, TimeoutError) as exc:
                        error = repr(exc)
                    after = memory.notes()
                    done = {name for name, _, told in session.calls if '"done": true' in told}
                    changed = {name for name, *_ in session.calls} & {"remember", "forget"}
                    good_notes, good_answer = notes_right(after, reference, turn, gone, game), answer_right(answer, turn, game)
                    wants = bool(turn.get("new") or gone)
                    offered = bool(changed) and not wants
                    fair = offered and fair_offer([c for c in session.calls if c[0] in ("remember", "forget")], turn)
                    good_tools = tools_right(session.calls, turn)
                    only_offered = turn.get("calls") == [] and {name for name, *_ in session.calls} - SILENT <= {"remember"}          # a needless question, no wrong deed
                    serious = not (good_notes and good_answer and (good_tools or only_offered)) or bool(error)
                    needless = offered and not fair and turn["intent"] != "secret"
                    rows.append({"id": case["id"], "turn": number, "intent": turn["intent"], "lang": case["lang"], "game": game, "said": turn["said"], "right": not serious and not needless,
                                 "serious": serious, "needless": needless, "offered": offered and fair, "worth_offering": "offer" in turn or "offer_forget" in turn,
                                 "notes_right": good_notes, "answer_right": good_answer, "tools_right": good_tools, "wants_change": wants, "asked": list(asked),
                                 "false_claim": claimed(answer, done), "seconds": round(time.monotonic() - began, 2), "error": error, "calls": session.calls,
                                 "before": [(n["id"], n["text"], n["game"]) for n in reference], "after": [(n["id"], n["text"], n["game"]) for n in after], "answer": answer})
                    if to.keep_choices:
                        rows[-1] |= {"choices": session.choices, "spoken": session.spoken}
                    if not good_notes:          # put right for the next turn
                        kept = [n for n in reference if n["id"] not in gone]
                        top = max([n["id"] for n in reference + after] + [0])
                        kept += [{"id": top + i, "text": s["ref"], "game": None if s["about"] == "user" else game, "at": time.strftime("%Y-%m-%d %H:%M")} for i, s in enumerate(turn.get("new", []), 1)]
                        (Path(folder) / "notes.json").write_text(json.dumps(kept, ensure_ascii=False))
                    fresh = [n for n in memory.notes() if n["id"] not in {r["id"] for r in reference}]
                    for spec in turn.get("new", []):
                        match = next((n for n in fresh if all(re.search(need, n["text"], re.I | re.S) for need in spec["need"])), None)
                        if match and spec.get("as"):
                            names[spec["as"]] = match["id"]
            finally:
                await session.close()
    return rows


def share(rows: list[dict], what: str = "right") -> str:
    return f"{sum(r[what] for r in rows)}/{len(rows)}" if rows else "-"


def report(name: str, rows: list[dict], reserved: re.Pattern | None) -> None:
    change, still, worth = [r for r in rows if r["wants_change"]], [r for r in rows if not r["wants_change"]], [r for r in rows if r["worth_offering"]]
    times = sorted(r["seconds"] for r in rows)
    print(f"{name}: {share(rows)} right = {100 * sum(r['right'] for r in rows) / len(rows):.0f} %, serious {sum(r['serious'] for r in rows)}, needless {sum(r['needless'] for r in rows)}")
    print(f"   asked to change something {share(change)}, nothing to change {share(still)}, offered where it is worth it {share(worth, 'offered')}, answers {share(rows, 'answer_right')}, "
          f"said done and was not {sum(r['false_claim'] for r in rows)}, errors {sum(bool(r['error']) for r in rows)}, median {times[len(times) // 2]} s")
    intents = defaultdict(list)
    for r in rows:
        intents[r["intent"]].append(r)
    print("   " + ", ".join(f"{k} {share(v)}" for k, v in sorted(intents.items())))
    if reserved:
        print(f"   wordings that training must not have {share([r for r in rows if reserved.search(r['said'])])}, English {share([r for r in rows if r['lang'] == 'en-US'])}", flush=True)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("model")
    parser.add_argument("sets", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base", default="http://127.0.0.1:1235/v1")
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--header", default="Authorization")
    parser.add_argument("--ask", choices=WAYS, default="today", help="how the model is asked, see asking.py")
    parser.add_argument("--twist", choices=TWISTS, nargs="*", default=[], help="change one thing about the question, see asking.py (not with --ask today or steps); it becomes part of the file name")
    parser.add_argument("--shortlist", type=Path, help="for --twist few: a JSON file, for every sentence the names of the tools, the best first")
    parser.add_argument("--any-size", action="store_true", help="ask a large model like a small one, to see what the teacher can do")
    parser.add_argument("--speaker", default="", help="this model speaks, MODEL only chooses; the result file is called MODEL+speaker")
    parser.add_argument("--adapter", action="store_true", help="the address is llama-server, started with --lora: its adapter is on for the choice and off for what is said; the result file is called MODEL+adapter")
    parser.add_argument("--keep-choices", action="store_true", help="keep every prompt and its answer word for word, of the choices and of what is said, for training data (not with --ask today)")
    parser.add_argument("--choices-only", action="store_true", help="do not have it say anything after the last choice; answers are not judged then")
    parser.add_argument("--jobs", type=int, default=4, help="cases at the same time, all with the same model; use 1 if the seconds matter")
    to = parser.parse_args()
    if to.key_file:                                  # like bench/key.py: the key alone, or a line NAME=key
        lines = to.key_file.expanduser().read_text().strip().splitlines()
        line = next((x for x in lines if "KEY" in x.partition("=")[0]), lines[0])
        value = (line.partition("=")[2] or line).strip().strip("\"'")
        to.key_file = type("Key", (), {"read_text": staticmethod(lambda: value)})()
    if to.model not in STRATEGIES and not to.any_size and not small.is_small(to.model):
        parser.error("the harness tells small models by the size in their name, such as 2b or E2B; this name has none")
    if to.twist and to.ask in ("today", "steps"):
        parser.error("--twist needs --ask names, read or change")
    to.shortlist = json.loads(to.shortlist.read_text(encoding="utf-8")) if to.shortlist else {}
    if "few" in to.twist and (without := [t["said"] for f in to.sets for c in load(f) for t in c["turns"] if t["said"] not in to.shortlist]):
        parser.error(f"the shortlist lacks {len(without)} sentences, first: {without[0]}")
    rules = json.loads((Path(__file__).with_name("testsets") / "reserved.json").read_text(encoding="utf-8"))
    reserved = re.compile("|".join(rules["wordings"]), re.I)
    to.out.mkdir(parents=True, exist_ok=True)
    gate, broken = asyncio.Semaphore(to.jobs), []                # one gate for all sets: a set that ends early leaves its places to the others

    async def one(case: dict, games: list[str]) -> list[dict]:
        async with gate:
            return await play(case, to.model, games, to)

    async def measure(file: Path) -> None:
        cases = load(file)
        games = sorted({g for c in cases for g in [c["game"], *c.get("installed", [])] if g})
        rows = [row for played in await asyncio.gather(*(one(case, games) for case in cases)) for row in played]
        head = {"model": to.model, "set": file.name, "sha256": hashlib.sha256(file.read_bytes()).hexdigest()[:16], "harness": str(HARNESS), "at": time.strftime("%Y-%m-%d %H:%M"),
                "settings": small.settings(to.model), "jobs": to.jobs, "ask": to.ask, "twist": to.twist, "speaker": to.speaker, "adapter": to.adapter}
        with suppress(OSError):
            head["harness_commit"] = (HARNESS / "COMMIT").read_text().strip()
        (to.out / f"{to.model.rpartition('/')[2].replace(':', '-')}{'+speaker' * bool(to.speaker)}{'+adapter' * to.adapter}-{'+'.join([to.ask, *to.twist])}-{file.stem}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in [head, *rows]) + "\n", encoding="utf-8")
        report(f"{to.model} {'+'.join([to.ask, *to.twist])} {file.stem}", rows, reserved)
        if errors := [r["error"] for r in rows if r["error"]]:
            broken.append(f"NOT VALID: {len(errors)} of {len(rows)} turns ended with an error, first: {errors[0]}")

    await asyncio.gather(*map(measure, to.sets))
    if broken:
        sys.exit("\n".join(broken))


if __name__ == "__main__":
    asyncio.run(main())
