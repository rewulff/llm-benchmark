#!/usr/bin/env python3
"""A model for omlx from the original checkpoint, with a trained adapter or without one: put together in memory, brought to 4 bits, written once.

Usage: make_model.py BASE OUT [--adapter FOLDER] [--form nvfp4|google|qat]            needs mlx-lm 0.32.2 (the environment ~/omlx-test-models/ft/train)
Without --adapter it is the control: the untrained model on exactly the same way. Only a comparison with that one says something about the training.
The forms: rounding.py.
Side effects: writes OUT (for E2B about 2.6 GB as nvfp4, 3.4 GB as google, 2.6 GB as qat; text only) and refuses if it is there already; needs about 11 GB of memory. The full model is never written, the disk is short.
"""
import argparse
import sys
from pathlib import Path

from mlx.utils import tree_unflatten
from mlx_lm.utils import load, save

from rounding import FORMS, summary, to_4_bits

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("base", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument("--adapter", type=Path)
parser.add_argument("--form", choices=FORMS, default="nvfp4")
to = parser.parse_args()
if to.out.exists():
    sys.exit(f"{to.out} is there already")
model, tokenizer, config = load(str(to.base), adapter_path=str(to.adapter) if to.adapter else None, return_config=True)
fused = [(name, module.fuse(dequantize=False)) for name, module in model.named_modules() if hasattr(module, "fuse")]
if bool(fused) != bool(to.adapter):
    sys.exit(f"{len(fused)} trained layers found, adapter: {to.adapter}")
if fused:
    model.update_modules(tree_unflatten(fused))
model, config = to_4_bits(model, config, to.form)
print(summary(model))
save(to.out, to.base, model, tokenizer, config)
print(f"{to.out}: {len(fused)} trained layers put in, {sum(f.stat().st_size for f in to.out.glob('*')) / 1e9:.2f} GB")
