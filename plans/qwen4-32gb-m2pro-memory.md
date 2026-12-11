# Plan: Qwen4-35B-A3B on a real 32 GB Mac (M2 Pro) - memory tests

**Status:** started 2026-12-11. **Decided by rwu, 2026-12-11:** use the spare JEB MacBook Pro
(M2 Pro, 32 GB) as a playground for memory tests ("nicht für Performance aber für Speichertests").
The laptop is clean with a local account only - no JEB data on it, no compliance issue (rwu).
Replaces the 32 GB *simulation* on the 48 GB Mac (see memory note: simulation waited for omlx#5986).

## Machine (read 2026-12-11 14:48)

| | |
|---|---|
| Host | 10.0.67.126 (LAN), user `llm-test` (admin; sudo needs a password - rwu) |
| Access | SSH key `~/.ssh/id_ed25519_llmtest` (dedicated, this test only), host key ED25519 `SHA256:DYozFn/...qcSKuMXts` |
| Chip | Apple M2 Pro, 10 CPU / 16 GPU cores, ~200 GB/s memory bandwidth (production Mac: M4 Pro, 273 GB/s) |
| RAM / disk | 32 GB / 885 GB free |
| OS | macOS 27.2.1, on AC power, Homebrew 7.0.20 owned by `llm-test` |
| State | 95 % free, no swap, `iogpu.wired_limit_mb` 0 (default) |

## Questions

1. Does Qwen4 oQ4e-mtp (PLE table on SSD) run stably on 32 GB, and with how much context
   (8k / 32k / 64k / 128k)? Peak footprint, wired memory, swap-out, omlx memory aborts.
2. What does raising `iogpu.wired_limit_mb` (26-28 GB, as others do) change?
3. How often is the PLE table evicted ("eviction suspected") and what does it cost in decode speed?
4. Do two requests in flight fit at 32k context?
5. Same cells for Inkling 2 Mini oQ4e as the smaller fallback.
6. Later (after omlx#5986 is merged): TurboQuant KV on vs off - the before/after comparison.
7. Optional: a "user is working" cell with simulated memory pressure.

Speed numbers are recorded but are not the goal (different chip). Expectation from bandwidth
alone: roughly 0.7x the M4 Pro decode - an inference, to be measured.

## Rules

- Synthetic prompts only (runner filler and probes). No OSA, JEB or customer data on the machine.
- Same server state as production: omlx 0.8.5, the Qwen4 entry of `model_settings.json` and the
  global sampling copied 1:1; `settings_fingerprint.py` on the test Mac must print the production
  id `8e435824c757` (same weights revisions) before any cell counts.
- omlx API key generated with `openssl rand -hex 32` on the test Mac, stored there in
  `~/.config/omlx/api-key` (0600); a copy for the runners on the production Mac in
  `~/.config/llmtest-omlx-api-key` (0600). omlx listens on the LAN only if needed; runners run on
  the test Mac itself (rsync of `runners/`), so 127.0.0.1 is enough.
- sudo steps (wired limit) are run by rwu by hand; the value is written into the results.
- Nothing from the production Mac is read in bulk while OSA runs (weights come from Hugging Face,
  not via rsync, to keep the production page cache untouched).

## Steps

1. Install omlx 0.8.5 (`brew install jundot/omlx/omlx`, check the version first; pin if the tap
   moved on). Start it as a user service, check `/health`.
2. Download `mlx-community/Qwen4-35B-A3B-oQ4e-mtp` at the production revisions (non-MTP shards
   1818a053, MTP shard b2ba2a33) and Inkling-2-Mini-oQ4e-mtp; apply the production settings;
   verify the fingerprint.
3. Copy `runners/` (+ tests) to the test Mac; run the test suite there once.
4. Cells (`run_context_memory.py` for context growth, `run_engine_ab.py` for concurrency;
   `memguard.sh` alongside, 5 s samples):
   - W0: wired limit default - Qwen4 at 8k / 32k / 64k / 128k, one request.
   - W1: wired limit raised (rwu: `sudo sysctl iogpu.wired_limit_mb=27648`) - same contexts.
   - C2: best of W0/W1 - two requests in flight at 32k.
   - I0: Inkling 2 Mini, same contexts as W0.
   - P1 (optional): W-best with simulated pressure (`memory_pressure -l warn`) to mimic a work Mac.
5. Results to `results/qwen4-32gb-m2pro-<date>/` (cells, footprint logs, omlx log excerpts,
   machine record). Summary with a clear "measured / inferred" split.

## Cleanup

The machine stays a playground (rwu). At the end: stop omlx, note what is installed; nothing is
deleted without rwu (models stay for the TurboQuant re-run).
