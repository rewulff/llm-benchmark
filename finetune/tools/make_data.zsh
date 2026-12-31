#!/bin/zsh
# Scenes, answers, records: make_data.zsh NAME SCENES COUNT [SEED]     writes ~/omlx-test-models/ft/data/NAME/{scenes,answered,train.jsonl,valid.jsonl}
# Side effects: loads the teacher in omlx (needs nearly all of the memory; nothing else may be loaded) and unloads it at the end. About 3 s a scene and 2 s an answer on an M4 Pro.
set -e; cd ${0:A:h}/.. ; export PYTHONDONTWRITEBYTECODE=1
P=$HOME/orca/workspaces/deck-eyes/m1-voice-loop/.venv/bin/python; D=~/omlx-test-models/ft/data/$1; T=Qwen4-35B-A3B-oQ4e-mtp
mkdir -p $D/scenes $D/answered
$P make_data.py scenes $D/scenes.jsonl --each $2 --seed ${4:-1} 2> $D/dropped.txt
split -l 40 $D/scenes.jsonl $D/scenes/part-                                  # each part brings its own list of installed games
for f in $D/scenes/part-*; do mv $f $f.jsonl; $P evaluate.py "${T}:low" $f.jsonl --ask change --any-size --keep-choices --choices-only --key-file ~/.config/omlx/.env --out $D/answered 2>&1 | grep "right =" || true; done
$P make_data.py records $D/answered/*.jsonl $D --count $3
python3 -B tools/unload.py $T
