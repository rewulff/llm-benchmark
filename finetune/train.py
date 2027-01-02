#!/usr/bin/env python3
"""Train an adapter (LoRA) on our records and keep everything that is needed to do it again.

Usage: train.py BASE DATA_FOLDER RUN_FOLDER [--epochs 3] [--rate 1e-4] [--rank 16] [--scale 2] [--layers -1] [--save 100] [--seed 0]
BASE may be the 4-bit model that is used later (make_model.py --form qat). Then the adapter must stay a file of its own: put into weights that lie on their grid already, it would be rounded away
(research of 2026-12-31, see README). Trained are attention and MLP of every layer, as in Google's guide for Gemma 4; the rate rises for a tenth of the updates and then falls along a cosine.
The first trial (results/2026-12-31-trial-100) had every linear layer and a constant rate.
Runs in the environment ~/omlx-test-models/ft/train (mlx-lm 0.32.2). Side effects: writes RUN_FOLDER (adapter, log, run.json) and refuses if it is there; the GPU is busy.
E2B with prompts of 3,400 tokens on an M4 Pro (2026-12-31): 12 s a step in 13 GB; the last 16 layers only, without gradient checkpointing: 6 s in 34 GB; all layers without it: 62 GB, not possible here.
Working out the loss for the answer only was tried and saves no time.
To end it: kill the process train.py (not with -9). To pause it: kill -STOP and later kill -CONT the process mlx_lm.lora, which does the work; its memory stays taken.
Stops before the training if the leak check finds anything, or if a record is longer than --length: mlx-lm would cut its end off, and that is where the answer stands.
"""
import argparse
import hashlib
import importlib.metadata as versions
import json
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("base", type=Path)
parser.add_argument("data", type=Path)
parser.add_argument("run", type=Path)
parser.add_argument("--epochs", type=float, default=3)
parser.add_argument("--rate", type=float, default=1e-4)
parser.add_argument("--rank", type=int, default=16)
parser.add_argument("--scale", type=float, default=2.0, help="how strongly the adapter counts; mlx-lm's own default is 20")
parser.add_argument("--layers", type=int, default=-1, help="how many layers from the end, -1 for all")
parser.add_argument("--length", type=int, default=4096)
parser.add_argument("--save", type=int, default=100, help="keep the adapter every so many records")
parser.add_argument("--seed", type=int, default=0)
to = parser.parse_args()
if to.run.exists():
    sys.exit(f"{to.run} is there already")
files = {name: to.data / f"{name}.jsonl" for name in ("train", "valid")}
if subprocess.run([sys.executable, str(HERE / "leakcheck.py"), *map(str, files.values())]).returncode:
    sys.exit("the leak check found something, nothing was trained")

from transformers import AutoTokenizer  # noqa: E402

tokenizer = AutoTokenizer.from_pretrained(to.base)
records = [json.loads(line) for line in files["train"].read_text(encoding="utf-8").splitlines()]
lengths = sorted(len(tokenizer.apply_chat_template(r["messages"], return_dict=False)) for f in files.values() for r in map(json.loads, f.read_text(encoding="utf-8").splitlines()))
print(f"{len(records)} records, tokens: shortest {lengths[0]}, median {lengths[len(lengths) // 2]}, longest {lengths[-1]}")
if lengths[-1] > to.length:
    sys.exit(f"a record has {lengths[-1]} tokens, --length is {to.length}: its answer would be cut off")
steps = round(len(records) * to.epochs)
TOGETHER = 4          # records per update
updates = steps // TOGETHER
KEYS = [f"self_attn.{k}_proj" for k in "qkvo"] + [f"mlp.{k}_proj" for k in ("gate", "up", "down")]
config = {"model": str(to.base), "train": True, "data": str(to.data), "adapter_path": str(to.run / "adapter"), "fine_tune_type": "lora", "mask_prompt": True, "batch_size": 1,
          "grad_accumulation_steps": TOGETHER, "iters": steps, "learning_rate": to.rate, "num_layers": to.layers, "lora_parameters": {"keys": KEYS, "rank": to.rank, "scale": to.scale, "dropout": 0.0},
          "lr_schedule": {"name": "cosine_decay", "warmup": max(1, updates // 10), "arguments": [to.rate, updates - max(1, updates // 10), to.rate / 20]},
          "max_seq_length": to.length, "grad_checkpoint": True, "val_batches": -1, "steps_per_eval": max(to.save, 100), "steps_per_report": 10, "save_every": to.save, "seed": to.seed}
to.run.mkdir(parents=True)
(to.run / "config.json").write_text(json.dumps(config, indent=1))          # JSON is YAML as well
began = time.time()
with (to.run / "log.txt").open("w") as log:
    done = subprocess.Popen([str(Path(sys.executable).with_name("mlx_lm.lora")), "-c", str(to.run / "config.json")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    signal.signal(signal.SIGTERM, lambda *_: done.terminate())          # the work is done by the child; without this it goes on and keeps its memory
    for line in done.stdout:
        log.write(line)
        log.flush()
        plain = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
        if re.search(r"\bval\b|rror|Trainable", plain):
            print(plain, flush=True)
info = {"base": str(to.base), "base_sha256_of_config": hashlib.sha256((to.base / "config.json").read_bytes()).hexdigest()[:16], "data": str(to.data),
        "data_sha256": {k: hashlib.sha256(f.read_bytes()).hexdigest() for k, f in files.items()}, "records": len(records), "minutes": round((time.time() - began) / 60, 1),
        "versions": {p: versions.version(p) for p in ("mlx", "mlx-lm", "transformers")}, "config": config, "exit": done.wait()}
(to.run / "run.json").write_text(json.dumps(info, indent=1))
print(f"exit {done.returncode}, {info['minutes']} minutes")
sys.exit(done.returncode)
