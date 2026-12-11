#!/bin/sh
# Splash M1/M2 backport with unsloth Qwen4 UD-Q4_K_M (GGUF) + incoai DFlash2, settings for a headless
# agent node (from results/qwen4-32gb-m2pro-2026-12-11/splash-operations-research.md).
# Side effects: serves on 0.0.0.0:8010 (key required), loads ~24 GB, SSD cache in $TMPDIR.
# First start needs the Hub once (pinned revisions); later starts can add --offline.
export SPLASH_API_KEY="$(cat "$HOME/.config/splash-api-key")"
exec /opt/homebrew/bin/splash-m1 serve --model unsloth/Qwen4-35B-A3B-GGUF:UD-IQ4_XS \
  --revision 3260a77d6f04ad2a5b227b1915b6a1d148140fad \
  --draft-model incoai/Qwen4-35B-A3B-DFlash2 --draft-revision c5a9152602aa9af9165e518f1df3aa09688217fe \
  --host 0.0.0.0 --port 8010 --allowed-host 10.0.67.126 \
  --max-memory "${SPLASH_MAX_MEMORY:-26G}" --kv-format int8 \
  --max-concurrent-requests 1 --idle-release off \
  --strict-thinking --thinking-token-budget "${SPLASH_THINKING_BUDGET:-8192}" \
  --sampling-default temperature=1.0 --sampling-default top_p=0.95 --sampling-default top_k=20 \
  --language-only "$@"
