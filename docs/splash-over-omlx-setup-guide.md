# Qwen4-35B-A3B on Splash behind oMLX - setup guide (state 2026-12-12)

How we serve Qwen4-35B-A3B on a MacBook Pro M4 Pro (48 GB) for an agent workload (n8n agent,
tool calls, long cached system prompt, several requests in flight), and how to rebuild it on a
bigger Mac (e.g. M5 Max 128 GB). Written to be handed to Claude Code as the brief.

## What it is

- **oMLX** (`jundot/omlx`, 0.8.6rc1) is the front end: OpenAI/Anthropic-compatible API, API keys,
  dashboard, model list. It starts **Splash** itself as an external engine for GGUF models.
- **Splash** (`incoai/splash`, 1.8.0) does the inference in its own process: own Metal engine,
  DFlash2 speculative decoding, int8 KV pages, prefix cache, SSD streaming of experts/KV.
- **Model:** `unsloth/Qwen4-35B-A3B-GGUF`, variant **UD-Q4_K_M** (8-bit attention and routers),
  revision `3260a77d6f04ad2a5b227b1915b6a1d148140fad`. The Splash maintainers recommend this
  quant against the reasoning loop seen with other 4-bit quants (incoai/splash#1050).
- **Draft:** `incoai/Qwen4-35B-A3B-DFlash2` (revision `c5a91526...` in our runs).
- oMLX lists the GGUF as model `Qwen4-35B-A3B-UD-Q4_K_M`; clients call that id.

## What we measured (M4 Pro 48 GB)

Synthetic, one request, cold prompt (`results/splash-vs-omlx-2026-12-11/`):

| | oMLX 0.8.5, MLX oQ4e | Splash 1.8.0, UD-Q4_K_M |
|---|---|---|
| TTFT ~11k prompt | 30.1 s | 12.1 s |
| TTFT ~44k prompt | 126 s | 53 s |
| prefill / decode | 1x / 1x | 2.4x / 1.3x |
| ~88k prompt | aborted by the memory guard | runs, 27.6 GB peak |

Real agent workload (gateway log, 5.7 min, MacBook only, 3 in flight, 2 Splash lanes,
82 % of prompt tokens served from the prefix cache) versus the same Mac on oMLX MLX the night before:

| per 10 min | oMLX MLX oQ4e | Splash behind oMLX |
|---|---|---|
| requests | 20-30 | ~69 |
| completion tokens | 12k-20k | ~41k |
| prompt tokens | 400k-650k | ~1.26M |

Short window and different companies, so read it as ~2.5x, not as a precise factor.
Observed on the dashboard: two lanes decode at ~60 and ~54 tok/s at the same time; while a third
request prefills, the decoding ones drop to ~20 tok/s (oMLX MLX: below 5). That, plus the prefix
cache, is where the agent-workload gain comes from.

Synthetic cold prompts gained only 1-4 % from extra lanes, because Splash runs prefills one
after another. Extra lanes pay off when prompts are mostly cached and decode dominates (agents).

Quality: on our German-language data-extraction suite (DS, 52 tasks) oMLX oQ4e and Splash
UD-Q4_K_M both scored 50/52, 0 CJK characters. Agent run: all judgement fields present, no
malformed tool names, no empty replies, no loops in 15 + 2 companies.

## Setup steps

1. **Install** (Apple Silicon, macOS 26.4+; official Splash needs M3 or later, M1/M2 use the
   unofficial backport `splash-m1` from paperniuk/splash):
   ```sh
   brew install jundot/omlx/omlx --with-grammar     # 0.8.6rc1 at the time of writing
   brew install incoai/tap/splash                   # 1.8.0
   brew services start jundot/omlx/omlx
   ```
   oMLX docs for the integration: `$(brew --repository)/Library/Taps/jundot/homebrew-omlx/docs/Splash.md`.
2. **Download** the GGUF and the draft (oMLX model downloader, "GGUF only" view, or
   `hf download unsloth/Qwen4-35B-A3B-GGUF --include "*UD-Q4_K_M*" --revision 3260a77d6f04ad2a5b227b1915b6a1d148140fad`
   into a model dir, plus `incoai/Qwen4-35B-A3B-DFlash2`). The vision projector is optional.
3. **oMLX Settings -> Integrations -> External engines** (`~/.omlx/settings.json`, `integrations`):

   | key | M4 Pro 48 GB (ours) | M5 Max 128 GB (start here, then measure) |
   |---|---|---|
   | `splash_path` | `/opt/homebrew/bin/splash` | same |
   | `splash_max_memory_gb` | 34 | ~90-100 (leave 20+ GB for macOS and apps) |
   | `splash_max_concurrent_requests` | 2 | 4, then 6 and 8 (see ramp test) |
   | `splash_kv_format` | `int8` | `int8` |
   | `splash_activations` | `bf16` | test `auto` vs `bf16` (bf16 pins attention to bf16 on M5+) |
   | `splash_ssd_cache_gb` | 32 | 64+ if the disk allows |
   | `splash_ane_prefill` | true | true |

   More memory budget = more KV pages = more concurrent long contexts and a bigger prefix cache.
4. **Model settings** for `Qwen4-35B-A3B-UD-Q4_K_M` (`~/.omlx/model_settings.json`):
   temperature 1.0, top_p 0.95, top_k 20, repetition_penalty 1.0 (vendor sampling),
   `chat_template_kwargs: {"reasoning_effort": "high"}` with `forced_ct_kwargs: ["reasoning_effort"]`,
   `enable_thinking: true`, `max_context_window: 131072`, `max_tokens: 131072`.
   MTP/DFlash/TurboQuant settings in oMLX do not apply to Splash models.
5. **Thinking control.** oMLX does not pass `--strict-thinking` or a thinking budget to Splash;
   we set them as environment variables of the oMLX launchd service
   (`~/Library/LaunchAgents/sh.brew.omlx.plist`, key `EnvironmentVariables`):
   `SPLASH_STRICT_THINKING=1`, `SPLASH_THINKING_TOKEN_BUDGET=8192`, then
   `launchctl bootout gui/$(id -u)/sh.brew.omlx` + `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/sh.brew.omlx.plist`
(label as installed by brew on our Mac; check with `PlistBuddy -c 'Print :Label'`).
   We verified the variables reach the Splash process environment; their effect was not measured
   in isolation. **`brew services restart` rewrites the plist and drops them** - re-add after every
   restart/upgrade.
6. **Load** the model once (first start hashes the weights once), check `/v1/models` and the
   dashboard's active-models card (it shows Splash prefill progress and per-lane tok/s).

## Client rules that matter

- **Thinking counts against `max_tokens`.** If the budget runs out inside the think block the
  reply is HTTP 200, `finish_reason: length`, empty content. Give agent calls `max_tokens` >= 12-16k.
- Requests beyond `splash_max_concurrent_requests` wait in Splash's queue; keep client in-flight
  at lanes or lanes + 1 and watch client timeouts (a queued request accrues wait time).
- German output: name the variety in the prompt (de-DE) and scan for language mixing; Qwen4
  occasionally drops English words ("Currently") into German sentences.

## Ramp test for a bigger Mac

Use the real workload (or a replay of it), not synthetic cold prompts. For lanes = 2, 4, 6, 8
(client in-flight = lanes + 1), 15-30 min each, record: requests and completion tokens per
10 min, median/p95 latency, Splash process footprint (`footprint <pid>`), memory pressure/swap,
GPU temperature. Stop increasing when throughput gains < 10 % or p95 latency approaches the client
timeout. Expect diminishing returns: prefills are serialized, so prefill-heavy (uncached) traffic
saturates early.

## Several Macs

Per-request balancing (weighted random, or least-connections) splits one agent session across
Macs; only the shared system prefix stays cached on each, the session-specific part is prefilled
cold again after every switch (~2x cost per call, estimated). Use session affinity with bounded
load instead, e.g. HAProxy `balance hdr(<session-header>)`, `hash-type consistent`,
`hash-balance-factor 125`, with the client sending a stable per-session header. One big Mac with
more lanes avoids the problem entirely.

## Prompt for Claude Code

> Set up Qwen4-35B-A3B on this Mac following `splash-over-omlx-setup-guide.md`: install oMLX
> (jundot/omlx, with grammar) and Splash (incoai/tap/splash), download unsloth/Qwen4-35B-A3B-GGUF
> UD-Q4_K_M at revision 3260a77d6f04ad2a5b227b1915b6a1d148140fad and incoai/Qwen4-35B-A3B-DFlash2,
> configure the Splash integration and model settings as in the guide's M5 Max column, set the
> two SPLASH_* variables in the oMLX launchd plist, and verify: model listed in /v1/models, a tool
> call round trip, a German (de-DE) answer without language mixing, an ~11k-token prompt with its
> TTFT and decode tok/s. Back up every config file before editing; ask before deleting anything.
> Then run the ramp test (lanes 2/4/6/8) and report the table.
