"""Two ways to bring a Gemma 4 model to 4 bits. Needs mlx (the environment ~/omlx-test-models/ft/train).

    nvfp4    everything, the word tables too, in blocks of 16; what the first trial used
    google   as in Google's own file gemma-4-E2B_q4_0-it.gguf, read from its header on 2026-12-31: the layers in Q4_0, the two word tables with 6 bits, per_layer_model_projection left as it is.
             Google's QAT weights were trained for this form.

Q4_0 is a form of llama.cpp: blocks of 32, one scale each, taken from the value that is furthest from zero. mlx has no such mode, but its affine form can hold exactly the same numbers
(scale d, offset -8 d), so the layers are worked out here and put into affine layers.
"""
import mlx.core as mx
import mlx.nn as nn
from mlx.utils import tree_flatten
from mlx_lm.utils import quantize_model

FORMS = ("nvfp4", "google")
TABLES = {"group_size": 64, "bits": 6, "mode": "affine"}
LAYERS = {"group_size": 32, "bits": 4, "mode": "affine"}
AS_IT_IS = "per_layer_model_projection"


def q4_0(weight: mx.array) -> dict[str, mx.array]:
    """The same steps as quantize_row_q4_0_ref in llama.cpp, packed the way mlx wants it."""
    blocks = weight.astype(mx.float32).reshape(*weight.shape[:-1], -1, 32)
    furthest = mx.take_along_axis(blocks, mx.argmax(mx.abs(blocks), axis=-1, keepdims=True), axis=-1)
    scale = (furthest / -8).astype(weight.dtype)
    steps = blocks / mx.where(scale == 0, 1, scale).astype(mx.float32)
    numbers = mx.clip(mx.floor(steps + 8.5), 0, 15).astype(mx.uint32)
    packed = mx.sum(numbers.reshape(*weight.shape[:-1], -1, 8) << mx.arange(0, 32, 4, dtype=mx.uint32), axis=-1).astype(mx.uint32)
    return {"weight": packed, "scales": scale.squeeze(-1), "biases": (-8 * scale).squeeze(-1)}


def to_4_bits(model: nn.Module, config: dict, form: str) -> tuple[nn.Module, dict]:
    if form == "nvfp4":
        return quantize_model(model, config, None, None, mode="nvfp4")
    full = {name: module.weight for name, module in model.named_modules() if isinstance(module, nn.Linear) and not name.endswith(AS_IT_IS)}
    model, config = quantize_model(model, config, LAYERS["group_size"], LAYERS["bits"], mode="affine",
                                   quant_predicate=lambda name, module: False if name.endswith(AS_IT_IS) else dict(TABLES) if isinstance(module, nn.Embedding) else True)
    count = 0
    for name, module in model.named_modules():
        if isinstance(module, nn.QuantizedLinear):
            exact = q4_0(full.pop(name))
            for part, value in exact.items():
                assert module[part].shape == value.shape and module[part].dtype == value.dtype, (name, part, module[part].shape, value.shape, module[part].dtype, value.dtype)
                module[part] = value
            mx.eval(list(exact.values()))
            count += 1
    assert count and not full, f"{count} layers rounded, left over: {list(full)[:3]}"
    return model, config


def summary(model: nn.Module) -> str:
    kinds: dict[str, int] = {}
    for _, module in model.named_modules():
        if hasattr(module, "bits"):
            kind = f"{type(module).__name__} {module.mode} {module.bits} bits, blocks of {module.group_size}"
            kinds[kind] = kinds.get(kind, 0) + 1
    size = sum(v.nbytes for _, v in tree_flatten(model.parameters()))
    return "; ".join(f"{n} × {k}" for k, n in kinds.items()) + f"; {size / 1e9:.2f} GB"
