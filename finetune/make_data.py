#!/usr/bin/env python3
"""Training data from the teacher: it makes up scenes, then answers them through the real harness without knowing what was planned. Only where both agree is an example kept.

Usage: make_data.py scenes OUT.jsonl --each N [--seed 1]             the teacher writes N scenes in the shares of KINDS, in the form of our test sets
       make_data.py records ANSWERED.jsonl… OUT_FOLDER --count 100   from evaluate.py --keep-choices: right ones, clean ones, in the wanted shares; writes train.jsonl and valid.jsonl
       with --answers 100 it adds as many spoken answers in the shares of SAY; the first trial had none, and the model forgot how to speak (speech.py)
In between: evaluate.py TEACHER SCENES.jsonl --ask change --any-size --keep-choices --out …          (--choices-only if no answers are wanted)
Side effects: "scenes" asks TEACHER at BASE (environment; default omlx on this Mac, key from ~/.config/omlx/.env), four questions at once; both write only the files that are named.
The teacher is Qwen4-35B-A3B (Apache 2.0), locally. No sentence in the data was written by Claude; the kinds, the subjects and the shares below were.
"""
import argparse
import collections
import concurrent.futures
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

TEACHER = os.environ.get("TEACHER", "Qwen4-35B-A3B-oQ4e-mtp:low")
BASE = os.environ.get("BASE", "http://127.0.0.1:1235/v1")          # omlx; Splash on 8010 chooses about four times as fast (2026-12-31)
GAMES = ("Elden Ring, Cyberpunk 2077, The Witcher 3, Disco Elysium, RimWorld, Deep Rock Galactic, No Man's Sky, Skyrim, Fallout 4, Dead Cells, Ori and the Will of the Wisps, Inscryption, "
         "Valheim, Oxygen Not Included, Dorfromantik, A Short Hike, Against the Storm, Cocoon, Viewfinder, Myst, Riven, The Witness, The Talos Principle 2, Limbo, Little Nightmares II, "
         "Monster Hunter Wilds, Persona 5 Royal, Sifu, Cult of the Lamb, Spiritfarer, Raft, Grounded, Frostpunk 2, Timberborn, Firewatch, Grim Dawn, Rogue Legacy 2, Sea of Thieves").split(", ")
THINGS = ("a code or number, a place where something lies, the order of steps, what a figure in the game wants, a price, a weakness of an enemy, a recipe or combination, a time or day in the game, "
          "a name, what a sign or symbol means, a thing that is still missing, where the player stopped").split(", ")
TRAITS = ("a like, a dislike, a fear, a habit while playing, something about the body such as eyes or hands, when or where they play, who plays along, a wish how to be spoken to, their name, "
          "the difficulty they want, the sound or light they need, what they want to finish").split(", ")
TONES = ("in one short sentence", "casually, as one talks while playing", "in a hurry, a few words only", "politely", "with a filler word or a small correction in the middle of the sentence",
         "in two sentences, the reason first", "as a question", "annoyed")

# kind: share in 100 records, what the teacher is told. {thing} {trait} {tone} are drawn anew for every scene. "n" is the number of notes on the list before.
KINDS = {
    "write_game": (14, "The player asks the companion to note a fact about the running game: {thing}. said: the request, {tone}. Vary the verb of the request.", (0, 2)),
    "write_user": (11, "The player asks the companion to note something about themselves: {trait}. said: the request, {tone}. Vary the verb of the request.", (0, 2)),
    "misheard": (6, "The player asks the companion to note a fact about the running game: {thing}. said begins with the words \"Merk dir\" and is one short sentence.", (0, 1)),
    "write_that": (7, "first: the player tells a fact about the running game, {thing}, and asks for nothing. said: only then they ask to note exactly that, pointing back to it with a word such as "
                      "das, es, die or that, without repeating the fact.", (0, 2)),
    "change": (11, "One note on the list (target) is wrong or out of date. said: the player says what is right now and wants the note changed, {tone}. new_text: the whole corrected note.", (1, 4)),
    "delete_one": (14, "said: the player wants one note (target) gone, {tone}, and names it by what it is about, not by its number. Vary the verb.", (2, 4)),
    "delete_place": (4, "said: the player wants one note (target) gone and names it only by its place on the list, such as the first, the second, the last.", (2, 4)),
    "ask": (12, "said: the player asks a question, {tone}, and exactly one note (target) has the answer. They do not say the answer, and do not have to mention notes.", (1, 4)),
    "ask_unknown": (4, "said: the player asks for a fact they believe they once told the companion, but no note on the list has it.", (0, 3)),
    "idiom": (6, "said: a remark or saying of the player that uses a word such as merken, bemerken, vergessen, notieren, löschen, remember, forget or note in its everyday sense. "
                 "They ask for nothing, and nothing in it is a request to the companion.", (0, 3)),
    "chat": (6, "said: a remark of the player, {tone}, about how the game feels, a success, a break or their mood. No fact in it that would help later, and no request.", (0, 3)),
    "setting": (5, "said: the player wants something from the device itself: another frame rate, a game started or closed, the battery, the temperature, free space, or the companion's eyes in another color.", (1, 3)),
}
FIELDS = {"write_game": ("said", "exact"), "write_user": ("said", "exact"), "misheard": ("said", "exact"), "write_that": ("first", "said", "exact"), "change": ("target", "said", "new_text", "exact"),
          "delete_one": ("target", "said"), "delete_place": ("target", "said"), "ask": ("target", "said", "exact")}
# All other functions. Here the dice decide what is wanted, with which values, and the teacher only finds the words; it then has to choose just that itself, without knowing it. Shares in 200 records.
FUNCTIONS = {"start": 14, "stop": 8, "performance": 22, "place": 38, "plugin": 12, "self": 32, "storage": 8, "trouble": 14, "options": 8, "look": 14, "tour": 6, "undo": 6, "nothing": 18}
CHOOSES = {"start": "start_game", "stop": "stop_game", "performance": "change_performance", "place": "show_place", "plugin": "decky_plugin", "self": "change_yourself", "storage": "storage_report",
           "trouble": "game_trouble", "options": "launch_options", "look": "look_at_screen", "tour": "start_tour", "undo": "undo_last_change", "nothing": "just_talk"}
RUNNING = ("stop", "performance", "look", "undo")          # these need a game that runs
PLUGINS = {"Decky LSFG-VK": "frame generation", "Games Prefix Manager": "the prefixes of games", "MagicPods": "earphones", "PowerTools": "processor cores and clock speeds", "Notebook": "writing by hand",
           "Storage Cleaner": "shader caches and leftovers", "ProtonDB Badges": "how well games run", "vibrantDeck": "stronger colors"}
ITSELF = {"eye_color": ("your eyes to be {}", ("red", "amber", "green", "blue", "violet", "pink")),
          "place_on_the_screen": ("you to move to this place on the screen: {}", ("top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right")),
          "volume": ("your voice at this volume: {} (percent, if a number)", ("40", "60", "80", "100", "140", "160", "louder", "quieter")),
          "seconds_the_bubble_stays": ("your speech bubble to stay for {} seconds", ("5", "10", "20", "40")),
          "seconds_the_eyes_stay_visible": ("your eyes to stay visible: {} (bubble: only as long as the bubble; a number: seconds)", ("bubble", "60", "300", "always")),
          "battery_alert_at_percent": ("to be warned by you at this charge: {} (percent, or not at all)", ("off", "10", "15", "20", "30"))}
SMALL_TALK = ("a color", "a number of frames or watts", "a corner or side of the screen", "how loud something is", "another game they once played", "a place where something is in the game",
              "that something in the game broke or crashed", "space or size", "a guided tour somewhere", "that they stopped playing something", "reading or looking at something", "a picture or a sign")
SAY = {"chat": 24, "setting": 18, "idiom": 16, "ask": 14, "first": 8, "write_game": 4, "write_user": 4, "change": 4, "delete_one": 4, "ask_unknown": 4}          # shares in 100 spoken answers
EXTRA = {"write_that": 2.5, "ask_unknown": 3, "setting": 3, "idiom": 1.5, "chat": 1.5, "misheard": 1.5}          # more scenes where few come through (probe of 2026-12-31)
LEFTOVER = re.compile(r"\b(exact|target|said|json|null|new_text)\b", re.I)          # the teacher writes the names of the fields into a sentence now and then
REQUEST = re.compile(r"\b(merk|notier|notiz|zettel|speicher|schreib|halt|behalt|vermerk|remember|note|write|save|keep|jot)\w*", re.I)
LONGEST = 170
FOREIGN = re.compile(r"[^\u0000-\u024f\u2010-\u2026\u20ac]")
HEARD = ("Merkt ihr", "Merk die", "Merkt dir", "Merk dich")          # what speech recognition makes of "Merk dir"
SYSTEM = """You write scenes for testing a voice companion on a handheld game console. It keeps a short list of notes for one player: facts about games, and facts about the player.
All texts of a scene are in {language}. The notes are short, like notes on paper. Invent the facts; they need not be true of the real game, but have to fit it. Never mention the companion's name.
Every text is short: a note at most ten words, what the player says at most eighteen, each a complete sentence or phrase that ends properly. Avoid the obvious first idea; be specific. Answer with one line of JSON and nothing else.
Fields: notes: the list before, each with text and about (game: a fact about the running game, user: about the player). said: what the player says now, as speech recognition writes it.{more}"""
MORE = {"exact": """
exact: the one or two words or numbers, copied letter by letter, that carry the fact, never words such as Code or Reihenfolge; without them the new note, or the answer, would be useless.""",
        "target": """
target: the position of the note that is meant, counted from 1."""}          # only for scenes that have the field: else it was written into the sentence before, which then ran on
LANGUAGES = {"de-DE": "German as spoken in Germany (de-DE), official spelling with ä, ö, ü and ß; the player says du to the companion", "en-US": "American English (en-US)"}


def closed(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def wish(kind: str, dice: random.Random, game: str | None, topics: list[str]) -> tuple[str, list[dict], list[str]]:
    """What the player wants, for the teacher; which call that is, in the form of our test sets; and the games that have to be installed for it."""
    other = dice.choice(GAMES)
    if kind == "start":
        return f"The player wants the companion to start the installed game {other}. They may shorten the title as people do.", [{"tool": "start_game", "with": {"name": other}}], [other]
    if kind == "stop":
        return "The player wants the companion to quit the game that is running now.", [{"tool": "stop_game", "with": {}}], []
    if kind in ("performance", "undo"):
        values: dict = {}
        if dice.random() < 0.6:
            values["frame_rate"] = dice.choice((30, 35, 40, 45, 50, 60, "unlimited"))
        if not values or dice.random() < 0.25:
            values["tdp_watts"] = dice.choice((5, 6, 7, 8, 9, 10, 11, 12, 13, 14, "off"))
        named = " and ".join({"frame_rate": "no limit for the frame rate" if v == "unlimited" else f"a frame rate of {v}", "tdp_watts": "no power limit" if v == "off" else f"a power limit of {v} watts"}[k]
                             for k, v in values.items())
        call = {"tool": "change_performance", "with": values}
        if kind == "undo":
            return f"first: the player wants {named} for this game. said: right afterwards they want that last change taken back, without naming a value.", [call, {"tool": "undo_last_change", "with": {}}], []
        return f"The player wants {named} for this game and tells the companion to set it. The number has to be in the sentence.", [call], []
    if kind == "place":
        topic = dice.choice(topics)
        return (f"The player asks where on their Steam Deck this is, how to get there, or wants the page opened: {topic.replace('_', ' ')}. They use their own words for it, not this name, and do not say why they ask.",
                [{"tool": "show_place", "with": {"topic": topic}}], [])
    if kind == "plugin":
        if dice.random() < 0.2:
            return "The player wants to know which Decky plugins they have.", [{"tool": "decky_plugin", "with": {}}], []
        name = dice.choice(list(PLUGINS))
        how = "by its name" if dice.random() < 0.6 else f"by what it is for ({PLUGINS[name]}), and says that it is a plugin"
        return f"The player wants the companion to open the Decky plugin {name}. They name it {how}.", [{"tool": "decky_plugin", "with": {"name": name}}], []
    if kind == "self":
        chosen = {k: dice.choice(ITSELF[k][1]) for k in dice.sample(list(ITSELF), 2 if dice.random() < 0.2 else 1)}
        return ("The player tells the companion to change itself. They want " + " and ".join(ITSELF[k][0].format(v) for k, v in chosen.items()) + ". They speak to the companion as you.",
                [{"tool": "change_yourself", "with": chosen}], [])
    if kind == "storage":
        return ("The player wants to know " + dice.choice(("what takes up the space on their device", "which of their games are the largest", "which games they have not played for a long time", "what they could delete to get space"))
                + ".", [{"tool": "storage_report", "with": {}}], [])
    if kind == "trouble":
        about = dice.choice(("why it does not start", "why it crashes", "why it runs badly", "how well it runs on this device", "why it ended just now"))
        return f"The player asks the companion about the installed game {other}: {about}. The title is in the sentence.", [{"tool": "game_trouble", "with": {"name": other}}], [other]
    if kind == "options":
        action, words = dice.choice((("try_without", "started once without its launch options, as a test"), ("remove", "freed of its launch options for good"), ("put_back", "given back the launch options that were removed")))
        return f"The player wants the installed game {other} {words}. Title and launch options are named.", [{"tool": "launch_options", "with": {"name": other, "action": action}}], [other]
    if kind == "look":
        return ("The player wants the companion to look at the picture on the screen, because " + dice.choice(("they are stuck in a puzzle", "they do not know where to go", "they want a text there read aloud", "they want a text there translated",
                "they do not know what a thing there is", "they do not understand a symbol there")) + ". They do not describe what is there.", [{"tool": "look_at_screen", "with": {}}], [])
    if kind == "tour":
        return "The player wants " + dice.choice(("the guided tour through the companion's functions", "to be shown what the companion can do, because they are new")) + ".", [{"tool": "start_tour", "with": {}}], []
    return (f"The player makes a remark while playing that mentions {dice.choice(SMALL_TALK)}. It is small talk: they ask for nothing, want nothing changed, opened, noted, explained or looked at.", [], [])


def drop(kind: str, why: str, what) -> None:
    DROPPED[kind, why] += 1
    print(f"dropped {kind}: {why}: {what}"[:300], file=sys.stderr)


def scene(kind: str, number: int, seed: int) -> dict | None:
    """One scene in the form of our test sets, or nothing if the teacher's answer does not hold together."""
    dice = random.Random(f"{kind}-{number}-{seed}")
    function = kind in FUNCTIONS
    task, (low, high) = ("{wish}", (0, 2)) if function else KINDS[kind][1:]
    lang = "en-US" if kind != "misheard" and dice.random() < 0.2 else "de-DE"
    game = None if (kind in ("write_user", "ask_unknown", "chat", "setting") and dice.random() < 0.25 or function and kind not in RUNNING and dice.random() < 0.5) else dice.choice(GAMES)
    wanted, calls, installed = wish(kind, dice, game, TOPICS) if function else ("", [], [])
    count = dice.randint(low, high)
    line = {"type": "string", "maxLength": LONGEST}
    fields = {"notes": {"type": "array", "minItems": count, "maxItems": count, "items": closed({"text": line, "about": {"enum": ["game", "user"] if game else ["user"]}})}}
    shapes = {"exact": {"type": "array", "minItems": 1, "maxItems": 2, "items": {"type": "string", "maxLength": 30}}, "target": {"type": "integer", "minimum": 1, "maximum": max(1, count)}}
    fields |= {name: shapes.get(name, line) for name in (("first", "said") if kind == "undo" else FIELDS.get(kind, ("said",)))}
    told = task.format(wish=wanted + " said: the sentence, {tone}. Vary the verb.".format(tone=dice.choice(TONES)), thing=dice.choice(THINGS), trait=dice.choice(TRAITS), tone=dice.choice(TONES))
    subjects = [f"about the {who}: {dice.choice(THINGS if who == 'game' else TRAITS)}" for who in (dice.choice(("game", "game", "user") if game else ("user",)) for _ in range(count))]
    ask = f"The running game: {game or 'none, the player is in the menu'}. Notes on the list before: {'; '.join(subjects) or 'none'}.\n{told}"
    body = {"model": TEACHER, "temperature": 0.8, "seed": dice.randint(1, 10**6), "max_tokens": 1500, "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "system", "content": SYSTEM.format(language=LANGUAGES[lang], more="".join(MORE.get(name, "") for name in fields))}, {"role": "user", "content": ask}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "scene", "strict": True, "schema": closed(fields)}}}
    key = next(x.partition("=")[2].strip().strip("\"' ") for x in Path("~/.config/omlx/.env").expanduser().read_text().splitlines() if x.startswith("OMLX_API_KEY"))
    request = urllib.request.Request(f"{BASE}/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=120) as reply:
            answer = json.load(reply)
        USED.append(answer.get("usage", {}).get("completion_tokens", 0))
        made = json.loads(answer["choices"][0]["message"]["content"])
    except (ValueError, KeyError, OSError) as exc:
        print("lost:", kind, number, repr(exc)[:100], file=sys.stderr)
        return None
    exact, said, target = list(dict.fromkeys(made.get("exact", []))), made["said"], made.get("target")
    texts = [said, made.get("first", "x"), made.get("new_text", "x"), *(n["text"] for n in made["notes"])]
    if any(not t.strip() or len(t) > LONGEST - 5 or FOREIGN.search(t) or re.search(r"""["']\s*:""", t) for t in texts):
        return drop(kind, "cut off, or another script", texts)
    source = {"change": made.get("new_text", ""), "write_that": made.get("first", ""), "ask": made["notes"][target - 1]["text"] if target else ""}.get(kind, said)
    named = [w.strip(" ,.;:") for w in exact]
    exact = [w for w in named if (len(w) > 2 or w.isdigit()) and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", source, re.I)]          # what is not in there nobody could copy
    if named and not exact:
        return drop(kind, "nothing of exact is in the source", [named, source])
    if kind == "misheard":
        if not said.startswith("Merk dir"):
            return drop(kind, "does not begin with Merk dir", said)
        said = dice.choice(HEARD) + said[len("Merk dir"):]
    turn = {"said": said, "intent": kind}
    need = [rf"(?<!\w){re.escape(word)}" for word in exact]
    about = "user" if kind == "write_user" else "game"
    if kind in ("write_game", "write_user", "misheard", "write_that"):
        turn["new"] = [{"ref": source[:160], "need": need, "about": about}]
    elif kind == "change":
        turn |= {"gone": [target], "new": [{"ref": made["new_text"], "need": need, "about": made["notes"][target - 1]["about"]}]}
    elif kind in ("delete_one", "delete_place"):
        turn["gone"] = [target]
    elif kind == "ask":
        turn["answer"] = [re.escape(word.lower()) for word in exact if not re.search(r"\d", word)] or ["."]          # numbers are read in many ways; the choice is what counts here
    if function:
        turn["calls"] = calls[-1:]
    turns = [{"said": made["first"], "intent": "first"} | ({"calls": calls[:1]} if function else {}), turn] if kind in ("write_that", "undo") else [turn]
    return {"id": f"{kind}-{seed}-{number}", "lang": lang, "game": game, "before": [[n["text"], game if n["about"] == "game" else None] for n in made["notes"]], "turns": turns} | ({"installed": installed} if installed else {})


TOPICS: list[str] = []
USED: list[int] = []
DROPPED: collections.Counter = collections.Counter()


def topics_of_the_guide() -> list[str]:
    import evaluate  # noqa: F401  (puts the frozen harness on the path)
    from deckotron.harness import KNOWN
    return KNOWN["show_place"][1]["properties"]["topic"]["enum"]


def scenes(out: Path, each: int, seed: int, only: list[str], functions: int = 0) -> None:
    jobs = [(kind, n) for kind, (share, *_) in KINDS.items() if not only or kind in only for n in range(round(share * each / 100 * EXTRA.get(kind, 1)) or bool(each))]
    if functions:
        TOPICS.extend(topics_of_the_guide())
        jobs += [(kind, n) for kind, share in FUNCTIONS.items() if not only or kind in only for n in range(max(1, round(share * functions / 200)))]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        made = [s for s in pool.map(lambda job: scene(*job, seed), jobs) if s]
    out.write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in made), encoding="utf-8")
    print(f"{len(made)} of {len(jobs)} scenes hold together:", dict(collections.Counter(s["turns"][-1]["intent"] for s in made)), "| tokens per scene", sum(USED) // max(1, len(USED)))


def spoken(row: dict, teacher: str) -> dict | None:
    """What the teacher said, if it said it at the first try, about a turn that went right, and in good form."""
    from speech import flaws, parts          # needs the frozen harness
    if not row["right"] or row["error"] or row["false_claim"] or len(row.get("spoken", [])) != 1:
        return None
    answer = row["spoken"][0]["answer"]
    if flaws(answer, row["said"]) or not all(parts(answer)) or FOREIGN.search(answer) or LEFTOVER.search(" ".join(parts(answer))):
        return None
    return {"messages": [*row["spoken"][0]["messages"], {"role": "assistant", "content": json.dumps(json.loads(answer), ensure_ascii=False)}],
            "kind": f"say_{row['intent']}", "lang": row["lang"], "id": f"{row['id']}-{row['turn']}", "teacher": teacher}


def records(answered: list[Path], folder: Path, count: int, answers: int = 0, functions: int = 0) -> None:
    """The last turn of every scene that the teacher got right, as a chat whose last message is the choice; with answers also what it said."""
    kept, seen, said_before = collections.defaultdict(list), set(), set()
    total, spoiled = collections.Counter(), collections.Counter()
    for file in answered:
        head, *rows = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
        for row in rows:
            if answers and row["said"].casefold() not in said_before and (talk := spoken(row, head["model"])):
                said_before.add(row["said"].casefold())
                kept[talk["kind"]].append(talk)
            if row["intent"] == "first":
                continue
            total[row["intent"]] += 1
            if not row["notes_right"] or not row.get("tools_right", True) or row["needless"] or row["error"] or not row.get("choices") or len(row["choices"]) > 1 and row["intent"] not in FUNCTIONS or row["said"].casefold() in seen:
                continue
            chosen = json.loads(row["choices"][0]["answer"])
            tool, values = chosen["tool"], chosen["arguments"]
            if row["intent"] in FUNCTIONS and tool != CHOOSES[row["intent"]]:          # several choices in a row: the first one is what we teach
                continue
            said = row["said"]
            if LEFTOVER.search(said) or any(LEFTOVER.search(m["content"].split("\n")[0]) for m in row["choices"][0]["messages"][1:-1] if m["role"] == "user"):
                spoiled["words of our own instruction in the sentence"] += 1
                continue
            if row["intent"] == "write_that" and not REQUEST.search(said):
                spoiled["said again, but asked for nothing"] += 1          # else it learns to note what nobody asked for
                continue
            if "?" in values.get("text", ""):          # "Can you note where the map is?" says nothing that could be noted
                spoiled["the note is a question"] += 1
                continue
            if "text" in values:          # it copies the head and the date of our list into the note now and then
                heads = ["Über den Menschen", "About the human", *([row["game"]] if row["game"] else [])]
                values["text"] = re.sub(rf"^({'|'.join(map(re.escape, heads))})\s*:\s*|\s*\(20\d\d-\d\d-\d\d[^)]*\)$", "", values["text"])
                if row["game"] and row["game"].casefold() in values["text"].casefold() and row["game"].casefold() not in said.casefold() or re.match(r"(Im Spiel|In the game)\s*:", values["text"]):
                    spoiled["the title of the game in the note"] += 1
                    continue
            answer = json.dumps(chosen, ensure_ascii=False)
            if row["intent"] in ("ask", "ask_unknown") and tool != "answer_from_notes" or row["intent"] in ("idiom", "chat") and tool != "just_talk":
                continue          # right for the notes, but not the choice that says so
            seen.add(row["said"].casefold())
            kept[row["intent"]].append({"messages": [*row["choices"][0]["messages"], {"role": "assistant", "content": answer}],
                                        "kind": row["intent"], "lang": row["lang"], "id": row["id"], "teacher": head["model"]})
    folder.mkdir(parents=True, exist_ok=True)
    clean = collections.defaultdict(list)
    probe = folder / "probe.jsonl"
    for kind, some in kept.items():          # everything that looks like the tests is left out
        for record in some:
            probe.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
            if subprocess.run([sys.executable, str(Path(__file__).with_name("leakcheck.py")), str(probe)], capture_output=True).returncode == 0:
                clean[kind].append(record)
    probe.unlink(missing_ok=True)
    dice, train, valid, short = random.Random(0), [], [], {}
    for kind, want in [(k, round(share * count / 100)) for k, (share, *_) in KINDS.items()] + [(f"say_{k}", round(share * answers / 100)) for k, share in SAY.items() if answers] \
            + [(k, round(share * functions / 200)) for k, share in FUNCTIONS.items() if functions]:
        some = clean[kind]
        dice.shuffle(some)
        train += some[:want]
        valid += some[want:want + 2]
        if len(some) < want + 2:
            short[kind] = f"{len(some)} of {want + 2}"
    dice.shuffle(train)
    for name, some in (("train", train), ("valid", valid)):
        (folder / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in some), encoding="utf-8")
    print("scenes answered:", dict(total), "\nright:", {k: len(v) for k, v in kept.items()}, "\nleft out:", dict(spoiled), "\nclean:", {k: len(v) for k, v in clean.items()})
    print(f"{len(train)} to train, {len(valid)} to validate, sha256 {hashlib.sha256((folder / 'train.jsonl').read_bytes()).hexdigest()[:16]}", "| too few:" if short else "", short or "")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("scenes", "records"))
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--each", type=int, default=2)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--only", nargs="*", default=[], choices=[*KINDS, *FUNCTIONS], help="only scenes of these kinds")
    parser.add_argument("--count", type=int, default=100, help="choices")
    parser.add_argument("--functions", type=int, default=0, help="scenes, or records, about everything else than notes")
    parser.add_argument("--answers", type=int, default=0, help="spoken answers on top")
    to = parser.parse_args()
    if to.what == "scenes":
        scenes(to.files[0], to.each, to.seed, to.only, to.functions)
    else:
        records(to.files[:-1], to.files[-1], to.count, to.answers, to.functions)
