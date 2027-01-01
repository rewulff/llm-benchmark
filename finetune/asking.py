"""Ways to ask a small model what to do with the notes. Every step adds one thing to the one before, so that a gain has one cause.

    today    the harness of Deck-o-Tron 0.9.0 as it is: one choice from 16 entries, remember and forget among them
    names    the same, but the tools are called write_note and delete_notes ("remember" also means to recall)
    read     names, and an entry of its own for a question about the notes; it and just_talk stand first
    change   read, and an entry change_note with the number of the note; which numbers there are is part of the grammar
    steps    two short questions instead of one long: what is wanted, then only the fields that belong to it; no list of 16 for talk about notes

With names, read and change (not today, and not the two questions of steps) something may be twisted on top, to find out why a model answers as it does; what the prompt says stays the same unless said so:

    numbers  where the grammar takes a number or one word ("unlimited"), it also takes the number in quotation marks. The prompt does not change.
    few      only the tools that --shortlist names for this sentence, and ALWAYS; after the first tool has answered, all of them again
    renamed  every tool has a made-up name, everywhere in the prompt: who chooses well now reads the descriptions

Whatever is chosen is turned back into the harness's own tools, so everything after the choice is the same for all ways.
"""
import json
import re

from deckotron.claude_session import BrainError
from deckotron.harness import CHOOSE, KNOWN, RUNS_ON, HarnessSession

WAYS = ("today", "names", "read", "change", "steps")
TWISTS = ("numbers", "few", "renamed")
ALWAYS = ("just_talk", "answer_from_notes", "deck_status")
MADE_UP = ("bavoni", "dilemur", "fosketa", "gurbilo", "hestrap", "jolvine", "kramudo", "lintosa", "mevraki", "nopelli", "ostrude", "pavinko", "quellom", "rastivo", "selbruk", "tormega", "uvestin", "wolpani", "yandoro")
ABOUT = {"type": "string", "enum": ["game", "user"]}
WRITE, DELETE = KNOWN["remember"][0], KNOWN["forget"][0]
WRITE_ONLY = WRITE.replace(" If it corrects a note, give the number of the old one in instead_of.", "")
READ = "The user asks for something that stands in the notes above, or whether it stands there. It is answered from the notes; nothing is written."
TALK = KNOWN["just_talk"][0].replace(" or about the notes that stand above", "")
CHANGE = "Put a note right that is on the list and wrong or out of date, when the user says so: the number of that note, and its whole new text. The bubble shows it, with a button to take it back."
WANTS = {
    "write": "asks you to note or remember something new, for example \"Merk dir, …\", \"Notier …\", \"Remember that …\"",
    "change": "says that something on the list of notes is wrong or has changed, and wants it put right",
    "delete": "wants one or more notes removed or forgotten",
    "ask": "asks for something that stands, or may stand, in the notes, or about the notes themselves",
    "else": "anything else: tells you something without asking you to note it, talks, jokes, asks about the game or the Deck, wants a setting or a game",
}
ASK_WANTS = ("The user talks to Deck-o-Tron, the voice companion on a Steam Deck. It keeps a short list of notes for them. They speak German or English through speech recognition, so words "
             "may be garbled: \"Merkt ihr\" is \"Merk dir\". What does the user want with what they say now?\n" + "\n".join(f"- {k}: {v}" for k, v in WANTS.items())
             + "\nAnswer with one line of JSON: {\"wants\": …}")
FIELDS = {
    "write": "Write the note that the user asks for. text: the fact in the user's language, short, with every digit and name exactly as said, without the request itself. "
             "about: game for something in the game that runs now, user for what they like, need or how they play.\nAnswer with one line of JSON: {\"text\": …, \"about\": …}",
    "change": "The user wants a note put right. number: the note on the list that is meant. text: its whole new text, short, in the user's language.\nAnswer with one line of JSON: {\"number\": …, \"text\": …}",
    "delete": "The user wants notes removed. numbers: exactly those notes on the list that are meant, all others stay.\nAnswer with one line of JSON: {\"numbers\": […]}",
}


def closed(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def quoted_too(schema: dict) -> dict:
    """The same arguments, but a number that stands beside a word may come in quotation marks as well."""
    def wider(field: dict) -> dict:
        numbers = [f for f in field.get("anyOf", []) if f.get("type") == "integer"]
        return {**field, "anyOf": [*field["anyOf"], {"enum": [str(n) for f in numbers for n in range(f["minimum"], f["maximum"] + 1)]}]} if numbers else field
    return {**schema, "properties": {k: wider(v) for k, v in schema.get("properties", {}).items()}}


class Asking(HarnessSession):
    way = "today"
    twist: tuple = ()
    shortlist: list | None = None          # the tools for the sentence that was said now, the best first
    few = 5
    choices: list = []          # what was asked and answered, word for word: this is what training data is made of

    def _listed(self) -> dict[int, str]:
        """The numbers on the list of notes, and whether each is about the game or the user."""
        text = self._notes() if self._notes else ""
        return {int(number): "user" if re.match(r"(Über den Menschen|About the human):", rest) else "game" for number, rest in re.findall(r"^#(\d+) (.*)$", text, re.M)}

    async def _json(self, system: str, talk: list[dict], schema: dict) -> dict:
        text = ""
        async for delta in self._stream([{"role": "system", "content": system}, *talk], last=True, schema=schema):
            text += delta.get("content") or ""
            if len(text) > RUNS_ON:
                break
        try:
            chosen = json.loads(text)
            self.choices.append({"messages": [{"role": "system", "content": system}, *talk], "answer": text.strip()})
            return chosen
        except ValueError:
            raise BrainError(f"no JSON in the choice: {text[:80]!r}") from None

    async def _choose(self, talk: list[dict]) -> tuple[str, str]:
        if self.way == "today":
            return await super()._choose(talk)
        listed = self._listed()
        plain = [{"role": "user", "content": f"(The tool says: {m['content']})"} if m["role"] == "tool" else
                 {"role": "assistant", "content": json.dumps({"tool": (f := m["tool_calls"][0]["function"])["name"], "arguments": json.loads(f["arguments"] or "{}")}, ensure_ascii=False)}
                 if "tool_calls" in m else m for m in talk]
        done = any("tool_calls" in m for m in talk)          # a second step after a tool: the list, not the question what is wanted
        if self.way == "steps" and not done:
            wants = (await self._json(ASK_WANTS, plain, closed({"wants": {"enum": [w for w in WANTS if listed or w not in ("change", "delete")]}})))["wants"]
            if wants == "ask":
                return "just_talk", "{}"
            if wants != "else":
                number = {"type": "integer", "enum": list(listed)}
                fields = {"write": {"text": {"type": "string", "maxLength": 160}, "about": ABOUT}, "change": {"number": number, "text": {"type": "string", "maxLength": 160}},
                          "delete": {"numbers": {"type": "array", "items": number, "minItems": 1}}}[wants]
                return self._back({"write": "write_note", "change": "change_note", "delete": "delete_notes"}[wants], await self._json(FIELDS[wants], plain, closed(fields)), listed)
        entries = self._entries(listed)
        if "few" in self.twist and not done:
            best = [name for name in self.shortlist if name in entries and name not in ALWAYS][:self.few]
            entries = {name: entry for name, entry in entries.items() if name in best or name in ALWAYS}
        said = dict(zip(entries, MADE_UP, strict=False)) if "renamed" in self.twist else {name: name for name in entries}
        assert len(said) == len(entries)
        grammar = {"anyOf": [{"type": "object", "properties": {"tool": {"const": said[name]}, "arguments": quoted_too(schema) if "numbers" in self.twist else schema},
                              "required": ["tool", "arguments"], "additionalProperties": False}
                             for name, (_, schema) in entries.items()]}
        system = (self._choose_from + "\nAnswer with one line of JSON, {\"tool\": name, \"arguments\": {…}}, with only those arguments that the user asked for. The tools:\n"
                  + "\n".join(f"- {name}: {what} Arguments: {json.dumps(schema.get('properties', {}), ensure_ascii=False)}" for name, (what, schema) in entries.items()))
        if "renamed" in self.twist:          # what was called before stands in the talk under the harness's own names
            known = {**said, **{old: said[new] for old, new in (("remember", "write_note"), ("forget", "delete_notes")) if new in said}}
            swap = lambda text: re.sub(r'(?<="tool": ")(remember|forget)(?=")|\b\w+_\w+\b', lambda m: known.get(m[0], m[0]), text)          # noqa: E731
            grammar, system, plain = json.loads(swap(json.dumps(grammar, ensure_ascii=False))), swap(system), [m | {"content": swap(m["content"])} if isinstance(m["content"], str) else m for m in plain]
        chosen = await self._json(system, plain, grammar)
        values = {k: int(v) if "numbers" in self.twist and k in ("frame_rate", "tdp_watts") and str(v).isdigit() else v for k, v in (chosen.get("arguments") or {}).items()}
        return self._back({v: k for k, v in said.items()}[chosen["tool"]], values, listed)

    def _entries(self, listed: dict[int, str]) -> dict[str, tuple[str, dict]]:
        """The tools to choose from: name, description, arguments."""
        titled = {b["properties"]["tool"]["const"]: b["properties"]["arguments"] for b in self._grammar["anyOf"]}          # with the installed games in it
        entries = {name: (what, titled[name]) for name, (what, _) in KNOWN.items()}
        write, delete, talk = entries.pop("remember")[1], entries.pop("forget")[1], entries.pop("just_talk")[1]
        if self.way == "steps":
            return {"just_talk": (TALK, talk), **entries}
        if self.way == "names":
            return {**entries, "write_note": (WRITE, write), "delete_notes": (DELETE, delete), "just_talk": (KNOWN["just_talk"][0], talk)}
        first = {"just_talk": (TALK, talk), "answer_from_notes": (READ, talk)}
        if self.way == "read":
            return {**first, **entries, "write_note": (WRITE, write), "delete_notes": (DELETE, delete)}
        number = {"type": "integer", "enum": list(listed)}
        write = {**write, "properties": {k: v for k, v in write["properties"].items() if k != "instead_of"}}
        with_list = {"change_note": (CHANGE, closed({"number": number, "text": {"type": "string", "maxLength": 160}})),
                     "delete_notes": (DELETE, closed({"ids": {"type": "array", "items": number, "minItems": 1}}))} if listed else {}
        return {**first, **entries, "write_note": (WRITE_ONLY, write), **with_list}

    @staticmethod
    def _back(name: str, values: dict, listed: dict[int, str]) -> tuple[str, str]:
        """The harness's own tool for it. What a changed note is about stays as it was: our code knows that, the model need not say it."""
        if name == "answer_from_notes":
            name, values = "just_talk", {}
        elif name == "change_note":
            name, values = "remember", {"text": values["text"], "about": listed.get(values["number"], "game"), "instead_of": [values["number"]]}
        elif name == "delete_notes":
            name, values = "forget", {"ids": values.get("ids") or values.get("numbers") or []}
        elif name == "write_note":
            name = "remember"
        return name, json.dumps(values, ensure_ascii=False)


assert CHOOSE and WRITE_ONLY != WRITE and TALK != KNOWN["just_talk"][0]          # the texts of the harness that are changed here still read as they did
