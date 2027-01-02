# Fine-tuning very small models: tools, test sets, results

The plan with its questions, rules and gates: `../plans/finetune-small-models.md`. State 2026-12-31, evening: the first trial is done, the QAT weights are the new base; the newest section is the last one.

## Files

| what | for |
|---|---|
| `testsets/dev_*.jsonl` (50 requests, 6 talks with 30 turns) | choosing data and settings, as often as needed |
| `testsets/final_*.jsonl` (100 requests, 12 talks with 60 turns) | **once per finished candidate.** Look at the totals, do not read the failures while anything is still being tuned |
| `testsets/dev_tools.jsonl` (64 turns), `testsets/final_tools.jsonl` (90 turns) | every other function of Deck-o-Tron: which tool, with which values, and when none at all; the same rules as above |
| `look.py` | a spot check of how much of a game picture a model understands |
| `testsets/reserved.json` | games, wordings and intents that training data must not contain |
| `evaluate.py` | runs a set through the real harness of Deck-o-Tron and judges the notes afterwards |
| `speech.py` | how well formed the spoken answers are; `evaluate.py` does not see that |
| `asking.py` | the ways to ask, and the twists that change one thing about the question |
| `sorter.py` | which tool a sentence means, by a sentence embedding on the CPU; makes the shortlist for `--twist few` |
| `make_data.py`, `train.py`, `make_model.py`, `rounding.py` | data from the teacher, training, a model for omlx, its 4 bits |
| `tools/train_and_measure.zsh` | a training and the measuring of every kept step |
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

## Five ways to ask, untrained, 2026-12-31

Counted by the definition of rwu (see `evaluate.py`), development sets, 88 turns, one run each. Right (serious mistakes / needless questions). The ways: `asking.py`. Raw: `results/2026-12-31-asking/`.

| | E2B | Qwen 2B | E4B | Bolt | Qwen4 35B (teacher) |
|---|---|---|---|---|---|
| today | 45 (27/20) | 51 (31/7) | 61 (11/19) | 59 (11/20) | 82 (5/1) |
| names | 46 (27/20) | 54 (23/13) | 65 (13/14) | 64 (10/16) | |
| read | 55 (25/10) | 59 (25/4) | 76 (7/5) | 75 (10/3) | |
| change | 57 (18/17) | 61 (18/9) | 75 (10/3) | 74 (11/3) | 84 (3/1) |
| steps | 62 (21/8) | 61 (24/5) | 71 (16/1) | 69 (18/1) | |

- That better instructions help and a gap between small and large stays is **not new**: it is the triangle of size, instruction and thinking in rwu's article "Die drei Währungen der KI-Intelligenz" (wulffit.de, 2026-08-04).
- E2B corrected 0 of 8 notes with the tools of today and 8 of 8 once there is an entry for it, untrained. The guess that the name `remember` is to blame was wrong: `names` changes next to nothing for E2B.
- **Open, and the question of this topic:** once the instruction is settled, can training stand in for size, and what does it cost? With `change` for both, E2B has 57 and E4B 75.

## Stack update and speed with our own work, 2026-12-31

omlx 0.8.6rc1 → 0.8.9, Splash 1.8.0 → 1.9.3, llama.cpp 1.0.0 → 1.2.0. The old versions are still in the Homebrew cellar, settings and package lists in `~/omlx-test-models/ft/backup-2026-12-31-stack`.
Checked afterwards: `lib/local-llm/run.sh smoke` passed (all 11), speech works, no setting lost. **All results above were measured with the old omlx** and are measured again before anything is compared with them.

Qwen4-35B-A3B, 4 requests at once, answers in a fixed form, low reasoning (`tools/speed.py`, 12 answers each):

| | omlx 0.8.9, oQ4e-mtp | Splash 1.9.3, UD-Q4_K_M, two runs |
|---|---|---|
| making up scenes (331 tokens in) | 90 tokens/s, 13 answers a minute | 144 and 126 tokens/s, 15 and 11 answers a minute |
| choosing (3,200 tokens in) | 24 tokens/s, 10 answers a minute | 70 and 40 tokens/s, 41 and 37 answers a minute |

Splash writes faster, but this build also thinks longer over the scenes, so that no more of them get done. For choosing it is about four times as fast. omlx switches MTP off for several requests with a fixed
form of answer (its log says so, in 0.8.9 as well). omlx was measured once. As a teacher both are about equal: 81 of 88 through Splash, 84 through omlx (`change`, one run each).

## The trial: 100 records, 2026-12-31

E2B, LoRA on all layers (26 of 4,629 million numbers), rank 16, scale 2, rate 1e-4, 300 steps of one record, 68 minutes on an M4 Pro. One seed, development sets (88 turns), way `change`, omlx 0.8.9. Raw data: `results/2026-12-31-trial-100/`.

| | right | serious | needless |
|---|---|---|---|
| full precision, untrained | 59 | 18 | 11 |
| **full precision, trained** | **71** | 13 | 4 |
| 4 bits, untrained, our own rounding | 49 (48 the second time) | 23 | 21 |
| 4 bits, untrained, the ready-made file | 58 | 18 | 16 |
| 4 bits, trained, after 100 steps | 58 | 16 | 16 |
| **4 bits, trained, after 300 steps** | **67** | 15 | 6 |
| Gemma 4 E4B, 4 bits, untrained | 77 | 8 | 3 |

- **The stop rule (63) is met**, in both forms, and against the untrained model of the same form it is more than chance: 26 won and 8 lost at 4 bits (sign test p = 0.003), 19 and 7 in full precision (p = 0.03).
  Against the ready-made 4-bit file it is 19 and 10 (p = 0.14), so that alone would not prove it.
- **What it learned:** game or user (7 → 12 of 13 in full precision), deleting (6 → 10 of 11), figures of speech (1 → 4 of 6). **What it lost:** notes about the user (6 → 3 of 6), correcting (6 → 5 of 8; at 4 bits 6 → 3).
- **Side effects** at 4 bits, old checks, twice per question: facts 16 → 16 of 16, hangs 4 → 2 of 4, places 13 → 10 of 20, itself 12 → 10 of 26, moods 16 → 15 of 28. Each is small, but four of five went down. Only 5 of 100 records
  were about anything else than notes and talk.
- **Found later the same evening: the trained model speaks far worse.** `speech.py` counts well formed answers (something is said, not the user's own sentence, no five words in a row out of our instruction): full precision
  **74 → 28 of 88**. It recites its instruction (0 → 7), says the user's sentence back (11 → 27), shows an example of the instruction in the bubble (3 → 49). All 100 records were choices, none an answer. The count above cannot see
  that. At 4 bits the untrained model is at 23 already, there our rounding did it.
- **The error on unseen records did not show the best state:** 0.67 after 100 steps and 0.65 after 300, but 58 against 67 right.
- **Rounding to 4 bits is a matter of luck for a model this small.** The same untrained weights get 58 or 49, depending on which version of mlx rounded them, and the closer rounding is the worse one. A second run of
  the same file changes one answer. So a small model is compared with its own untrained form, made the same way, and in full precision as well.
- The update of omlx changed next to nothing: E2B 57 → 58, E4B 75 → 77.

## The QAT weights, and a choice apart from the speaking, 2026-12-31

Google's `gemma-4-E2B-it-qat-q4_0-unquantized`, development sets, way `change`, omlx 0.8.9, **nothing trained in the first block**. Two runs, both given. Raw data: `results/2026-12-31-qat/`. The forms: `rounding.py`.

| | right of 88 | serious, 1st run | well formed | size |
|---|---|---|---|---|
| plain, 4 bits, form google | 55, 54 | 22 | 25, 26 | 3.5 GB |
| QAT, full precision | 64, 67 | 19 | 68, 70 | 10.2 GB |
| QAT, 4 bits, form nvfp4 (everything, as in the trial) | 30, 32 | 56 | 75, 75 | 2.6 GB |
| QAT, 4 bits, form google | 66, 65 | 18 | 63, 63 | 3.5 GB |
| **QAT, 4 bits, form qat (its own grid)** | **67, 67** | 17 | 64, 68 | **2.9 GB** |
| E4B, 4 bits, for comparison, one run | 77 | 8 | 76 | |
| *with the adapter of the trial, trained on the plain weights:* | | | | |
| put into the plain weights, form google | 69, 69 | 14 | 26, 28 | 3.5 GB |
| **the same chooses, QAT (form qat) speaks**, one run | **73** | 10 | **70** | two models |
| switched on over the QAT model, one run | 58 | 14 | 42 | |

- **With the right weights 4 bits cost nothing.** Against the plain weights in the same form QAT wins 14 and loses 3 (p = 0.01). The guess of the trial, that rounding is a matter of luck for E2B, holds for the plain weights only.
- **The form decides.** The QAT weights lie on the grid of Q4_0 already, word tables included; in nvfp4 they fall apart. Our form google gives exactly the numbers of Google's own GGUF (three layers compared), and that one misses the
  grid in 39.5 % of the blocks (error 5.0 against 0.2 %). On the scores that shows as next to nothing, but the exact form is smaller.
- **The adapter only for the choice.** Choosing and speaking are two requests in the harness anyway. Then the training cannot harm the speech. 73 against 67 untrained is 11 won and 5 lost, not yet more than chance (p = 0.21).
- **An adapter belongs to the weights it was trained on.** Over the QAT weights the old one asks needlessly at every question about the notes (0 of 10).

**What the research said (two agents, 2026-12-31; the points below checked at the source or by our own count):** leave the adapter a file of its own; put into weights that lie on their grid most of it is rounded away (own count,
adapter of the trial, ten matrices: 14 % is left with form qat, 46 % with google, 99.8 % in the plain weights; the agent counted 1.6 % on other layers; not measured in scores). Train on the weights that are used: [one author, E2B, 500 tasks](https://dev.to/gde/qlora-on-an-8-gb-gpu-gemma-4-e2b-beats-the-12b-it-learned-from-as-an-adk-agent-ja1): untrained 177, trained on
plain weights 411, on QAT weights 480. If one model has to do both, the model's own good answers protect better than foreign ones ([Llama 3B](https://arxiv.org/abs/2602.20162): following instructions 67.6 → 49.2 with the task alone, 59.3 with foreign
answers, 65.3 with its own), and a small KL term about halves the forgetting ([1.5B and 3B](https://arxiv.org/abs/2512.22337)). Our rank and scale are the usual ones. A separate adapter costs time: 28 to 31 % on a 350M model
([source](https://arxiv.org/abs/2612.41870)), not measured here.
**So the recipe is now:** QAT weights in form qat, adapter trained on that 4-bit model, attention and MLP only, rate with a warm-up and a cosine, every 50 records kept and measured, adapter on for the choice only (`tools/train_and_measure.zsh`).

## Game pictures, a spot check, 2026-12-31

`look.py`: 14 questions that ask to read (numbers, signs, counting) and 14 about the scene, official store pictures of six games, each asked twice, directly without the harness. Raw data: `results/2026-12-31-functions/look/`.

| | reads, of 28 | scene, of 28 |
|---|---|---|
| E2B QAT, full precision, 280 tokens a picture | 7 | 22 |
| **the same, 1,120 tokens** | 12 | **24** |
| E4B QAT, 4 bits, 280 tokens | 13 | 26 |
| Qwen4 | 26 | 28 |

- E2B knows a ship's deck, a fight against a robot, inside from outside. It reads "Horned Whale" as "The Cr", counts a grid wrongly, and guesses now and then instead of saying that it cannot see it.
- Limits: 14 different questions a column; store pictures are clear and may have been in the training data; the 4-bit form of E2B with pictures was not measured.

## All other functions, before any training for them, 2026-12-31

`dev_tools`, 64 turns, way `change`, 4 bits, one run each. Raw data: `results/2026-12-31-functions/tools/`; `right` in these files is from before a correction of the count (a test start without launch options right after
`game_trouble` is what that tool proposes itself), the figures here are counted again from the stored calls.

| | E2B QAT | E4B | Qwen4 |
|---|---|---|---|
| start, stop | 7 of 8 | 8 | 8 |
| **frame rate and watts** | **4 of 9** | 8 | 9 |
| where is what | 8 of 9 | 9 | 9 |
| **Decky plugins** | **1 of 4** | 2 | 4 |
| itself: eyes, voice, place | 9 of 9 | 9 | 9 |
| storage, trouble, launch options | 9 of 9 | 9 | 9 |
| **looks at the screen when asked** | **1 of 4** | 1 | 4 |
| tour, undo | 4 of 4 | 4 | 4 |
| small talk, nothing to do | 6 of 8 | 5 | 5 |
| **all** | **49 of 64** | 55 | 61 |

- E2B takes "unlimited" for nearly every frame rate that is said in words, and does not think of looking at the screen.
- The remarks where nothing is to be done are hard for the teacher too ("Rot steht dir gut" makes its eyes red), so only its right answers may become training data.

## Trained on notes alone it loses the rest, 2026-12-31 and 2027-01-01

The new recipe with the 100 records of the first trial, all about notes and talk; the adapter is on for the choice only. State after the last step (300). `results/2026-12-31-qat/n100-s0`, `n100-s1`, `results/2026-12-31-functions/tools/`.

| | untrained | seed 0 | seed 1 | E4B untrained | Qwen4 |
|---|---|---|---|---|---|
| notes and talk, of 88 | 67 | **81** | **81** | 77 | 84 |
| all other functions, of 64 | 49 | **38** | **28** | 55 | 61 |
| well formed answers, of 88 | 64, 68 | 67 | 70 | 76 | 86 |

- **On what was trained both seeds agree, on what was not they fall apart, each in its own way.** Seed 0 answers with `just_talk` where a tool is wanted (storage 3 → 0 of 3, where is what 8 → 4 of 9), seed 1 writes notes
  ("Setz dich mal nach rechts unten" is noted; itself 9 → 2 of 9). The adapter being off while it speaks does not help here, because these are choices too.
- **The error on unseen records shows none of it** (0.155 and 0.144): they are about notes as well. A model that is trained for one thing has to be measured on all the others.
- So a set of records has to cover everything the adapter is on for. That is the next run.

## Trained on all functions, 2027-01-01

100 records about notes and talk (the same as before) and 200 about all other functions, 2 epochs (600 steps, 142 minutes), else the same recipe, seed 0. The teacher wrote 454 scenes, 363 of them it answered as they were meant when it
saw only the sentence, 200 were taken by fixed shares. All 200 were read before the training; none equals a sentence of the test sets. `results/2027-01-01-all300`.

| | untrained | step 200 | step 400 | **step 600** | notes only, seeds 0 and 1 | E4B untrained | Qwen4 |
|---|---|---|---|---|---|---|---|
| notes and talk, of 88 | 67 | 74 | 72 | **76** | 81, 81 | 77 | 84 |
| all other functions, of 64 | 49 | 56 | 51 | **55** | 38, 28 | 55 | 61 |
| together, of 152 | 116 | 130 | 123 | **131** | 119, 109 | 132 | 145 |
| well formed answers, of 88 | 64, 68 | 70 | 69 | 70 | 67, 70 | 76 | 86 |

- **By the rule that was fixed before, no success: 77 of 88 and 55 of 64 were asked for, it is 76 and 55.** One question short, which is less than the spread between two steps of the same run (72 to 76), but a rule that bends is none.
- Against the untrained model it won 20 questions and lost 5 (p = 0.004). **Nothing is pushed out any more**: no function is worse than before by more than one question. Frames and watts 4 → 7 of 9, deleting a note 5 → 9 of 11, garbled
  requests 2 → 5 of 5.
- It is as good as the untrained E4B, a model of twice the size, and half way to the teacher.
- What is left: it still notes what nobody asked it to note (4), and the names of plugins (1 of 4). The list of plugins does not stand in the prompt, so no training can teach them.

### Twice the records about notes, the same about functions, 2027-01-01

200 records about notes and talk and the same 200 about all other functions, 2 epochs (800 steps, 158 to 208 minutes), else the same recipe, seeds 0, 1 and 2. What would count as a success, and that there is no third try, was written into the plan before.
The data was checked by rules (`leakcheck.py`, no doubles, no note that is a question); of the new scenes only the first 20 were read. `results/2027-01-01-all400`.

| | untrained | seed 0, steps 200, 400, 600 | **seed 0, step 800** | seed 1, steps 200, 400, 600 | **seed 1, step 800** | seed 2, steps 200, 400, 600 | **seed 2, step 800** | 100 + 200 records | E4B untrained | E4B QAT untrained | Qwen4 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| notes and talk, of 88 | 67 | 70, 79, 80 | **80** | 77, 80, 80 | **78** | 65, 79, 79 | **82** | 76 | 77 | 77 | 84 |
| all other functions, of 64 | 49 | 48, 52, 57 | **58** | 51, 55, 57 | **57** | 47, 53, 55 | **56** | 55 | 55 | 55 | 61 |
| together, of 152 | 116 | 118, 131, 137 | **138** | 128, 135, 137 | **135** | 112, 132, 134 | **138** | 131 | 132 | 132 | 145 |
| well formed answers, of 88 | 64, 68 | 69, 71, 68 | 67 | | 69 | | 71 | 70 | 76 | **86** | 86 |

- **A success by the rule that was fixed before** (77 of 88 and 55 of 64), with all three seeds. 123 of the 152 questions are right with every seed, 5 with none.
- Against the untrained model 26, 23 and 29 questions won, 4, 4 and 7 lost (p < 0.001 each). Against the run with 100 + 200 records 9, 9 and 12 won, 2, 5 and 5 lost (p = 0.07, 0.42, 0.14), which is no proof that more records help.
- Sentences that only sound like a request go from 3 to 6 of 6 with every seed, garbled requests from 2 to 5 of 5.
- What is left, 14 questions with seed 0: a correction is written down as a new note instead of changing the old one (2), plugins (3 of 4 wrong, the list does not stand in the prompt), frames and watts (2 of 9), and single ones.
- The loss on unseen records fell to 0.072, 0.056 and 0.067 (0.096 in the run before); the seed with the lowest one has the lowest score.
- **Against the untrained E4B it is no worse, but not shown to be better.** The E4B in the tables above is the ordinary one, so E4B with the QAT weights was measured too (`results/2027-01-01-e4b-qat`, 4.7 GB): 77 and 55 as well, with other
  answers (8 questions changed in each direction). Against it the trained E2B won 15 and lost 9 (p = 0.31), won 15 and lost 12 (p = 0.70), won 16 and lost 10 (p = 0.33). What QAT does for E4B is the speech: 86 well formed answers of 88, as many as Qwen4.
  E4B is better at correcting notes (8 of 8), E2B trained at garbled requests (5 of 5 against 2) and at leaving things alone.

### The final sets, once, 2027-01-02

The three seeds after the last step and the untrained models beside them, asked the same way (`--ask change`). `results/2027-01-02-final`. How the sums are read was written into the plan before the first one was in.
No trained model had been measured on these sets and nothing was tuned on them. Not quite untouched: the untrained E2B, E4B, Bolt and Qwen3.5 2B answered the sets about notes on the first day, in the old way of asking, and were only counted. `final_tools` is used for the first time.

| | untrained | **seed 0** | **seed 1** | **seed 2** | E4B untrained | E4B QAT untrained | Qwen4 |
|---|---|---|---|---|---|---|---|
| notes and talk, of 174 | 113 | **151** | **153** | **151** | 146 | 143 | 168 |
| all other functions, of 90 | 53 | **79** | **76** | **80** | 69 | 71 | 89 |
| together, of 264 | 166 (63 %) | **230 (87 %)** | **229 (87 %)** | **231 (88 %)** | 215 (81 %) | 214 (81 %) | 257 (97 %) |
| well formed answers, of 174 | 150 | 151 | 144 | 144 | 144 | **169** | 164 |

- **The training works, by the rule:** every seed wins 70 to 72 questions against the untrained E2B and loses 7 or 8 (p < 0.0001), in both parts. The gain of the development sets (63 % is 76 % there, 87 % is 90 %) holds on new questions.
- **Against the untrained E4B: no worse, by the rule, and "better" is missed by a hair.** Five of the six comparisons stay below p = 0.05, one does not. Against E4B QAT 35 won and 19 lost (p = 0.040), 35 and 20 (p = 0.058), 30 and 13 (p = 0.014);
  against the ordinary E4B 32 and 17 (p = 0.044), 29 and 15 (p = 0.049), 26 and 10 (p = 0.011). The lead is there in both parts, each part alone is mostly too small to prove it.
- **Qwen4 stays far ahead**: 257 of 264. The seeds win 3, 3 and 1 questions against it and lose 30, 31 and 27. The training closes about 70 % of the way from the untrained E2B to its teacher. In its first run omlx had refused Qwen4 the first 110 questions for lack of memory ("507"), because a training process that I had ended was still holding its memory; that run is not valid and was repeated as a whole.
- The seeds agree: 211 of 264 questions are right with all three, 17 with none.
- **Speech stays the weak spot**, as expected, because the untrained E2B speaks: 144 to 151 well formed answers of 174. E4B QAT has 169.
- Every small model ran once. Two starts failed before any question was asked (a typing error in the model names; Qwen4 refused without `--any-size`).

### The same recipe on E4B, 2027-01-02

E4B QAT (4.7 GB), the same 400 records and settings, seed 0 only: 357 minutes (on a heated Mac, the GPU at 1,260 of 1,564 MHz). `results/2027-01-02-e4b-all400`, final sets in `results/2027-01-02-final`.

| | E4B QAT untrained | steps 200, 400, 600 | **step 800** | E2B trained, seeds 0, 1, 2 | Qwen4 |
|---|---|---|---|---|---|
| development: notes and talk, of 88 | 77 | 68, 81, 84 | **82** | 80, 78, 82 | 84 |
| development: all other functions, of 64 | 55 | 54, 49, 59 | **59** | 58, 57, 56 | 61 |
| final: notes and talk, of 174 | 143 | | **162** | 151, 153, 151 | 168 |
| final: all other functions, of 90 | 71 | | **79** | 79, 76, 80 | 89 |
| final: together, of 264 | 214 (81 %) | | **241 (91 %)** | 230, 229, 231 (87 %) | 257 (97 %) |
| final: well formed answers, of 174 | 169 | | **171** | 151, 144, 144 | 164 |

- **The training works on E4B too**, by the rule fixed before: 36 won, 9 lost against the untrained one (p = 0.0001).
- **Better than the trained E2B is not shown**: 20 won and 9 lost (p = 0.061), 20 and 8 (p = 0.036), 19 and 9 (p = 0.087). The lead is in notes and talk alone (p = 0.013, 0.049, 0.007); at the other functions both are equal.
- What E4B clearly has over E2B is the speech, and that it brings along untrained.
- The other functions are where both stay behind Qwen4 (1 won, 11 lost for E4B, p = 0.006).
- One seed, so this is a first sign. The threshold for talking about a broad programme again (82 of 88 without losses) is met exactly.

### On the way to other people's computers: llama.cpp, 2027-01-02

Goal (rwu): a recommendation for small graphics cards and for a model beside a game on a gaming PC. Google's own GGUF files (QAT, Q4_0), `llama-server` 1.2.0, our adapters converted by `to_gguf_adapter.py`; `evaluate.py --adapter` switches the
adapter on for the choice and off for what is said, in every request. Development sets, one run. `results/2027-01-02-llama-cpp`.

| | E2B trained, seed 0 | E4B trained, seed 0 | 12B untrained |
|---|---|---|---|
| notes and talk, of 88 | 79 (omlx 80) | 83 (omlx 82) | 82 |
| all other functions, of 64 | 57 (58) | 60 (59) | 59 |
| together, of 152 | **136** (138) | **143** (141) | **141** |
| well formed answers, of 88 | 71 | 84 | **88** |
| graphics memory for one user, 16,384 tokens | **1.7 GB** | **3.4 GB** | 7.9 GB |
| normal memory | 2.3 GB | 2.9 GB | 0.9 GB |
| time for all questions, four at once, on the Mac | 176 s | 302 s | 997 s |

- **The training survives the way.** Against omlx 0 won and 2 lost, 3 won and 1 lost.
- **One model in memory is enough**, llama-server switches the adapter per request. Ollama takes no adapters any more since 0.34.1 (ollama/ollama#14969; the message stands in the installed 0.40.25 as well).
- **E4B fits**: somebody reported that an adapter over all layers fails for E4B, because layers 24 to 41 share keys and values. Ours has none for these layers, all 516 matrices found their place.
- **The trained E4B is level with the untrained 12B** (7 won, 5 lost, p = 0.77), with less than half of the graphics memory and about a third of the time. **On the final sets as well: both get 241 of 264 (91 %)**, 15 won and 15 lost; notes and
  talk 162 and 163 of 174, all other functions 79 and 78 of 90, well formed answers 171 and 169 of 174. The 12B ran there once, in llama.cpp, the E4B in omlx.
- The memory is added up from what llama-server reports on the Mac (Metal). E2B and E4B keep their large word tables in normal memory. On a card of NVIDIA or AMD it should be about the same, **not measured**.
- Times on the Mac only compare the models with each other, and the Mac was hot.
- For the quality of an untrained model omlx is enough and faster (rwu); llama.cpp is for the question whether a converted one still does the same.

## One thing about the question changed, no training, 2027-01-01

`evaluate.py --twist`, see `asking.py`. What each result would mean was written into the plan before. `results/2027-01-01-twists`. Notes and talk, of 88 / all other functions, of 64:

| | untrained | trained on all functions |
|---|---|---|
| as it was | 67 / 49 | 76 / 55 |
| `numbers`: a number may also stand in quotation marks | 67 / 52 | 76 / 55 |
| `few`: five tools from the sorter and three that are always there | **71 / 53** | 76 / 54 |
| `numbers` and `few` | 70 / 54 | |
| `renamed`: made-up names for all tools | **57 / 45** | **75 / 52** |

- **The grammar was a trap.** It took a frame rate as a bare number or the word "unlimited" in quotation marks. All five numbers that had become "unlimited" or "off" arrive as numbers once they are allowed in quotation marks too, four of the
  five requests are then right; frames and watts go from 4 to 8 of 9. The prompt is the same. A grammar that offers a word and a number has to take the number as text as well, or the quotation mark decides.
- **Fewer tools help the untrained model**: 10 won, 2 lost (p = 0.04). The sorter alone is worse than the language model (112 of 146 against 122), but the right tool is among its first five for 142. The trained model gains nothing from it.
  Whether it saves time is open: the long prompt is the same every time and can be cached, a short one that changes cannot.
- **The training taught rules, not names.** Under made-up names the untrained model falls by 14 of 152, the trained one by 4. So no run with changing names is needed. Not tested: new descriptions, and tools that did not exist in training.
- The cheap things together (124) come near the training (131); 16 won, 9 lost between `few` and the trained model, which is no proof of a difference (p = 0.23).
