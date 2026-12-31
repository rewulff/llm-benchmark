"""Turn a Hugging Face checkpoint of Gemma 4 (E2B tried) into a .litertlm for Google's LiteRT-LM, text only, weights at 4 and 8 bits.

Usage: python to_litertlm.py CHECKPOINT_FOLDER OUT_FOLDER        needs: litert-torch 0.12.0, Python 3.12
Took 5 minutes for E2B on an M4 Pro (2026-12-31, one run). Side effects: writes OUT_FOLDER only; needs about 20 GB of memory and 10 GB of disk for a while.
After the recipe in Google's notebook Gemma4_E2B_TorchTPU_Fine_Tuning (Apache 2.0). use_v2=True needs tf-nightly and ends on macOS with
"CommandLine Error: Option registered more than once", because two libraries bring their own LLVM; the older way works.
"""
import logging, os, sys
import numpy as np
from litert_quantizer.algorithms.uniform_quantize import uniform_quantize_tensor as uqt
from litert_torch.generative.export_hf import export as export_hf
from litert_torch.generative.export_hf.core import quantization as q
logging.getLogger("transformers").setLevel(logging.CRITICAL)
original = uqt.tensor_zp_scale_from_min_max
def safe(*args, **kw):
    zp, scale = original(*args, **kw)
    g = kw.get("granularity", args[4] if len(args) > 4 else None)
    return zp, np.maximum(scale, np.float32(6.58e-5)) if g is not None and uqt.is_blockwise(g) else scale
uqt.tensor_zp_scale_from_min_max = safe
assert "gemma4_mixed48_b32_octav" in q._LOCAL_QUANTIZATION_RECIPES          # litert-torch 0.12.0 brings it along
os.makedirs(sys.argv[2], exist_ok=True)
export_hf.export(model=sys.argv[1], output_dir=sys.argv[2], quantization_recipe="gemma4_mixed48_b32_octav", task="text_generation", use_bool_mask=True,
    sliding_window_ring_buffer_size=512, apply_gpu_composites=True, use_sdpa_composite=True, use_rope_composite=True, llm_metadata_max_num_tokens_override=8192,
    cache_length=8192, prefill_lengths=[128, 1024], keep_temporary_files=False, use_v2=False)
