#!/bin/zsh
export OPENAI_BASE=http://100.81.229.227:8080/v1 OPENAI_KEY_FILE=$HOME/.config/bifrost-vk-deckotron-bench OPENAI_KEY_HEADER=x-bf-vk RUNS=2 DECIDE_FIRST=1
P=/Users/rwu/orca/workspaces/deck-eyes/m1-voice-loop; cd /tmp/blind/run12
for m in gemma-4-e2b-plain qwen35-2b-plain; do $P/.venv/bin/python bench/ladder.py $P/runtime/baseline local-llm/$m 2>&1 | tail -1 >> /tmp/blind/baseline.txt
python3 -c "import sys; sys.path.insert(0,'/tmp/blind'); from om import api; api('/v1/models/$m/unload',{})"; done
