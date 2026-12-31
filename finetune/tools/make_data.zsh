#!/bin/zsh
# Scenes, answers, records: make_data.zsh NAME SCENES COUNT [SEED]     writes ~/omlx-test-models/ft/data/NAME/{scenes,answered,train.jsonl,valid.jsonl}
# The teacher is at BASE under the name TEACHER and has to run already (see teacher.zsh). ONLY="delete_one idiom" for scenes of these kinds only.
# Goes on where it stopped: scenes that are there are not made again, parts that are answered are not answered again. FROM="t100 t100b": also take the answers of these into the records.
# FUNCTIONS="440 200": 440 scenes about everything else than notes, 200 records of them at most (with SCENES and COUNT 0 only those).
set -e; cd ${0:A:h}/.. ; export PYTHONDONTWRITEBYTECODE=1 TEACHER=${TEACHER:-unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M} BASE=${BASE:-http://127.0.0.1:8010/v1}
P=$HOME/orca/workspaces/deck-eyes/m1-voice-loop/.venv/bin/python; A=~/omlx-test-models/ft/data; D=$A/$1
mkdir -p $D/scenes $D/answered
if [[ ! -s $D/scenes.jsonl ]]; then $P make_data.py scenes $D/scenes.jsonl --each $2 --functions ${${=FUNCTIONS}[1]:-0} --seed ${4:-1} ${=ONLY:+--only $ONLY} 2> $D/dropped.txt; fi
if [[ -z $(ls $D/scenes) ]]; then split -l 40 $D/scenes.jsonl $D/scenes/part-; for f in $D/scenes/part-*; do mv $f $f.jsonl; done; fi        # each part brings its own list of installed games
for f in $D/scenes/part-*.jsonl; do
  [[ -n $(ls $D/answered | grep -- "-${f:t:r}.jsonl") ]] || $P evaluate.py $TEACHER $f --ask change --any-size --keep-choices --choices-only --key-file ~/.config/omlx/.env --base $BASE --out $D/answered 2>&1 | grep "right =" || true
done
files=(); for n in $1 ${=FROM}; do files+=($A/$n/answered/*.jsonl); done
$P make_data.py records $files $D --count $3 --functions ${${=FUNCTIONS}[2]:-0}
