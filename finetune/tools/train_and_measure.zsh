#!/bin/zsh
# Train an adapter on a model that omlx knows, then measure every kept step on the development sets: the adapter chooses, the model without it speaks.
# Usage: train_and_measure.zsh MODEL DATA RUN [options of train.py]      e.g. gemma-4-e2b-qat-aligned n100 e2b-qat-n100-s0 --epochs 3 --save 50
#        SKIP=1 measures only, if RUN is trained already. MODEL is a folder in ~/omlx-test-models, DATA one in ft/data, RUN will be one in ft/trained; results in ft/runs/RUN.
# Side effects: the GPU is busy for about an hour per 300 steps; adds the profiles MODEL:RUN-STEP to omlx (they may be deleted), loads and unloads MODEL. Ask the other sessions that use the GPU first.
cd ${0:A:h}/.. ; export PYTHONDONTWRITEBYTECODE=1 ASKS=change; F=~/omlx-test-models/ft; m=$1; R=$F/trained/$3; O=$F/runs/$3; run=$3; data=$2; shift 3
(( SKIP )) || $F/train/bin/python train.py ~/omlx-test-models/$m $F/data/$data $R $@ 2>&1 | grep -v PyTorch
grep -q '"exit": 0' $R/run.json || { echo "the training did not end well"; exit 1 }
steps=()
for f in $R/adapter/0*_adapters.safetensors; do
  n=$((10#${${f:t}%%_*})); steps+=$n; mkdir -p $R/step$n; cp $R/adapter/adapter_config.json $R/step$n/; cp $f $R/step$n/adapters.safetensors
done
python3 - $m $run $R $steps <<'P' || exit 1
import sys, time
sys.path.insert(0, "tools")
from om import api
model, run, folder, *steps = sys.argv[1:]
for n in steps:
    api(f"/admin/api/models/{model}/profiles", {"name": f"{run}-{n}", "display_name": f"{run}-{n}", "settings": {"lora_adapter": f"{folder}/step{n}"}, "expose_as_model": True, "description": "finetune run, may be deleted"})
time.sleep(1)
missing = {f"{model}:{run}-{n}" for n in steps} - {m["id"] for m in api("/v1/models")["data"]}
sys.exit(f"omlx does not know {missing}" if missing else 0)
P
for n in $steps; do MORE="--speaker $m" tools/baseline.zsh $O $m:$run-$n | grep right; python3 tools/unload.py $m > /dev/null; done
$HOME/orca/workspaces/deck-eyes/m1-voice-loop/.venv/bin/python speech.py $O
echo FINISHED
