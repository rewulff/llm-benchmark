#!/bin/zsh
# Baseline of one or more models on our test sets, one model at a time, four questions at once (omlx takes no more), unloaded afterwards.
# Usage: baseline.zsh OUT_FOLDER MODEL…        SETS="dev_notes dev_talks" for some sets only, MORE=--gate for options of evaluate.py
# Side effects: loads and unloads these models in omlx on this Mac; ask the other sessions that use the GPU first. Final sets: finished candidates only.
cd ${0:A:h}/.. ; export PYTHONDONTWRITEBYTECODE=1
P=${PY:-$HOME/orca/workspaces/deck-eyes/m1-voice-loop/.venv/bin/python}; O=$1; shift; mkdir -p $O; T=$(mktemp -d)
for m in $@; do
  t0=$SECONDS; pids=()
  for s in ${=SETS:-dev_notes dev_talks final_notes final_talks}; do
    $P evaluate.py $m testsets/$s.jsonl --key-file ~/.config/omlx/.env --out $O --jobs 1 ${=MORE} > $T/$s 2>&1 & pids+=$!
  done
  for p in $pids; do wait $p; done
  for f in $T/*; do grep -v "held back" $f; rm $f; done | tee -a $O/summary.txt
  python3 -B tools/unload.py $m || exit 1
  echo "$m took $((SECONDS-t0)) s"
done
