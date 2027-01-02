# Can fine-tuning lift a very small model over the bar of a real product?

State 2026-12-31: agreed with rwu, step 0 done on the Mac, step 1: test sets and baseline done (`finetune/README.md`). First case is Deck-o-Tron (voice companion, `formin/deck-o-tron`), second case is PPLE.
The point is not one tuned model, it is knowledge that carries over: **what training repairs, what it does not, and what it costs.**

## Why it might work

Deck-o-Tron's checks, same harness and settings for all, 2 runs each, 2026-12-31:

| check | kind | Gemma 4 E2B, untrained | Nemotron Bolt E4B (the bar) |
|---|---|---|---|
| facts about a game | knowledge | 16/16 | 16/16 |
| place of a switch | knowledge | 12/20 | 14/20 |
| knows itself | knowledge of a closed field | 16/26 | 18/26 |
| takes notes when asked | behaviour (decision) | 12/34 | 26/34 |
| does with its notes what it is asked in a longer talk | behaviour (decision) | 0/8 | 8/8 |
| fitting mood | behaviour (style) | 15/28 | 20/28 |

Hypothesis: training repairs behaviour and does not repair knowledge. Both halves are to be measured, the second one too.

**Read the failures before training on them (2026-12-31).** Half of what E2B did wrong with notes was ours: it noted our own line about the running game, because that stood in front of
the user's sentence. Marking the sentence took it from 10 to 20 of 34 without any training, and Qwen3.5 2B went from 17 to 26 through the harness of the night. An earlier version of this
plan called the last but one row "honesty"; the check counts jobs done, and false claims are held back by the harness anyway. New starting point with that harness:

| | notes | in a longer talk | places | itself |
|---|---|---|---|---|
| Gemma 4 E2B | 20/34 | 0/8 | 12/20 | 12/26 |
| Qwen3.5 2B | 25/34 | 2/8 | 8/20 | 6/26 |

## Questions, so that the answer carries over

1. **Behaviour or knowledge?** Every check is labelled before the training. Do the gains follow the label?
2. **How many examples?** The same training with 100, 300 and 1,000 examples.
3. **Is it better than the cheap ways?** Baseline is the tuned harness (choose first, fixed answer form, makers' settings), not the bare model.
4. **Does it survive the way to the device?** The same checks after each step: full precision, 4 bit MLX, GGUF, LiteRT-LM. A loss in between is a finding.
5. **What does it break?** All checks run, also those that were not trained, plus a few general tasks of this suite.
6. **Is it the method or the model?** The best recipe once more with Qwen3.5-2B, without new tuning.
7. **Is it the method or the task?** The same recipe on PPLE. Only then do we call it general.

## Rules

- **The test set is written before the training data and never trained on.** Split by intent, game title and wording, not by random row; a check
  for near duplicates runs before every training. The old checks were used while tuning the harness, so they only count as a second opinion.
- One development set for choosing settings, one final set that is used once per finished candidate.
- The final recipe is trained with 3 seeds. A single run is a data point.
- Teacher is an open model whose licence allows it (Qwen4-35B-A3B, Apache 2.0, runs locally). No Claude outputs. Every record names its origin.
- Examples include the refusals: no tool needed, tool failed, not possible. Otherwise the model learns to always act.
- Kept for every run: base model and revision, data hash, settings, seed, tool versions, all raw answers.

## Steps and gates

0. **The way to the device first.** Turn the untrained E2B from Hugging Face into `.litertlm` ourselves and compare with Google's own file. Google has
   notebooks for this (`Gemma4_E2B_TorchTPU_Fine_Tuning`, `medgemma2_gemma4_e4b_scin_sft_finetune_litertlm`), written for Colab. If it fails: GGUF and
   llama.cpp stay open, which is slower on the Deck.
   **Done on 2026-12-31 on the Mac:** `finetune/to_litertlm.py`, 5 minutes, 2.86 GB, answers properly in German on the Mac's graphics. Open: speed on the Deck beside
   Google's own file.
1. Test sets, then training data in the `chat`/`tools` form of `mlx_lm.lora`.
   **Test sets and baseline done on 2026-12-31**, see `finetune/README.md`. The old gate does not fit the new questions; **rwu wants a new one**: as good as the bar (Bolt, E4B) on the same questions.
   The figures are set after 1a, because the count changes.

   **A step back (rwu, 2026-12-31).** What is right and which mistake costs what: decided by rwu, in `evaluate.py`. Five ways to ask, compared on four small models: `finetune/README.md`. It confirms
   the article "Die drei Währungen der KI-Intelligenz" (wulffit.de, 2026-08-04): size, instruction, thinking. The article does not know training, so the question of this topic is now:
   **once the instruction is settled, can training stand in for size, and at what price?**
   **The trial (go from rwu, 2026-12-31):** the instruction stays as it is for all models (way `change`). E2B has 57 of 88 on the development sets with it, E4B 75, the teacher 84. 100 records of the
   teacher. **It goes on only if E2B then gets at least 63**, a third of the gap; else the result is "with models this small, buy size, not training". If it does: 300 and 1,000 records, 3 seeds, the
   final sets, then Qwen3.5 2B. Thinking is left out: it costs time with every answer, and the Deck has none.
   **After the trial (rwu, 2026-12-31), in this order:** 1. update the inference stack (omlx, Splash, llama.cpp; backup, update, verify; agree with the PPLE session, it uses llama-server). Not before: the
   trial and its control have to run on the same versions. 2. The quick test: the same scenes with 4 requests at once, omlx against Splash (its limit in omlx is 2 now). 3. If the trial goes on, the untrained
   control is measured again on the new versions first.
   **Result of the trial (2026-12-31):** passed, 71 of 88 in full precision (untrained 59) and 67 at 4 bits (untrained 49), E4B untrained 77. **Corrected the same evening:** the losses elsewhere are not small, the trained model speaks far worse (74 → 28 well formed answers of 88 in full precision, `finetune/speech.py`). Table and caveats in `finetune/README.md`.
   How far it goes on (rwu, 2026-12-31): broadly, if a usable brain for Deck-o-Tron can come out of it, else only what the questions and the article need. Judged as "else": the small programme below.
   **The small programme:** QAT weights measured first (done, they are the base now); the 100 records again with the new recipe; 300 records; two more seeds of the best recipe; one run on E4B; the final sets once.
   If E4B gets 82 or more without losing elsewhere, the broad programme is talked about again.
   **First result with the new recipe (2026-12-31, 22:00):** E2B QAT, the same 100 records, seed 0: 81 of 88 after 300 steps, 82 after 250; untrained 67, E4B untrained 77, teacher 84.
   **rwu, 2026-12-31, 22:15:** a spot check with game pictures first (`finetune/look.py`), then the 300 records over **all functions but looking at the screen**, instead of three times as many notes. The question: can the small one learn
   to operate the whole of Deck-o-Tron? New test sets for that were written before any data (`dev_tools`, `final_tools`). Wit, longer talks and knowledge about games are not part of it.
   **Fixed before the next runs, so that nobody picks the nicest state afterwards:** seeds 1 and 2 with the same data and settings; what counts is the state after the last step, not the best one on the way. The recipe holds if all
   three seeds end at 77 or more, the level of the untrained E4B. If one falls below it, the spread is the result, and more records come before anything else. The final sets are run once, for the recipe that is settled then,
   with all its seeds.
   **Seed 1 (2027-01-01, 00:30): 81 as well. But both seeds lose elsewhere: all other functions 49 → 38 and 28 of 64.** So a recipe with notes alone is no candidate, and its third seed is left out; the time goes to the
   run over all functions. A change of what was fixed above, made after seeing the figures, therefore written down.
   **Fixed for that run, before it:** the 100 records about notes and talk and 200 about all other functions, 2 epochs (600 steps), else the same recipe, seed 0; the state after the last step counts. It is a success if notes and talk
   reach at least 77 of 88 (untrained E4B) **and** the other functions at least 55 of 64 (untrained E4B; E2B untrained has 49). If only one of the two holds, the shares of the data are the next thing to look at. If it is a success: two
   more seeds, then the final sets once.
   **Three measurements behind that run, without any training, written down before their figures (2027-01-01, 04:45).** rwu asked whether a more abstract training would carry over better, and what the good practice is for
   turning a phrase into a tool call. Errors of the untrained E2B QAT on the 152 development questions: 19 of 36 have the right function and wrong details, 6 act unasked, 5 talk instead, 5 take another function, 1 is none of these.
   Six of the 19 note something about the game as being about the user; five turn a number for frames or watts into "unlimited" or "off".
   - `numbers`: the grammar takes a number without quotation marks or the word with them; everywhere else in the prompt numbers stand in quotation marks. Guess: the mark comes out of habit and then only the word is left. If the numbers
     arrive once they are allowed in quotation marks too, it was the grammar, and Deck-o-Tron gets that as a proposal. If not, the guess was wrong.
   - `few`: only five tools, chosen by a sorter (sentence embedding `multilingual-e5-small` and a logistic regression, trained on the teacher's 791 sentences; the right tool is among its first five for 142 of 146 sentences), and three
     that are always there. Worth going on with if the untrained model gains at least 5 of 152 and loses in neither set.
   - `renamed`: all tools under made-up names. If the trained model loses clearly more than the untrained one, it has learned names and not rules. Then, and only then, one run with the same 300 records, half of them with changing names and
     descriptions.
   **Results (2027-01-01, 06:00), details in `finetune/README.md`:** the run over all functions ends at 76 of 88 and 55 of 64. **Not a success by the rule above, one question short on notes.** Nothing is pushed out any more.
   `numbers`: the guess was right, it was the grammar. `few`: +8 of 152 for the untrained model, nothing for the trained one. `renamed`: the trained model loses 4, the untrained one 14, so it learned rules and not names,
   and the run with changing names is not needed.
   **Fixed for the next run, before it:** the shares, as said above. 200 records about notes and talk (176 can be had from the scenes there are; the teacher makes more of the four kinds that are short, among them sentences that only sound like a request) and the same 200 about the other functions, 2 epochs
   (800 steps, about 3.2 hours), seed 0, the same two thresholds. If it holds: two more seeds, then the final sets once. **If it misses again, E2B ends here**, as "trained it reaches the untrained E4B", and the one run on E4B is next.
   No third try on E2B: every further one would fit the recipe to the development sets.
   **The data for it (2027-01-01, 08:50, before the run):** `all400`, 200 + 200 records to train, 25 to validate, sha256 of `train.jsonl` d2a566a27c53097b. The teacher made 82 more scenes (`t100c`, `t100d`) of the four short kinds.
   282 of the 300 records of the run before are in it again. Nothing of it is near a sentence of the tests (`leakcheck.py`). One new filter in `make_data.py`, found while reading the records: a note that is a question is left out.
   **Result (2027-01-01, 13:19): 80 of 88 and 58 of 64, a success by the rule above, with seed 0.** Seeds 1 and 2 follow with the same data. The recipe holds if all three seeds end at 77 and 55 or more; if one falls below, the spread is the
   result. Either way the final sets are run once then, with all three seeds and with the untrained E2B, E4B and Qwen4 beside them.
   **A gap in the comparison, found on 2027-01-01 at 15:20, before seeds 1 and 2:** "E4B untrained" (77 and 55) is the ordinary 4-bit E4B, while our E2B stands on Google's QAT weights, which alone gave E2B 12 questions. So "better than the
   untrained E4B" is not shown yet. E4B with the QAT weights in the same form is measured next, on the development sets; it is the base of the run on E4B anyway. The thresholds (77 and 55) stay as they were fixed. The final sets are run with
   both E4B.
   **Measured (2027-01-01, 16:15):** E4B QAT untrained 77 and 55, the same sums as the ordinary one. **Seed 1: 78 and 57, holds as well.** Seed 2 after the tests of the PPLE session.
   **Seed 2 (2027-01-02, 01:52): 82 and 56. All three seeds hold, so the recipe holds.** The final sets run once from 01:53. A first start at 01:53 had a typing error in the model names: every question ended with "404", no model saw one, so this does not count as a run.
   **How the final sets are read, fixed before the first sum is in:** 174 questions about notes and talk, 90 about the other functions, each seed compared question by question (sign test). "The training works" if every seed beats the
   untrained E2B with p < 0.05. "Better than the untrained E4B" only if every seed beats both versions of E4B with p < 0.05; "no worse" if the mean of the three seeds is at least the sum of E4B and no seed loses with p < 0.05;
   else "worse". Only sums are looked at, and the recipe for E2B is not changed afterwards.
   **Result (2027-01-02, 02:23):** the seeds get 230, 229 and 231 of 264, the untrained E2B 166, the ordinary E4B 215, E4B QAT 214. By the rule: the training works; against the untrained E4B "no worse", and "better" is missed in one
   of six comparisons (seed 1 against E4B QAT, p = 0.058). Qwen4 gets 257 (second run; in the first one omlx had refused it memory). **E2B is finished with this.** Next is the one run on E4B with the same recipe and the same data.
   **Heat (2027-01-02):** on the heated Mac the GPU stays at about 15.6 W and 1,250 of 1,564 MHz in training, the validation takes 110 s instead of 89 s, while the fans turn at 5,000 to 5,400 of 7,826. The results do not depend on it, the hours do.
   More cooling was not tried; the run on E4B took 357 minutes at 16.5 W and 1,260 MHz.
   **E4B QAT with the same recipe and data, seed 0 (2027-01-02, 10:38): 82 of 88 and 59 of 64**, untrained 77 and 55. The threshold for talking about the broad programme again (82 without losses) is met exactly.
   Against the untrained E4B 16 won, 7 lost (p = 0.09); against the seeds of E2B 8 to 11 won, 5 to 7 lost (p = 0.21 to 0.63). The step before it (600) had 84 and 59; what counts is the last step, as always.
   **The final sets once for this candidate, fixed before the run:** "the training works on E4B" if it beats the untrained E4B QAT with p < 0.05; "better than the trained E2B" if it beats all three seeds with p < 0.05. It is one seed, so either
   is a first sign and not yet a result.
   **Result (2027-01-02, 10:44): 241 of 264.** The training works on E4B (36 won, 9 lost, p = 0.0001). "Better than the trained E2B" is not shown (p = 0.061, 0.036, 0.087). Speech 171 of 174. **The small programme is complete**, and the broad
   one is to be talked about with rwu.
   **rwu, 2027-01-02:** the article first (online since the same day), then a solution and a recommendation for **small graphics cards and for a model beside a game on a gaming PC**. Step 1, done: both trained models keep their level in
   llama.cpp, and the untrained 12B is no better than the trained E4B on the development sets. Step 2: the 12B on the final sets, once, as a further bar (fixed before: "level" if neither side wins with p < 0.05). **Result: level, 241 of 264 both, 15 won and 15 lost.** Step 3, only with a yes
   from rwu: a real gaming PC, speed and frames beside a game.
   PPLE as a second case waits: **rwu, 2027-01-01: we stay with Deck-o-Tron, PPLE can be tested later if there is need.** Its task is narrower, but the live model is close to its ceiling (ppl-enhancer#470).
   **Another base, checked on 2026-12-31 and taken** (`finetune/README.md`, "The QAT weights"; what follows is the plan as it was): Google's QAT weights, trained for 4 bits in the form Q4_0 (`google/gemma-4-E2B-it-qat-q4_0-unquantized`, 10.2 GB; the same for E4B, 15.9 GB; both
   Apache 2.0, seen on Hugging Face on 2026-12-31; the hint came from the Deck-o-Tron session, bonsAI uses the variant on the Deck). It aims at the weak spot of the trial, where E2B got 58 or 49 depending on the
   rounding. Before the next training: E2B QAT untrained, development sets, way `change`, in full precision and at 4 bits. `make_model.py` rounds to nvfp4, QAT was made for Q4_0 (blocks of 32), so it needs
   that form too. If 4 bits then lose clearly less than with the plain weights, QAT is the base for the rest and the trial's recipe is repeated on it once. Open: whether the gain survives a LoRA.
2. LoRA on E2B (`mlx-lm`, MIT; `gemma4` is supported), with prompt masking. **Gate on the new final set:** the rates of the bar, that is notes at
   least 76 % (26/34) and notes in a longer talk at least 88 % (7/8), and no other check worse than the spread between untrained runs. If the gate is missed with
   1,000 examples, we stop and write down why.
3. The way to the device, then speed and frame rate on the Deck. Training does not cure the frame drop beside a game (60 to about 38 fps while writing).
4. Qwen3.5-2B with the same recipe.
5. PPLE.

If plain Gemma 4 E4B passes the bar untrained, the product takes that one. The experiment is still worth it for PPLE.

## PPLE, the second case

PPLE reads documents with Qwen3-VL-4B. Its review queue has columns for what the reviewer chose (`review_queue`: `ppl_snapshot`,
`reviewer_selections`, `reviewer_action`). Real corrections are better than anything a teacher writes. To be checked first, reading only:

- how many reviewed documents there are, and how many with a real correction,
- which fields are corrected. A short, usual name of a correspondent is behaviour and promising; a digit misread is eyesight and probably is not,
- whether the existing alias table already does the job more cheaply.

**The harness comes before the training.** What helped Deck-o-Tron's small models most was to decide first and phrase afterwards, each step with a short
instruction and a fixed answer form. For PPLE that could be: first the kind of document, then only the fields that belong to it. This is measured against
the pipeline of today before anything is trained, on the same documents. If it is enough, there is no training.

**Privacy:** documents, training data and the trained weights stay on our own machines. Weights can give back what they were trained on, so a model
trained on real documents is treated as personal data and is never published or passed on to another customer. Whose documents may be used is rwu's
decision, before anything is exported. Needs `mlx-vlm` (images), so the tool differs, the rules and the report do not.

**Scope, decided by rwu on 2026-12-31:** documents in his Paperless with the tag `pple-to-process` may be used, for a model that only he and people he
knows personally use. Not for customers. So the recipe is general and may be published, the PPLE model and its data are personal and stay here.
Only counts were read so far; before a cloud model reads any content, rwu is asked.

**The set is the tag `pple-enhanced` (rwu, 2026-12-31):** 88 documents, all with a decision, 85 approved, none marked confidential, 43 correspondents.
Read-only; counts, and names of correspondents with rwu's leave. The model's own value of the **first try** beside what Paperless holds today:

| field | equal | remark |
|---|---|---|
| date | 86/88 | |
| document type | 84/88 | |
| correspondent | 83/88 | the 5 others: two nearly the same, one other form of Amazon, two misread letters |
| title | 69/88 | 84/85 in the approved try, after rescans |
| tax relevant | 56/85 (approved tries) | badly defined, see below |

The reviewer saw the model's value first, so agreement is somewhat flattering, and the set leans towards Qwen when another model is compared.

**Corrected:** an earlier version said 62/88 for the correspondent and recommended filling the alias table. That compared the wrong field: `korrespondent` holds
the merged value, partly the old guess of Paperless; the model's own value is `fields.korrespondent.ai`. There is next to nothing for aliases to repair.

**So PPLE is no case for training now.** The fields that are well defined have almost no room left, and the one with room has no valid labels: "tax relevant" mixes two
questions, input tax of the business and deduction in the private income tax return (rwu, 2026-12-31; `ppl-enhancer#448`). Definition first, then labels, then measuring.
What is worth doing, in a session of its own (`ppl-enhancer#470`): Qwen3-VL-4B (live) against Gemma 4 E4B on these 88 documents. The verdict "weak eyesight" for Gemma from April rests on one document.

## Where the result goes

- Hugging Face (idea of rwu, 2026-12-31), as a sign for Deck-o-Tron: only a model that passes, with honest figures. Gemma 4 and Qwen4 are Apache 2.0. Before that the way of asking has to be in Deck-o-Tron,
  and Ollama users need a GGUF that is measured by itself. Nothing is uploaded without rwu's word.
- A follow-up article on wulffit.de (rwu, 2026-12-31): does training belong into the triangle? rwu's idea for the picture at the top: an old PC with a bandana, skipping rope, a gym in the background.
- Here: `finetune/` with recipe, data tools, test sets of Deck-o-Tron and the results per run; a finding in `README.md`.
- `lib/local-llm/MODELLWAHL.md`: a short rule when to train, when to change the harness, when to take the next larger model.
- Deck-o-Tron: `docs/local-models.md`, for users: which model for which computer, how to set it and the server up, what it is bad at.
