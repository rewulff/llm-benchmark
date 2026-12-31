"""Three ways to bring a Gemma 4 model to 4 bits. Needs mlx (the environment ~/omlx-test-models/ft/train).

    nvfp4    everything, the word tables too, in blocks of 16; what the first trial used
    google   as in Google's own file gemma-4-E2B_q4_0-it.gguf, read from its header on 2026-12-31: the layers in Q4_0, the two word tables with 6 bits, per_layer_model_projection left as it is.
    qat      layers and word tables in Q4_0, and every block takes the closer one of two scales: its furthest value is step -8 (as llama.cpp always has it) or step 7. Google's QAT weights lie on
             such a grid already, 39.5 % of the blocks with step 7. Error of the weights this way 0.2 %; as in Google's own file 5.0 % in the layers and 2.1 % in the tables, though those have 6 bits
             (measured on 24 layers and every tenth row of the tables of E2B, 2026-12-31). Smaller and closer at once, but only for the QAT weights.

Q4_0 is a form of llama.cpp: blocks of 32, one scale each, taken from the value that is furthest from zero. mlx has no such mode, but its affine form can hold exactly the same numbers
(scale d, offset -8 d), so the layers are worked out here and put into affine layers.
"""
import mlx.core as mx
import mlx.nn as nn
from mlx.utils import tree_flatten
from mlx_lm.utils import quantize_model

FORMS = ("nvfp4", "google", "qat")
TABLES = {"group_size": 64, "bits": 6, "mode": "affine"}
LAYERS = {"group_size": 32, "bits": 4, "mode": "affine"}
AS_IT_IS = "per_layer_model_projection"


def q4_0(weight: mx.array, closer: bool = False) -> dict[str, mx.array]:
    """The same steps as quantize_row_q4_0_ref in llama.cpp, packed the way mlx wants it; with closer also the scale furthest / 7, where that fits the block better."""
    blocks = weight.astype(mx.float32).reshape(*weight.shape[:-1], -1, 32)
    furthest = mx.take_along_axis(blocks, mx.argmax(mx.abs(blocks), axis=-1, keepdims=True), axis=-1)

    def with_step(step: int):
        scale = (furthest / step).astype(weight.dtype)
        numbers = mx.clip(mx.floor(blocks / mx.where(scale == 0, 1, scale).astype(mx.float32) + 8.5), 0, 15)
        return scale, numbers, mx.sum(((numbers - 8) * scale.astype(mx.float32) - blocks) ** 2, axis=-1, keepdims=True)
    scale, numbers, error = with_step(-8)
    if closer:
        other, others, less = with_step(7)
        scale, numbers = mx.where(less < error, other, scale), mx.where(less < error, others, numbers)
    numbers = numbers.astype(mx.uint32)
    packed = mx.sum(numbers.reshape(*weight.shape[:-1], -1, 8) << mx.arange(0, 32, 4, dtype=mx.uint32), axis=-1).astype(mx.uint32)
    return {"weight": packed, "scales": scale.squeeze(-1), "biases": (-8 * scale).squeeze(-1)}


def in_parts(weight: mx.array, closer: bool, rows: int = 16384) -> dict[str, mx.array]:
    """The word tables are too large to be worked out at once."""
    done = []
    for start in range(0, weight.shape[0], rows):
        done.append(q4_0(weight[start:start + rows], closer))
        mx.eval(list(done[-1].values()))
    return {part: mx.concatenate([d[part] for d in done]) for part in done[0]}


def to_4_bits(model: nn.Module, config: dict, form: str) -> tuple[nn.Module, dict]:
    if form == "nvfp4":
        return quantize_model(model, config, None, None, mode="nvfp4")
    full = {name: module.weight for name, module in model.named_modules() if isinstance(module, (nn.Linear, nn.Embedding) if form == "qat" else nn.Linear) and not name.endswith(AS_IT_IS)}
    model, config = quantize_model(model, config, LAYERS["group_size"], LAYERS["bits"], mode="affine",
                                   quant_predicate=lambda name, module: False if name.endswith(AS_IT_IS) else dict(TABLES) if form == "google" and isinstance(module, nn.Embedding) else True)
    count = 0
    for name, module in model.named_modules():
        if name in full:
            exact = in_parts(full.pop(name), closer=form == "qat")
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
