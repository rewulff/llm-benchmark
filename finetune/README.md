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
- **All but Qwen reach for the notes nearly always**, the good ones too: E4B in 47 of 63 turns that did not ask for it. "How deep was the wreck?" makes E2B note the note
  that is already there. The old checks could not see it.
- **What E2B really cannot do** is changing what is there: correct a note 0 of 16, delete one 2 of 21, on the final sets. That is the case for training.
- Same model, one or four questions at a time: 1 of 50 verdicts differed.

**The cheap way** (`--gate`: the tools for notes can only be chosen if this sentence or the one before has a word about notes), development sets, one run:

| | requests (50) | talks (30) |
|---|---|---|
| E2B | 23 → 32 | 12 → 16 |

It repairs what is left alone (recall 0/5 → 5/5) and nothing of the changes (16/30 → 16/30, 7/17 → 7/17). Not measured yet for the others: the run with Qwen failed (omlx still unloading, 26 errors) and was thrown away.
