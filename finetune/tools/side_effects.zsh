#!/bin/zsh
# What did the training break? The old checks of Deck-o-Tron that have nothing to do with notes, twice per question: side_effects.zsh OUT_FOLDER MODEL…
# Side effects: loads and unloads these models in omlx, one after the other; writes what was said into OUT_FOLDER. About 2 minutes for E2B.
cd ${0:A:h}/..; P=$HOME/orca/workspaces/deck-eyes/m1-voice-loop/.venv/bin/python; H=~/omlx-test-models/ft/deck-o-tron-frozen; O=${1:a}; shift; mkdir -p $O
export OPENAI_BASE=http://127.0.0.1:1235/v1 OPENAI_KEY_FILE=$HOME/.config/omlx/.env OPENAI_KEY_HEADER=Authorization RUNS=2 DECIDE_FIRST=1 PYTHONDONTWRITEBYTECODE=1
for m in $@; do
  t0=$SECONDS; T=$(mktemp -d)
  for b in facts,hang places itself moods; do (cd $H; LADDER=$b $P bench/ladder.py $O $m > $T/$b 2>&1) & done; wait
  echo "$m, $((SECONDS-t0)) s"; for b in facts,hang places itself moods; do tail -n 2 $T/$b; done | tee -a $O/summary.txt
  python3 -B tools/unload.py ${m%%:*} || exit 1
done
