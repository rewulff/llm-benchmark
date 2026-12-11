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
| S2b | as S2 but `--max-memory 28G`: all experts resident (19.2 GB) | 23.2 s / 47.0, peak 25.8 GB | 103.6 s / 34.2, peak 26.4 GB | 216.8 s / 33.4, peak 27.3 GB, min free 16 % |
| S3 | as S2 with unsloth UD-IQ4_XS @3260a77d, 26G: all experts resident (16.6 GB) | 23.2 s / 46.3, peak 22.7 GB | 102.7 s / 43.2, peak 23.3 GB | 215.6 s / 42.5, peak 24.3 GB, min free 24 % |
| S2 | Splash backport, unsloth UD-Q4_K_M @3260a77d (8-bit attention/routers), `--max-memory 26G`, 1 lane, `--strict-thinking`, thinking budget 8192, `--idle-release off`; 90-91 % of experts resident, rest streamed from SSD | ~469 / 45.6, TTFT 23.7 s, peak 24.8 GB | ~370 / 37.3, TTFT 119 s, peak 25.4 GB | ~384 / 35.5, TTFT 230 s, peak 26.3 GB |

S2c (as S2, 3 lanes; combined = all completion tokens / wall time of the batch incl. prefill):

| Prompt | 1 request | 2 parallel | 3 parallel |
|---|---|---|---|
| ~11k | 22.2 tok/s combined | 23.2 (TTFT 24 / 62 s) | 24.2 (TTFT 24 / 61 / 100 s) |
| ~44k | 7.5 | 7.9 (TTFT 107 / 236 s) | 7.8 (TTFT 114 / 246 / 368 s) |

Parallel requests add almost nothing on this machine: prefills run one after another (TTFTs
stack up) and decode per request drops to 14-19 tok/s while others decode. Peak 27.0 GB, min free 14 %.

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
- Splash with UD-Q4_K_M (recommended against the reasoning loop) is 10-13 % slower in decode than
  MXFP4 at a 26 GB cap; 9-10 % of the experts stream from SSD.
- S3 (UD-IQ4_XS) is the best fit for 32 GB on speed and memory: all experts resident at 26 GB,
  decode 42-46 tok/s even at 44-88k (Q4_K_M: 33-37), peak 24.3 GB. Quality of IQ4_XS not measured.
- Not compared yet: output quality (different weights: MXFP4 vs oQ4e) - needs the DS suite and
  king-eval on both.
