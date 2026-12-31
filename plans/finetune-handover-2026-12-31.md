# Handover: fine-tuning very small models (2026-12-31)

From the Deck-o-Tron session to the supervisor of the general topic. The plan, its rules and gates are in `finetune-small-models.md`, this page says what exists and what to watch.
Decided by rwu: the topic moves to the meta level (`Arbeitsverzeichnis`), with its own supervisor. The Deck-o-Tron session only gives feedback from now on.

## Where it stands

- Approved by rwu on 2026-12-31. Priority: an experiment. Deck-o-Tron does not wait for it: "cloud first", and Gemma 4 E4B passes the bar untrained (notes 32/34, longer talk 8/8, 0.9 s).
- Step 0 done on the Mac (`finetune/to_litertlm.py`). **Next is step 1:** new test sets (development and final) before any training data. Then a small trial with 100 examples, and stop if it shows nothing.
- Trained first: Deck-o-Tron's behaviours "takes notes" and "notes in a longer talk", Gemma 4 E2B, then Qwen3.5 2B with the same recipe.
- PPLE is **not** a training case now (reasons in the plan). It has its own session, `ppl-enhancer#470` (Gemma 4 E4B against Qwen3-VL-4B) and `#448` (tax field).

## What exists

| what | where |
|---|---|
| original Gemma 4 E2B (10 GB), venv with litert-torch 0.12.0, first `.litertlm` | `~/omlx-test-models/ft/` |
| untrained models for the baseline, in omlx and through Bifrost | `gemma-4-e2b-plain`, `qwen35-2b-plain` |
| the checks | `formin/deck-o-tron`, `bench/ladder.py` runs all of them; start from a frozen copy of the repo (a run takes about 20 minutes per model) |
| how the baseline was run, and how to unload a model in omlx | `/private/tmp/handover-2026-12-31/training/` (`base.zsh`, `om.py`), copy them, the folder is not kept |
| raw answers of the baseline | `~/orca/workspaces/deck-eyes/m1-voice-loop/runtime/baseline/` (not in Git) |
| harness for small models | `src/deckotron/small.py`, `harness.py` in `formin/deck-o-tron`, from version 0.9.0 |
| LiteRT-LM and Google's E2B for comparison on the Steam Deck | `~/.local/share/deck-o-tron/llm/litert/` on the Deck |

## Rules that go with it

- **The Steam Deck belongs to rwu's gaming.** No access without asking rwu, no GPU load unannounced, never `pkill` by pattern there (it ended Steam once).
- **One local model at a time on the Mac.** Look at what omlx has loaded before a run, unload afterwards. The PPLE session needs the same GPU: agree on it by Orca mail.
- Teacher is Qwen4-35B-A3B, locally. No Claude outputs in the training data.
- Wait for runs by PID, not by name: a wait command that contained the script's name once waited for itself for 12 minutes.
- Read failures before training on them. Two of our worst numbers were faults of the harness or of the measurement.

## To clean up when the topic ends

- Bifrost: VK `Deck-o-Tron Bench` (`~/.config/bifrost-vk-deckotron-bench`), and `qwen35-2b-plain`, `gemma-4-e2b-plain` on `omlx-key`, in the DB **and** in `config.json`; entry of 2026-12-31 in `infrastructure/lab02/services/ct-109-llm-gateway.md`.
- Mac: `~/omlx-test-models/ft`, the two links in `~/omlx-test-models/mlx-community/`. Deck: the folder above, by the Deck-o-Tron session.

## Where the result goes

`finetune/` and a finding in `README.md` here; a rule in `lib/local-llm/MODELLWAHL.md` (when to train, when to change the harness, when to take the next larger model).
