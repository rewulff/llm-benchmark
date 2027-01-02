#!/usr/bin/env python3
"""Turn an adapter of mlx-lm into the form of llama.cpp, so that llama-server can switch it on and off in every request.

Usage: to_gguf_adapter.py ADAPTER_FOLDER BASE.gguf OUT.gguf          (needs the packages gguf and safetensors; refuses if OUT is there)
ADAPTER_FOLDER has adapters.safetensors and adapter_config.json, as train_and_measure.zsh leaves them in ft/trained/RUN/stepN.
mlx-lm adds scale * x·A·B, with A (in, rank) and B (rank, out). llama.cpp wants both turned round and adds alpha / rank, so alpha = scale * rank.
Side effects: writes OUT. Every trained matrix has to be found in BASE with the right size, else nothing is written.
"""
import json
import re
import sys
from pathlib import Path

import gguf
import numpy as np
from safetensors.numpy import load_file

NAMES = {"mlp.down_proj": "ffn_down", "mlp.gate_proj": "ffn_gate", "mlp.up_proj": "ffn_up", "self_attn.o_proj": "attn_output", "self_attn.q_proj": "attn_q",
         "self_attn.k_proj": "attn_k", "self_attn.v_proj": "attn_v"}


def convert(folder: Path, base: Path, out: Path) -> str:
    made = json.loads((folder / "adapter_config.json").read_text())["lora_parameters"]
    model = gguf.GGUFReader(base)
    shapes = {t.name: tuple(int(n) for n in t.shape) for t in model.tensors}          # (in, out), the other way round than numpy
    tensors, wrong = {}, []
    for key, value in load_file(folder / "adapters.safetensors").items():
        found = re.fullmatch(r".*layers\.(\d+)\.(.+)\.lora_([ab])", key)
        name = f"blk.{found[1]}.{NAMES[found[2]]}.weight"
        size = value.shape[0 if found[3] == "a" else 1]
        if name not in shapes or shapes[name][0 if found[3] == "a" else 1] != size:
            wrong.append(f"{key} {value.shape} against {name} {shapes.get(name)}")
        tensors[f"{name}.lora_{found[3]}"] = np.ascontiguousarray(value.T.astype(np.float32))
    if wrong:
        sys.exit(f"{len(wrong)} matrices do not fit the base, first: {wrong[0]}")
    writer = gguf.GGUFWriter(out, bytes(model.fields["general.architecture"].parts[-1]).decode())
    writer.add_type(gguf.GGUFType.ADAPTER)
    writer.add_string("adapter.type", "lora")
    writer.add_float32("adapter.lora.alpha", float(made["scale"] * made["rank"]))
    for name, value in tensors.items():
        writer.add_tensor(name, value)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()
    return f"{out}: {len(tensors)} tensors, alpha {made['scale'] * made['rank']}, {out.stat().st_size / 1e6:.0f} MB"


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    if Path(sys.argv[3]).exists():
        sys.exit(f"{sys.argv[3]} is there already")
    print(convert(*map(Path, sys.argv[1:])))
