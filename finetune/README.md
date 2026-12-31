# Fine-tuning very small models: tools, test sets, results

The plan with its questions, rules and gates: `../plans/finetune-small-models.md`. State 2026-12-31: step 1, test sets and baseline done, nothing trained yet.

## Files

| what | for |
|---|---|
| `testsets/dev_*.jsonl` (50 requests, 6 talks with 30 turns) | choosing data and settings, as often as needed |
| `testsets/final_*.jsonl` (100 requests, 12 talks with 60 turns) | **once per finished candidate.** Look at the totals, do not read the failures while anything is still being tuned |
| `testsets/reserved.json` | games, wordings and intents that training data must not contain |
| `evaluate.py` | runs a set through the real harness of Deck-o-Tron and judges the notes afterwards |
| `leakcheck.py` | training data against the tests; run it before every training |
| `test_tools.py` | what the sets and tools promise, without a model, 2 s |
| `tools/baseline.zsh`, `tools/unload.py`, `tools/om.py` | all sets for some models in omlx, unloaded afterwards |
| `tools/base.zsh` | how the **old** checks were run on 2026-12-31; kept as a record, its folder in `/tmp` is gone sooner or later |
| `to_litertlm.py` | the way to the device |

The questions were written by Claude (Opus 5.6) on 2026-12-31, before any training data. They are tests only and never go into training.

## Setting up

    F=~/omlx-test-models/ft/deck-o-tron-frozen; mkdir -p $F
    git -C <deck-o-tron> archive e58550c src bench spikes | tar -x -C $F; echo e58550c8f97320e00a71ed45f7c62589f3ced194 > $F/COMMIT      # version 0.9.0
    <deck-o-tron>/.venv/bin/python -m pytest test_tools.py
    tools/baseline.zsh OUT_FOLDER gemma-4-e2b-plain                      # SETS="dev_notes dev_talks" for the development sets

About 1.5 minutes for a 2B model and 6 for an E4B on an M4 Pro. A model's name has to show its size ("2b"), or the harness treats it as a large one.

## How it counts

A turn is right if the notes are as they should be afterwards, a question was answered from them, **and the model did not reach for the notes unasked**. The old checks let the last one
pass: the harness asks "Shall I remember this?", the pretended user says No, nothing is changed. Counted like that, a program that notes everything gets 51 of 100. Now it gets 31, and
one that never does anything 28. The old way of counting is reported beside it.

After a wrong turn the notes are put right, so one mistake does not count for the rest of a talk. Every question is asked once; many different questions say more than the same ones twice.

## Baseline, untrained, 2026-12-31

omlx, 4 bit, harness 0.9.0, one run. In brackets: as the old checks count.

| | final: requests (100) | final: talks (60 turns) | asked to change something (97) | left the notes alone (63) |
|---|---|---|---|---|
| Gemma 4 E2B | 44 (68) | 11 (31) | 43 | 12 |
| Qwen3.5 2B | 46 (54) | 24 (28) | 33 | 37 |
| Gemma 4 E4B | 62 (86) | 30 (45) | 77 | 15 |
| Nemotron Bolt E4B (the bar) | 63 (88) | 32 (47) | 79 | 16 |

What it shows:

- **The sets separate the models.** E2B against Bolt: 3 requests only E2B got right, 22 only Bolt; in talks 0 and 21 (sign test, p < 0.001 for both).
- **All but Qwen reach for the notes nearly always**, E4B in 47 of 63 turns that did not ask for it. That is not one fault but several, see below.
- E2B corrects a note in 0 of 16 turns and deletes one in 2 of 21, E4B in 14 and 11 (final sets). Whether that is the model or the way it is asked is **open**.
- Same model, one or four questions at a time: 1 of 50 verdicts differed.

## Read again, 2026-12-31: much of it may be the way we ask

Development sets read one by one, final sets only counted.

| in both sets together | E2B | Qwen 2B | E4B | Bolt |
|---|---|---|---|---|
| nothing to do (82 turns): chose `just_talk` | 0 | 5 | 10 | 11 |
| asked for something that stands in the notes (31 turns): tried to **write** a note | 29 | 6 | 29 | 28 |
| of these, the text was a note that is there already | 22 | 5 | 22 | 23 |

- **There is a tool to write notes and none to read them**, and it is called `remember`, which in English also means to recall. "How deep was the wreck?" → `remember("wreck at 430 m")`: the model has found
  the right note and has no other place to put it. That the name does it is a guess, not measured. E4B does it as often as E2B, so it is not simply a question of size.
- **Saying "nothing to do" hardly happens.** The model has to choose one of 16 entries, and that one stands last.
- **Our count is too simple.** "The crate says 5823" → "Shall I remember this? 5823" can be just what one wants from a companion (rwu). It counted as a mistake, like noting "Cuphead is running".
  Before the next run the sets need four answers instead of two: note it, offer to note it, answer from the notes, leave it.
- **`--gate` was the wrong idea** (a list of words decides whether the tools for notes exist at all; E2B 23 → 32 of 50, 12 → 16 of 30). It would forbid every offer, for instance after a look at a puzzle, and it
  blocks 15 of 144 turns that do ask for a change in other words. Kept in `evaluate.py` only so that the figures can be repeated; not a proposal. The run with Qwen failed (omlx still unloading) and was thrown away.
