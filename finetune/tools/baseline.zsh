#!/bin/zsh
# One or more models on our test sets, one model at a time, four questions at once (omlx takes no more), unloaded afterwards.
# Usage: baseline.zsh OUT_FOLDER MODEL…        ASKS="today names read change steps" (default today), SETS="final_notes final_talks" (default: the development sets), MORE=… for evaluate.py
# Side effects: loads and unloads these models in omlx on this Mac; ask the other sessions that use the GPU first. Final sets: finished candidates only.
cd ${0:A:h}/.. ; export PYTHONDONTWRITEBYTECODE=1
P=${PY:-$HOME/orca/workspaces/deck-eyes/m1-voice-loop/.venv/bin/python}; O=$1; shift; mkdir -p $O; T=$(mktemp -d)
for m in $@; do
  for a in ${=ASKS:-today}; do
    t0=$SECONDS; pids=(); sets=(${=SETS:-dev_notes dev_talks})
    for s in $sets; do
      $P evaluate.py $m testsets/$s.jsonl --ask $a --key-file ~/.config/omlx/.env --out $O --jobs $((4 / $#sets)) ${=MORE} > $T/$s 2>&1 & pids+=$!
    done
    ok=1; for p in $pids; do wait $p || ok=0; done
    for f in $T/*; do grep -v "held back" $f; rm $f; done | tee -a $O/summary.txt
    echo "$m $a took $((SECONDS-t0)) s"
    (( ok )) || { echo "stopped: a run was not valid"; python3 -B tools/unload.py ${m%%:*}; exit 1; }
  done
  python3 -B tools/unload.py ${m%%:*} || exit 1
done
