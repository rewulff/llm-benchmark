# Splash operations research: Qwen4-35B-A3B as a headless agent inference node

Research date: 2026-12-11. Read-only desk research (web, docs, issues). Nothing was installed or run.
Versions covered: incoai/splash 1.8.0 (released 2026-12-09, latest in the release list on the research date),
paperniuk/splash 1.8.0-m1 (2026-12-09), oMLX main (PRs merged 2026-12-04 .. 2026-12-10).

Evidence labels:
- **[doc]** stated in official docs, release notes or a model card
- **[src/PR]** seen in a PR or issue thread (by the maintainer or a reporter; noted which)
- **[inf]** my inference, not verified

Note: docs were read via a summarising fetcher (pages of 100-133k chars). Flag names and defaults below were
consistent across multiple fetches, but exact wording was not captured verbatim. Verify against
`splash serve --help` on the actual binary before relying on any single default.

Main sources:
- S1 https://github.com/incoai/splash (README)
- S2 https://github.com/incoai/splash/blob/main/docs/server.md
- S3 https://github.com/incoai/splash/blob/main/docs/api.md
- S4 https://github.com/incoai/splash/blob/main/docs/models.md
- S5 https://github.com/incoai/splash/blob/main/docs/performance.md
- S6 https://github.com/incoai/splash/releases (1.7.0 .. 1.8.0)
- S7 https://github.com/incoai/splash/blob/main/SECURITY.md
- P1 https://github.com/paperniuk/splash (README), P2 https://github.com/paperniuk/splash/releases
- O1 https://github.com/jundot/omlx/blob/main/docs/Splash.md, O2 PR #5928, O3 PR #6100, O4 PR #6267
- Issues: incoai #1050, #326, #1155, #1127, #1142, #1057, #1117, #978/#1067 (titles only); paperniuk #128, #143, #114
- Model cards: Duckets/Qwen4-35B-A3B-Splash-4bit, incoai/Qwen4-35B-A3B-DFlash2, RadixArk/Qwen4-35B-A3B-Dflash2,
  RadixArk/Qwen4-35B-A3B-NVFP4, unsloth/Qwen4-35B-A3B-GGUF, dymoo/Qwen4-35B-A3B-GGUF, Xylolabs/Qwen4-35B-A3B-MLX-4bit
- Third party: https://mtplx.com/quality (vendor KL audit), https://dariomader.io/post/run-qwen4-35b-locally-on-apple-silicon (launchd guide)

---

## 1. `splash serve` flag reference (1.8.x) [doc S2 unless noted]

Size values: K/M/G binary units (`28G` = 28 GiB). Durations: s/m/h. Context: K = 1024 tokens, M = 1,000,000.

### Model / loading
| Flag | Default | Meaning |
|---|---|---|
| `--model` | required | Upstream repo (`OWNER/REPO` or `OWNER/REPO:VARIANT` for GGUF); with `--model-dir` only the API name |
| `--model-dir` | none | Local GGUF file / split part / MLX or GGUF directory. No Hub request during preparation [doc S4] |
| `--mmproj` | none | Local vision projector for GGUF (requires `--model-dir`, incompatible with `--language-only`) |
| `--revision` | default branch | Pin target (40-hex commit never moves) |
| `--draft-model` / `--draft-revision` | family DFlash2 draft | Draft repo/dir and revision. `--draft-revision` added 1.7.4 (fix for #868: `--revision` did not pin the draft) |
| `--language-only` | off | Skip vision tower; image/PDF requests rejected |
| `--offline` | off | Sets `HF_HUB_OFFLINE=1` before anything else; starts installed model without the Hub probe |
| `--weights` | `original` (since 1.7.4) | `auto` stores 16-bit projections as Q8_0 to save memory |
| `--chat-template-file` | model's | Custom Jinja template |
| `--loop-adapter` | none | Looped Qwen4 adapter (Qwen4-35B-A3B only, 1.7.7+) |
| `--served-model-name` | none | Extra accepted model name (repeatable) |
| `--announce-served-name` | off | Report first served name in responses |

### Network / auth
| Flag | Default | Meaning |
|---|---|---|
| `--port` | `SPLASH_PORT` or 8000 | HTTP port |
| `--host` | 127.0.0.1 | Bind address, or `unix:PATH` |
| `--allowed-host` | none | Extra accepted Host header names (repeatable); unknown Host -> 403 |
| `--allowed-origin` | none | CORS origins; `'*'` only with an API key |
| `--api-key` | `SPLASH_API_KEY` or none | Required key for most routes; client sends `Authorization: Bearer KEY` or `x-api-key: KEY` |
| `--no-webui` | off | Disable chat page |
| `--max-request-size` | 128M | Largest request body (413 above) |
| `--max-image-pixels` | 4194304 | |

Precedence: CLI flag overrides env var [doc S2, stated for reasoning env vars; inf: same for the rest].
SECURITY.md recommends env var or flag; passing via env keeps the key off argv [inf; oMLX does exactly that, O1].
`/health` and `/ready` are public; `/status` and `/metrics` require the key when set [doc S2].

### Memory
| Flag | Default | Meaning |
|---|---|---|
| `--max-memory` | auto | Ceiling on Metal allocations. Auto = GPU recommended working set minus a margin, never > 90 % of RAM; 1.7.1+ leaves 10 % of RAM unwired. Splash grows into free memory only without macOS memory pressure; reserve 7 % of RAM (2-7 GiB) + 1 GiB margin [doc S2/S5/S6] |
| `--max-context` | auto | Context limit. Qwen4 native 1,048,576 (no YaRN needed). Startup shortens / refuses with a memory breakdown if it cannot fit |
| `--expert-memory` | auto | Routed-expert store. auto: floor = every slot if KV can spill, else 85 %, then grows/shrinks with demand. Fixed size = exact; below total -> experts stream from SSD. `off` = load all experts [doc S2] |
| `--ple-memory` | auto | Row cache for the streamed PLE / n-gram table (Qwen4, Flash-Next). auto reserves rows for a 128K prompt (~237 MiB for IQ4_NL). Each extra GiB = 11-23 % faster decode on a 24 GB Mac. `off` loads whole table (~11 GB) with the weights |
| `--ple-file-cache` | off | (1.8.0) let streamed MLX scales/biases go through the macOS file cache when pressure is normal |
| `--sparse-kv-memory` | auto (its floor) | Hot block cache for KV spilled to SSD (Qwen4, Flash-Next). Floor 585 MiB per decoding request; hot cache up to 1,755 MiB, released first under pressure |
| `--idle-release` | 10m | Free weights + prefix cache after idle; `off` disables. `POST /v1/memory/release` frees on demand. Process stays resident (~2.7 GB after release, #1117) |
| `--allow-idle-sleep` | off | By default Splash prevents idle sleep while requests run (like `caffeinate -i`) |

### KV / state / precision
| Flag | Default | Meaning |
|---|---|---|
| `--kv-format` | `int8` | `int8` (1,040 B/token in full-attention layers), `bf16` (~2x), `nvfp4` (576 B/token, ~1.7x context; Qwen4-35B-A3B only; 1.8.0+, also 1.8.0-m1) |
| `--state-format` | `fp32` | Recurrent state; `bf16` halves it |
| `--cached-states` | `int8` | Cached states; `exact` = running format, more memory |
| `--activations` | `auto` (`bf16` for Qwen4-35B-A3B and Inkling-2) | Int8 activation rounding only matters on M5+; irrelevant on M2/M4 [doc S2, S6 1.7.1] |
| `--verify-rows` | `auto` | Rows verified per decode cycle; auto caps a step's expert loads at 32 rows. `all` = reproducible greedy/seeded output, more GPU work and heat |
| `--disable-ane` / `--recalibrate-ane` | off | GPU-only prefill / recalibrate ANE split at this start |

### Caches
| Flag | Default | Meaning |
|---|---|---|
| `--max-cache-disk` | auto | SSD cache quota (spilled KV + cached copies). auto = 1/4 of free space beyond a 10 GiB floor (5 % on volumes < 200 GiB), capped 32 GiB. `0` disables (on 32 GB Macs this also makes experts load with their layers instead of streaming, paperniuk #128) |
| `--max-cache-disk-writes` | 0 = unlimited | Daily SSD write budget; when spent, spilling requests may get 503 `kv_write_budget` + Retry-After |
| `--cache-history-spacing` | 8K (min 4K) | Spacing of restore points for earlier turns (1.7.5+) |
| `--persistent-cache` | off | Keep SSD cache across restarts in `--cache-dir` |
| `--cache-dir` | `~/Library/Caches/Splash/prefix-cache` | Persistent cache; namespaces unused 14 days are pruned at start |

### Concurrency / admission
| Flag | Default | Meaning |
|---|---|---|
| `--max-concurrent-requests` | 4 (range 1-8) | Lanes run at once (1.7.1+). Each lane holds one request start to end |
| `--queue-size` | 32 | Admitted requests (running + waiting); excess -> 503 + `Retry-After` |
| `--decode-share` | 0.5 | Decode time owed per unit of prefill while others generate |
| `--request-timeout` | none | Max request duration; per-request `timeout` can only shorten; expiry -> 504 `request_timeout` |
| `--shutdown-timeout` | 5 s (max 15) | Drain on first SIGINT/SIGTERM; second signal stops immediately |

If memory cannot hold one request at the served context plus the other lanes' states, extra requests wait even with a free lane (`/status` -> `memory_plan.budget.concurrent_requests`). `capacity_exhausted` only when a request runs alone and nothing can be released [doc S2].

### Reasoning / sampling
| Flag | Env | Default | Meaning |
|---|---|---|---|
| `--reasoning-effort` | `SPLASH_REASONING_EFFORT` | per request | Force effort on every request; `none`/`off` disables thinking. Mutually exclusive with next |
| `--default-reasoning-effort` | `SPLASH_DEFAULT_REASONING_EFFORT` | template default (Qwen4: `high`) | Effort when request sets none |
| `--thinking-token-budget` | `SPLASH_THINKING_TOKEN_BUDGET` | none | Thinking cap for requests without own budget |
| `--thinking-end-text` | `SPLASH_THINKING_END_TEXT` | template's close | Text injected when budget runs out |
| `--strict-thinking` | `SPLASH_STRICT_THINKING` | off | (1.7.8+) no EOS/stop token may end output while thinking is open (fixes Qwen4 `<|endoftext|>` inside think, #978) |
| `--sampling-default NAME=VALUE` | - | model's published generation config, neutral for the rest | Repeatable. Docs show one pair per flag; issue #1050 shows `--sampling-default temperature=1.0 top_p=0.95 top_k=20 min_p=0` (several pairs after one flag) - unclear which form is accepted [ambiguity] |

### Env vars [doc S2/S4]
`SPLASH_PORT`, `SPLASH_API_KEY`, `SPLASH_REASONING_EFFORT`, `SPLASH_DEFAULT_REASONING_EFFORT`, `SPLASH_THINKING_TOKEN_BUDGET`,
`SPLASH_THINKING_END_TEXT`, `SPLASH_STRICT_THINKING`, `SPLASH_CRASH_TRACE=1` (crash traces to `~/Library/Logs/Splash/crash`, may contain conversation data),
`SPLASH_DATA_DIR` (relocates `models/` + key; 1.7.5+), `HF_TOKEN`, `HF_HOME`/`HF_HUB_CACHE`, `HF_HUB_OFFLINE`.
Backport only: `SPLASH_M1_KEEP`, `SPLASH_M1_VERSION`, `SPLASH_M1_HOME` (installer) [P2, paperniuk #143].
No env equivalents were found for memory flags [not found, not proven absent].

### Endpoints [doc S2/S3]
`/` web UI; `/health` (liveness), `/ready` (503 until engine ready) - public; `/status` (JSON: admission, `memory_plan`, `streamed_table`,
`streamed_experts`, `disk` incl. `written_last_day_bytes`, `kv_spill`, `reasoning_effort_aliases`), `/metrics` (Prometheus) - key required;
`/v1/models[/{id}]` (`max_model_len`, `context_length`); `POST /v1/memory/release`; `/v1/chat/completions`, `/v1/completions`, `/v1/responses` (+GET/DELETE stored),
Anthropic `/v1/messages` + count_tokens; `/tokenize`, `/apply-template`.

Exit/restart: failed engine restarts immediately; repeated failures within 60 s back off 5 s doubling to 60 s; six consecutive failures -> server exits with status 69 (usable for launchd KeepAlive) [doc S2].

---

## 2. Quants for Qwen4-35B-A3B in Splash

### Formats Splash accepts [doc S1/S4]
MLX affine 2/3/4/5/6/8-bit, MXFP4, MXFP8, NVFP4 (incl. mixed precision); GGUF Unsloth 1-8-bit + UD mixed, NVFP4; NVIDIA/RadixArk/Unsloth NVFP4 checkpoints.
Qwen4 support since 1.7.6. GGUFs with mostly-unquantized weights are refused. MLX checkpoints need `tokenizer.json` (oQ4e-mtp was refused for that, #1142/#1131).
oMLX additionally refuses prebuilt `incoai/*-Splash` packages (O1).

### Checkpoints and sizes
| Checkpoint | Size | Notes | Source |
|---|---|---|---|
| unsloth GGUF UD-IQ3_XXS | 28.7 GB | | HF card |
| unsloth GGUF UD-Q3_K_XL | 30.9 GB | | HF card |
| unsloth GGUF UD-IQ4_XS | 32 GB (download incl. PLE) | 32 GB M1 Pro: 32-35 tok/s (1.7.6-m1), 42 tok/s after 1.7.7-m1.1 fix | HF card, P2, #128 |
| unsloth GGUF UD-IQ4_NL | 33.1 GB | | HF card |
| unsloth GGUF UD-Q4_K_M | 35.2 GB (docs: ~37 GB incl. PLE 11.5 GB, mmproj, draft) | maintainers' recommended build; "runs in about 27 GB" with PLE on SSD (P2 1.7.6-m1) | HF card, S2, S5 |
| unsloth GGUF UD-Q4_K_XL | 36.2 GB | | HF card |
| ISTA-DASLab GSQ-RCO GGUF | PLE table BF16 40.96 GB or Q8_0 21.76 GB | 1.8.0 now prefers BF16 n-gram table for split GGUFs (`-ngram-Q8_0` keeps Q8) | S4, S6 |
| mlx-community/Qwen4-35B-A3B-4bit | n/a | uniform 4-bit incl. attention/router/shared experts -> reasoning loops (#1050) | #1050 |
| unsloth/Qwen4-35B-A3B-MLX-4bit | ~33 GB download | mixed precision; Splash support requested in #1164 (open) but a guide runs it on 1.7.6+ | HF, #1164, dariomader |
| Xylolabs MLX 3/4/6/8-bit | 27.8 / 34.8 / 46.2 / 59.4 GB | text-only | HF card |
| Duckets/Qwen4-35B-A3B-Splash-4bit (ours) | 30.4 GB, 4.346 bpw | MXFP4, routers/gates 8-bit affine; attention/shared experts/PLE quant not stated; no MTP; Splash >= 1.7.6 | HF card |
| RadixArk/Qwen4-35B-A3B-NVFP4 | 46.9 GB | NVFP4 routed experts only, PLE FP8 (~20.5 GB, loads as ~41 GB bf16 rows, streamed), rest BF16 | HF card, S4 |

### Measured quality (different references - do not compare across tables)
- dymoo, llama-perplexity KLD vs BF16, wikitext-2, c4096 [HF dymoo]: UD-Q4_K_M 0.0348 (top-1 92.6 %), UD-IQ4_XS 0.0476 (91.4 %), UD-IQ3_S 0.0572 (89.9 %), **SG-MXFP4 0.0715 (89.2 %) at 4.68 bpw** - MXFP4 roughly 2x the KLD of Q4_K at similar size.
- mtplx.com (vendor audit, M5 Max, Splash 1.7.7, 2026-12-06..09): Splash + UD-IQ4_NL (21.6 GB weights) KL 0.034-0.037, top-1 93.6-94.1 % on coding/long traces; 0.0166 / 96.8 % on multi-turn chats. Comparable to MTPLX "Optimized Speed" and better than mlx-serve oQ4e-mtp.
- Xylolabs MLX vs BF16 (mlx-lm): 8-bit 0.027, 6-bit 0.030, 4-bit 0.054, 3-bit 0.116. Search snippet also reports mlx-community 4bit ~0.398 (not verified on the card).
- Unsloth (via search snippet, not verified on card): plain `mlx_lm.convert -q 4-bit` ~8x higher KL than their mixed MLX 4-bit (0.336 vs 0.043).
- **Duckets MXFP4: no KL/PPL published.** Only a math battery and a vision probe.
- Splash vs llama.cpp same file UD-Q4_K_M (Qwen3.6/3.8, not Qwen4): 97.8-99.5 % top-token agreement [S5].
- Activations: int8 activation path moved Qwen4 tokens most (median KL 0.0077) -> Splash keeps BF16 activations for Qwen4 [search snippet of Splash notes].

**Does MXFP4 lose vs affine 4-bit / UD-Q4_K_M?** [inf from the above] Yes, measurably vs UD-Q4_K_M on GGUF (dymoo SG-MXFP4 0.072 vs UD-Q4_K_M 0.035). No direct number for the Duckets MLX MXFP4 package. Since Duckets quantizes most layers uniformly to 4-bit (only routers/gates 8-bit) it is closer to the uniform-4-bit MLX checkpoints that maintainers blame for the reasoning loop (#1050) than to UD-Q4_K_M, which keeps attention/router/shared experts at 8-bit. The Duckets card itself documents the loop.

### Fit on a 32 GB Mac [mostly reports]
- Qwen4 runs on 24 GB+ by streaming experts and PLE from SSD (docs: UD-Q4_K_M loaded and passed all checks under a 24 GB budget on M5 Max; not measured on a real 24 GB Mac) [S5].
- 32 GB reports: UD-IQ4_XS on 32 GB M1 Pro/M1 Max (32-42 tok/s after fixes; auto memory budget 25.7 GB hard, #1155); UD-Q6_K at `--max-memory 24G` (#128).
- 24 GB M5 reports (#1057, 1.7.7, 128K, int8): UD-IQ2_M 68.7 tok/s mean (74 % experts resident), UD-Q3_K_XL 51.6, UD-Q4_K_XL 42.0 (41 % resident). GSQ-RCO-IQ3_XXS ~60 tok/s, recommended by the reporter for long agentic tasks.
- Our measured Duckets numbers (50 tok/s short, 35 at 88k, 16.3 GB experts resident, PLE 10.4 GB on SSD) are in line with these reports.

### MTP vs DFlash2
- **No MTP path in Splash.** GGUF MTP heads (`mtp-*.gguf`) are never targets; Model Optimizer MTP modules are not read [doc S4]. Third-party test: DFlash2 is the only decode path, and Splash exposes no acceptance metric (simbiclaw/ds4#2) [3rd party].
- Drafts: `incoai/Qwen4-35B-A3B-DFlash2` (0.4B, BF16, ~0.79 GB fetch, fine-tune of RadixArk's on long-context data) is the family default from 1.8.0; `RadixArk/Qwen4-35B-A3B-Dflash2` was default 1.7.6-1.7.8 and now stands in only if the incoai draft is missing from the cache [doc S4, P2].
- RadixArk draft acceptance (SGLang, block 8, thinking on): pooled AL 4.35 (T=1.0) / 4.66 greedy; GSM8K 5.5, HumanEval 4.5, MT-Bench 2.8; SPEED-Bench coding 3.91. **Draft has a 2,048-token sliding window** - limits acceptance at long context.
- incoai draft card gives no acceptance numbers; no direct incoai vs RadixArk comparison published. Looped-model test: RadixArk 54 % vs 47 % (S4) - not applicable to base model.
- In Splash practice: M5 Max 2.5-3.6 tokens/cycle (median 2.9) (dariomader); M5 Pro 48 GB coding 4.01 tokens/cycle (#1142). Our 2.3-2.7 at long context is at the low end; plausible given the 2K draft window [inf].

---

## 3. API behaviour for agents [doc S3 unless noted]

- APIs: OpenAI Chat Completions, Completions, Responses; Anthropic Messages (+ token counting). `model` must match served ID/alias else 404; Chat/Completions/Responses fall back to the served model if omitted.
- **Tools**: `tools`, `tool_choice`, `parallel_tool_calls` (Chat + Responses). A grammar constrains output when `tool_choice` is `required` or names a tool, when parallel calls are disabled, when a tool is `strict`, when a response format is set, or when `tool_choice` is `none`. **Tool-call arguments are not validated against the schema.** Unknown tool calls no longer break the agent (1.7.5); tool calls match declared tools (1.7.3); deeply-referenced schemas fixed (1.7.8). Hosted OpenAI tools (web_search etc.) -> 400. Responses supports custom/freeform tools.
- **Structured output**: Chat `response_format`, Responses `text.format`, Messages `output_config.format`. Chat/Responses default **non-strict** (enforce what it can, log the rest); `strict: true` rejects unsupported schema keywords with 400. Messages always strict. Interaction with thinking: docs do not describe explicitly; grammar is applied to the answer [inf: thinking stays free, then the grammar constrains content - not verified].
- **Reasoning**: `reasoning_effort` (Chat) / `reasoning.effort` (Responses) accept none, minimal, low, medium, high, xhigh, max (`off` = none). **Qwen4 template only knows xhigh, high, low, off**: medium->high, max->xhigh, minimal->low, none->off. Default `high` [doc S2]. (#1067 "medium silently served as high" closed as documented alias.) Messages: `thinking` enabled/adaptive/disabled with `budget_tokens >= 1024`, `output_config.effort`. Per-request `thinking_token_budget` exists.
- **Reasoning field**: Chat returns `reasoning_content` (message and stream deltas); Responses `reasoning` items; Messages `thinking` blocks. (oMLX re-wraps into `<think>` tags for its own parser.)
- **Sampling fields honoured**: temperature [0,2], top_p (0,1], top_k (int, 0 or -1 = off), min_p [0,1], presence_penalty / frequency_penalty [-2,2], repetition_penalty > 0, seed (64-bit; random if omitted/-1). Out of range -> 400. Non-empty `logit_bias` -> 400. Defaults = model's generation config (Qwen4: temperature 1.0, top_p 0.95, top_k 20 per Unsloth/RadixArk/Duckets cards), neutral for the rest.
- **Stops / limits**: `stop` string or up to 4 strings (each <= 16,384 chars); `max_tokens`, `max_completion_tokens`, `max_output_tokens` all accepted, clipped to remaining context; `ignore_eos`.
- **Streaming**: SSE; `stream_options.include_usage`; `return_progress` reports prompt progress; while waiting for memory, streaming requests get a keepalive every 2 s, non-streaming get nothing until done [S5].
- **Usage**: Chat `prompt_tokens_details.cached_tokens`, `completion_tokens_details.reasoning_tokens`, plus a `timings` object; Responses `input/output_tokens_details`; Messages `cache_read_input_tokens`.
- **Priority**: per-request `priority` foreground / normal (default) / background; higher can suspend lower when memory or lanes run short.
- **Errors (OpenAI shape `{"error":{message,type,code}}`)**: 400 invalid_request_error / context_length_exceeded / request_quarantined (1 h); 401 authentication_error; 403 unknown Host; 404 model_not_found; 413 request_too_large; 500 engine_failed; 503 engine_recovering, server_shutdown, frontend_overloaded (queue full, with Retry-After), resource_timeout, kv_write_budget; 504 request_timeout. Also `kv_unreadable` (retryable), `model_context_window_exceeded`, `capacity_exhausted`.
- **Memory short**: request **waits**; without a `timeout` it fails after **30 s with 503 `resource_timeout`** [S5]. Qwen4 KV can instead spill to SSD.
- After an engine restart in-flight requests are retried (`Retry` log line, new ID) [S2].

---

## 4. Known issues

1. **Qwen4 reasoning repetition loop** - incoai #1050 (open, Backlog, 2026-12-07): `mlx-community/Qwen4-35B-A3B-4bit` loops in reasoning in long/multi-turn sessions (7/8 runs) while UD-Q4_K_M did not (0/6); maintainer (jianc99) over 108 runs: MLX hit 16K cap 72x vs GGUF 49x, loops only on MLX (7 vs 0). Cause per maintainer: uniform 4-bit incl. attention, router, shared experts; UD keeps those at 8-bit. bf16 KV, exact states, `--verify-rows all`, draft: no effect. 1.8.0 did not fix it. **Maintainer workaround: switch to `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M`.** Thinking budget cuts loops short but does not prevent them. Duckets card (2026-12-09) lists the same loop for the MXFP4 package; mitigations: `--thinking-token-budget` + `--thinking-end-text`, presence_penalty 1.0-1.5, avoid temperature 0, `max_tokens` 16-20k per turn; says GGUF with MTP does not show the loop.
   incoai #326 (Qwen3.8, closed not planned 2026-12-07): maintainer reproduced loops on llama.cpp too -> model behaviour; advice: UD GGUF, presence_penalty 1.0-1.5 (high values can mix languages), thinking budget, don't let clients send temperature 0.
   paperniuk #143 (open): loops at effort high after 1.7.8-m1; reporter: xhigh avoided it; 1.8.0-m1 fixes a block-indexer race (#145) that made Qwen4 outputs nondeterministic.
   incoai #1127 (open): with `--kv-format nvfp4` at 150-426K context the model re-derives settled decisions in loops; switching to int8 stopped it (n=1, M5 Ultra, UD-Q6_K_XL).
2. **Mid-thought stop** - Qwen4 can emit `<|endoftext|>` inside open thinking -> `finish_reason: stop`, empty content, no tool call (#978, #1057: 2/2 long agent turns with UD-Q4_K_XL). Fix: `--strict-thinking` (1.7.8+, opt-in).
3. **32 GB memory**:
   - paperniuk #128 (fixed in 1.7.7-m1.1, M1/M2 only): streamed experts with one ~15 GB floor chunk + residency heartbeat -> some starts decode ~20x slower (1.8-3.4 tok/s). `--max-memory` 20-23G gave random stalls pre-fix; 16-19G slower but stable. Workarounds then: `--max-context 256K --language-only` (all experts resident) or `--max-cache-disk 0`.
   - incoai #1155 (open, 2026-12-10, 32 GB M1 Pro on 1.8.0-m1, UD-IQ4_XS, nvfp4 KV, 256K): 69 % of reply-end state saves refused for host memory pressure -> next turn recomputes up to a full reply (~5 s per 2,000-token reply). No maintainer fix yet. Directly relevant to agent prefix reuse on 32 GB.
   - paperniuk #63 (open): `--expert-memory auto` never reaches Ready / decode degrades over ~24 h on M1 Max 64 GB.
   - paperniuk README: "Macs under 64 GB are covered by kernel tests but were not run end to end on this release"; MoE expert kernels not tuned for M1/M2.
4. **Determinism**: greedy output not repeatable for Qwen4 GGUF even with `--verify-rows all --cached-states exact` (#1141 closed), differs from llama.cpp (#1138 open). Temperature 0 on M2 Max: 59/85 byte-identical (paperniuk #114).
5. **Cache-hit decay**: #1073 (closed 12-09) cache hit falls 80 % -> 57-75 % as the server ages.
6. **Backport installer**: first 1.8.0-m1 `install-m1.sh` deleted older/non-release folders (#147, replaced).
7. **Tool calls**: no open Qwen4-specific tool-call bug found; earlier fixes in 1.7.3/1.7.5/1.7.8 (other models: #899 grammar lost with large MCP toolsets, #862 malformed tags in long sessions - both closed).
8. **Crash behaviour**: engine auto-restart with backoff, in-flight requests retried, exit 69 after 6 consecutive failures [doc S2].

---

## 5. Operations

- **Service**: no `splash service` command and no official launchd plist [doc search negative; #1117 open requests launchd socket activation + `--idle-exit`]. Community launchd guide (dariomader.io, Splash 1.7.6+): `~/Library/LaunchAgents/sh.splash.serve.plist`, `ProgramArguments` = `/opt/homebrew/bin/splash serve ...`, `RunAtLoad`+`KeepAlive` true, **`ProcessType Interactive`** (else launchd throttles CPU/IO), PATH env, stdout/stderr to `~/Library/Logs/splash-serve.log`; `launchctl bootstrap gui/$(id -u) ...` then `launchctl kickstart -k ...`. Community Homebrew tap (kylerjensen, fork at 1.3.2) used a wrapper reading `~/.config/splash/service-args` and `api-key` into `SPLASH_API_KEY`. `KeepAlive` pairs with exit status 69 [inf].
- **Logs**: stdout/stderr only (Started/Done/Cancelled/Error/Retry lines with request ID, cached tokens, reuse outcome, effort; startup memory-plan line; `Expert store gave back/took back`). Crash traces only with `SPLASH_CRASH_TRACE=1` -> `~/Library/Logs/Splash/crash`.
- **Data/caches**: models in HF cache `~/.cache/huggingface/hub` (`HF_HOME`/`HF_HUB_CACHE`); Splash data `~/Library/Application Support/Splash` (`models/` = linked install records, `runtime/` = serve records with PID/port/phase, `thinking.key`); `SPLASH_DATA_DIR` relocates models/ + key. SSD session cache: `$TMPDIR/splash-cache-*`, files unlinked at creation (invisible in `ls`, space returned on exit even after crash), auto <= 32 GiB. Persistent cache `~/Library/Caches/Splash/prefix-cache/<namespace>/`. Old 1.1 `~/Library/Caches/Splash/weights` is unused and deletable.
- **Updating/pinning**: official `brew upgrade splash` keeps models; stop the server first; first start after an update compiles GPU programs (a couple of minutes); persistent cache may start cold once. Brew version pin: `brew pin splash` [inf, standard brew]. Model: every online start makes one Hub request (<= 5 s) for the target commit and one for the draft; new commits are installed (1.8.0 downloads deltas, e.g. 0.61 GB instead of 23.66 GB). Pin with `--revision <40-hex>` + `--draft-revision <commit>`, or `--offline`. Backport: `curl .../releases/download/<version>/install-m1.sh | sh` installs side by side; `SPLASH_M1_KEEP=N` to prune; `splash-m1` switches to newest.
- **Outbound network**: Hugging Face Hub (startup commit checks, downloads, loop adapter fetch). No telemetry/analytics mentioned in README, docs or SECURITY.md; I found no evidence of a phone-home, but also did not audit the source [not verified]. `--offline` sets `HF_HUB_OFFLINE=1` for launcher, installer, catalog refresh and server. Desktop app always starts `--offline` and checks updates via its menu.
- **Uninstall**: official `brew uninstall splash` [inf]; then remove `~/Library/Application Support/Splash`, `~/Library/Caches/Splash`, HF cache entries. Backport: `curl -fsSL https://github.com/paperniuk/splash/releases/latest/download/uninstall-m1.sh | sh` (add `-s -- --data` to remove chats/caches).
- **Requirements**: official = M3+ and macOS 26.4+ (M4 Pro OK); backport = M1/M2, macOS 26.4+.

### oMLX integration (O1-O4)
- oMLX "external engine": starts `splash serve` as a subprocess on a free loopback port with a random API key via environment, `--offline`, `--idle-release off` (oMLX unloads itself). Launcher lookup PATH, /opt/homebrew/bin, /usr/local/bin, ~/.local/bin or manual path; **prefers `splash-m1` on M1/M2**, official elsewhere.
- Models are exposed via a symlinked HF-style cache `<base>/splash/hub`; requests proxied to Splash's Chat/Responses/Messages/Completions; reasoning re-wrapped into `<think>`; tool calls structured; `response_format` enforced by Splash.
- Settings mapped: max context, `--max-memory` (empty = sized for full context window), `--kv-format` (int8/bf16, nvfp4 since #6267 for Qwen4 + launcher >= 1.8.0), `--activations`, SSD cache (`--max-cache-disk` + `--persistent-cache`), `--disable-ane`, `--max-concurrent-requests`, draft, `splash_sparse_kv_memory_gb` -> `--sparse-kv-memory <bytes>` (#6100, Splash >= 1.4.0; untested in real runs; unclear whether it counts inside `--max-memory`).
- Requirements/limits: Qwen4 family from Splash 1.7.6 (#5928, tested on M4 Max 128 GB only); MLX checkpoints need `tokenizer.json`; prebuilt `incoai/*-Splash` packages refused; memory sizing did not subtract the ~11 GB streamed PLE (overestimates on small Macs, follow-up #6069); oMLX's MTP/DFlash/TurboQuant/ANE settings do not apply to Splash; `/v1/completions` bypasses thinking budget; each Splash model has its own SSD cache limit.

---

## 6. Recommended settings (maintainers / community)

- **Maintainers**: no per-RAM-size recommendation table exists in docs. Desktop app recommends `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M` from 24 GB up. For loops: switch MLX 4-bit -> UD-Q4_K_M (#1050). `--strict-thinking` is opt-in.
- **48 GB (#1142, M5 Pro 48 GB, 1.8.0, UD-Q4_K_M)**: **defaults are fastest**; experts fully resident (19.2 GB), PLE streamed (199 MiB rows), 1M context; `--ple-memory off` costs 9 % and context; `--weights auto`/`--activations auto` no gain; nvfp4 KV only when memory tight (-2-3 % prefill, 0.58x KV). Agent run: 86.6 % of prompt tokens from cache. (M4 Pro has lower bandwidth than M5 Pro; absolute numbers will be lower [inf].)
- **32 GB**: backport >= 1.7.7-m1.1 mandatory (#128 fix); UD-IQ4_XS is the reported working quant; avoid forcing `--max-memory` near the limit; #1155 shows host-pressure refusals of state saves at auto budget - keep other apps' memory low [inf]. Splash on 32 GB M2 Max for Qwen3.6 was run with `--language-only --max-context 32K --no-webui` (#114).
- **24 GB**: UD-IQ2_M fastest, GSQ-RCO-IQ3_XXS for long agentic work, `--max-context 131072`, nvfp4 makes 256K practical (#1057, #1142 comment).
- **Agentic, 10-90k prompts, prefix reuse**: state at reply end is cached since 1.7.7 (follow-up tool turns reuse it); `--cache-history-spacing` default 8K; `--persistent-cache` to survive restarts; `--idle-release off` for an always-on node; `--max-concurrent-requests` low on small Macs since each lane needs state memory [inf]; `--strict-thinking`; `--thinking-token-budget` (#1050 user: 20480) plus client `max_tokens` cap; presence_penalty 1.0-1.5 if loops; never temperature 0 with thinking.

---

## Recommended start commands

Legend: **V** = flag/value verified in docs/release notes; **A** = assumed/derived, needs check against `--help` on the box; values marked (choice) are tuning choices, not maintainer recommendations.

**The blocks below are annotated and NOT copy-paste runnable** (a comment after a trailing backslash breaks line continuation). Strip the `# ...` annotations before use.

### (a) 32 GB MacBook Pro M2 Pro, `splash-m1` 1.8.0-m1

```sh
# key via env, not argv
export SPLASH_API_KEY="$(cat ~/.config/splash/api-key)"          # V (env name) ; A (file path, our convention)
splash-m1 serve \
  --model unsloth/Qwen4-35B-A3B-GGUF:UD-IQ4_XS \                # V format; quant = community-reported for 32 GB (choice). Current Duckets MXFP4 also works but is loop-prone (#1050 / Duckets card)
  --draft-model incoai/Qwen4-35B-A3B-DFlash2 \                   # V (default anyway in 1.8.0; explicit for clarity)
  --language-only \                                              # V (frees memory for experts, #1057/#128)
  --host 0.0.0.0 --port 8000 \                                   # V (LAN only with API key)
  --allowed-host <node-dns-name> \                               # V flag; A whether needed for your Host header (403 otherwise)
  --no-webui \                                                   # V
  --max-context 128K \                                           # V flag; value (choice)
  --kv-format int8 \                                             # V default; nvfp4 V-available on 1.8.0-m1 but see #1127
  --max-concurrent-requests 2 \                                  # V flag (default 4); value (choice) for 32 GB
  --idle-release off \                                           # V
  --persistent-cache \                                           # V (keeps prefix cache across restarts)
  --strict-thinking \                                            # V (1.7.8+)
  --thinking-token-budget 16384 \                                # V flag; value (choice; #1050 used 20480)
  --sampling-default presence_penalty=1.0 \                      # V flag; A whether presence_penalty is accepted as NAME here
  --offline                                                      # V (after first install; pin with --revision/--draft-revision otherwise)
# --max-memory: leave auto (V). Our 28G exceeds the auto budget other 32 GB users saw (25.7 GB, #1155) - A.
```

### (b) 48 GB MacBook Pro M4 Pro, official Splash 1.8.x (brew incoai/tap/splash)

```sh
export SPLASH_API_KEY="$(cat ~/.config/splash/api-key)"          # V env ; A path
splash serve \
  --model unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M \                 # V maintainer-recommended build
  --host 0.0.0.0 --port 8000 --no-webui \                        # V
  --max-context 256K \                                           # V flag; value (choice) - defaults allow 1M
  --max-concurrent-requests 4 \                                  # V default
  --idle-release off --persistent-cache \                        # V
  --strict-thinking \                                            # V
  --thinking-token-budget 20480 \                                # V flag; value (choice)
  --offline                                                      # V
# leave --max-memory, --expert-memory, --ple-memory, --kv-format, --weights, --activations, --verify-rows at defaults (V, #1142 sweep on 48 GB M5 Pro)
```
For launchd: wrap in a LaunchAgent with `KeepAlive`, `RunAtLoad`, `ProcessType=Interactive`, log redirect (community guide, A for our setup). Requires logged-in GUI session for `gui/$(id -u)` domain [inf].

---

## Open questions

1. Exact `--sampling-default` syntax: one NAME=VALUE per flag (docs) vs several after one flag (#1050)? Does it accept `presence_penalty`?
2. Duckets MXFP4 KL vs BF16 is unpublished; is the loop rate of Duckets as high as mlx-community 4-bit? (We could A/B against UD-IQ4_XS / UD-Q4_K_M on our agent traces.)
3. Is `--strict-thinking` safe with `response_format`/tool grammars, and does the thinking budget apply to tool-call turns? Not documented.
4. Interaction of `--thinking-token-budget` with grammar-constrained output (json_schema) on Qwen4 - undocumented.
5. Does `--sparse-kv-memory` count inside `--max-memory`? (oMLX #6100 says untested.)
6. #1155 (reply-state saves refused on 32 GB) - no fix yet; does `--cached-states`/lower `--max-context`/fewer lanes reduce it? Untested.
7. nvfp4 KV loop report (#1127) is n=1; int8 recommended for long agent sessions until clarified.
8. No source audit for telemetry; docs do not mention any. Confirm with a network monitor under `--offline` if it matters.
9. M4 Pro (official) has no Qwen4 measurements in sources; M5 Pro 48 GB is the closest (#1142).
10. Whether `/status` and `/metrics` need the key when `--api-key` is set is documented (yes); whether `/v1/models` needs it - unclear ("most routes").
