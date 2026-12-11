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
- Server: omlx **0.8.6rc1** ("edge", rwu 2026-12-11; production stays 0.8.5). 0.8.6rc1 has
  Qwen4 fixes relevant here: PLE pread batching and eviction probing via mincore (#6021), host-side
  PLE row hashing (#6065), reasoning framing in structured output (#5964). omlx#5986 (TurboQuant on
  QSA) is not in it. Model settings and global sampling copied 1:1 from production, weights at the
  production revisions (etags verified), so only the server version differs.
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

## Phase 2 (rwu, 2026-12-11): second backend behind Bifrost, load balancing

If Qwen4 runs cleanly on the M2 Pro: attach it to Bifrost (CT109) as a second omlx backend and
test whether Bifrost is usable as a load balancer across the two Macs. To check first, not assume:
- Reachability CT109 -> test Mac (LAN 10.0.67.126 is RFC1918: route from lab02 or NetBird on the
  test Mac; `allow_private_network` per backend, bifrost-gateway skill workflow 1).
- omlx on the test Mac must listen beyond 127.0.0.1 with its own API key (env var in bifrost.env).
- How Bifrost v2.6 balances: base_url is per provider, so two backends = two providers with VK
  weights (weighted random) plus fallbacks - verify whether a bare model name is routed across
  both, and whether any load-aware mode exists. Weighted random does not respect "one in flight
  per machine".
- Both backends must serve the same model id; server versions differ (production 0.8.5, test
  0.8.6rc1), so measurement columns that need one declared server state must not use the pool.
- Gate tests after every change (T0 401, provider_blocked, positive control); VK assignment is
  rwu's decision.

## Cleanup

The machine stays a playground (rwu). At the end: stop omlx, note what is installed; nothing is
deleted without rwu (models stay for the TurboQuant re-run).
