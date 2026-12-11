# Splash vs omlx on the production M4 Pro (2026-12-11 evening)

Plan: `plans/splash-vs-omlx-ab.md`. MacBook Pro M4 Pro, 48 GB, macOS 26.7.3 - the normal work Mac,
busy (27 % free and 10.9 GB swap at the start), OSA runs stopped. Runner `run_engine_ab.py`, prose
task, 1024 output tokens, effort high, vendor sampling per request, one request at a time, one rep
per cell, cold prefix (unique first line). E1 and SM4 ran back to back (21:42-21:57).

- **E1**: omlx 0.8.5, `Qwen4-35B-A3B-oQ4e-mtp` (production, fingerprint 8e435824c757, MTP on).
- **SM4**: official Splash 1.8.0 (brew incoai/tap), `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M` @3260a77d,
  draft `incoai/Qwen4-35B-A3B-DFlash2` @c5a91526, `--max-memory 34G`, 1 lane, KV int8,
  `--strict-thinking`, thinking budget 8192, `--idle-release off`. All experts resident (19.2 GB),
  PLE table (11 GB) streamed from SSD.

| Prompt (tokens) | E1 omlx: TTFT / decode / peak | SM4 Splash: TTFT / decode / peak | Splash vs omlx |
|---|---|---|---|
| ~85 | 0.6 s / 65.4 tok/s / 31.1 GB | 0.2 s / 88.5 / 25.7 GB | decode 1.35x |
| 11,102 | 30.1 s / 63.1 / 32.0 GB | 12.1 s / 78.6 / 25.9 GB | prefill 2.5x, decode 1.25x |
| 44,166 | 125.8 s / 59.4 / 39.9 GB | 53.1 s / 78.0 / 26.5 GB | prefill 2.4x, decode 1.31x |
| 88,297 | aborted by the omlx memory guard after 235 s (34.7 GB > hard watermark) | 113.9 s / 67.9 / 27.6 GB | omlx fails |

Not measured yet: output quality (different weights: UD-Q4_K_M vs oQ4e), tool calling and JSON
schema behaviour, long agent sessions (reasoning loop), several reps. Single measurements.
