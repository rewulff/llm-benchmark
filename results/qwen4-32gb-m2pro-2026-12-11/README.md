# Qwen4-35B-A3B on a 32 GB M2 Pro - memory and speed (2026-12-11)

Plan: `plans/qwen4-32gb-m2pro-memory.md`. Machine: MacBook Pro M2 Pro (10 CPU / 16 GPU cores),
32 GB, macOS 27.2.1, nothing else running. Synthetic prompts only (`run_context_memory.py` filler,
`run_engine_ab.py` prose task). Prompt sizes are the real token counts (the filler gives ~1.38x the
requested size). One request at a time, one rep per cell - single measurements, not averages.

omlx cells: omlx 0.8.6rc1 (production runs 0.8.5), weights `mlx-community/Qwen4-35B-A3B-oQ4e-mtp`
at the production revisions (etags verified), model settings and global sampling copied from
production (settings fingerprint `8e435824c757`), PLE table on SSD, no omlx custom kernels.
Splash cell: Splash M1/M2 backport 1.8.0-m1 (paperniuk/splash, unofficial), weights
`Duckets/Qwen4-35B-A3B-Splash-4bit` (MXFP4, no MTP head) @3e4b89ac, draft
`incoai/Qwen4-35B-A3B-DFlash2` @c5a91526, KV int8, `--max-memory 28G`.

| Cell | Setup | 11k prompt | 44k prompt | 88k prompt |
|---|---|---|---|---|
| W0 | omlx, wired limit default, guard tier aggressive | Metal OOM mid-prefill | Metal OOM | rejected by omlx preflight |
| W1 | wired limit 31129 MB, tier aggressive | aborted by omlx guard (25.7 > 25.4 GB) | - | - |
| W1b | wired 31129, tier custom 29 GB, TurboQuant 4-bit on | 218 / 59.5 tok/s, TTFT 51 s, peak 29.8 GB | 190 / 46.7, TTFT 233 s, peak 30.1 GB | process died (no log line, launchd restart; likely killed for memory, not verified) |
| W1c | as W1b, TurboQuant off | 223 / 65.4, peak 29.6 GB | 190 / 46.6, peak 30.1 GB | not run |
| W1d | as W1b, DFlash2 (incoai) instead of MTP | 236 / 60.5, peak 29.7 GB | 199 / 46.5, peak 29.8 GB | not run |
| S1 | Splash backport, MXFP4 | ~487 / 50.0, TTFT 22.8 s, peak 22.7 GB | ~430 / 42.4, TTFT 103 s, peak 23.3 GB | ~409 / 34.7, TTFT 216 s, peak 24.4 GB, min free 23 % |

Columns: prefill tok/s / decode tok/s. Splash prefill = prompt tokens / TTFT (client side).

Findings (measured unless marked):
- Default macOS settings cannot run Qwen4 oQ4e on 32 GB with omlx: the Metal wired limit and the
  omlx memory guard both stop it below 11k tokens. With wired 31129 MB and a 29 GB custom guard it
  runs to 44k; 88k kills the process instead of a controlled abort.
- TurboQuant 4-bit KV on/off makes no difference in memory or prefill on Qwen4 (omlx#5986 not
  fixed in 0.8.6rc1).
- omlx DFlash2: drafter attached and active (3.2-3.7 tokens per cycle, 88-97 % accepted) but decode
  is the same as with the built-in MTP head on this machine.
- Splash backport: 2x faster prefill, ~6 GB less memory, 88k without pressure (KV and PLE table
  streamed from SSD); decode 10-20 % slower than omlx (2.3-2.7 tokens per cycle).
- Not compared yet: output quality (different weights: MXFP4 vs oQ4e) - needs the DS suite and
  king-eval on both.
