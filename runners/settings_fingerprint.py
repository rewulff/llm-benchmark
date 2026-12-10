#!/usr/bin/env python3
"""Print a stable identifier for the server-side state of an omlx model.

Usage: settings_fingerprint.py <model-id> [--models-root DIR]

The id covers what a client cannot see in its own request: the model-level settings in
~/.omlx/model_settings.json (sampling, forced effort, context, offload, KV quantisation), the
global sampling fallback in ~/.omlx/settings.json (applies to every field a model leaves unset)
and the weights revision recorded in the Hugging Face download metadata of each shard.
Output (JSON): {"model", "fingerprint" (12 hex chars), "weights_revisions", "effective_sampling"}.
Read-only: reads the files above, changes nothing, needs no server.
"""
import argparse
import hashlib
import json
import pathlib

HOME = pathlib.Path.home()
SAMPLING_KEYS = ("temperature", "top_p", "top_k", "min_p", "repetition_penalty",
                 "presence_penalty", "frequency_penalty")


def effective_sampling(model_settings, global_sampling):
    """Model value if set, else the global fallback, else None (omlx behaviour)."""
    out = {}
    for k in SAMPLING_KEYS:
        v = model_settings.get(k)
        out[k] = v if v is not None else global_sampling.get(k)
    return out


def fingerprint(model_settings, global_sampling, weights_revisions):
    """12-hex id over canonical JSON; key order does not matter, any value change does."""
    doc = {"model": model_settings, "global_sampling": global_sampling,
           "weights": sorted(set(weights_revisions))}
    blob = json.dumps(doc, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def weights_revisions(model_dir):
    revs = []
    meta = model_dir / ".cache" / "huggingface" / "download"
    for f in sorted(meta.glob("*.safetensors.metadata")) if meta.is_dir() else []:
        first = f.read_text().splitlines()[:1]
        if first:
            revs.append(first[0].strip())
    return revs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("model")
    ap.add_argument("--models-root", default=str(HOME / "omlx-test-models"))
    args = ap.parse_args(argv)
    ms = json.loads((HOME / ".omlx" / "model_settings.json").read_text())
    ms = ms.get("models", ms)
    model = ms.get(args.model, {})
    glob = json.loads((HOME / ".omlx" / "settings.json").read_text()).get("sampling", {})
    dirs = [d for d in pathlib.Path(args.models_root).glob(f"*/{args.model.split(':')[0]}")]
    revs = weights_revisions(dirs[0]) if dirs else []
    print(json.dumps({"model": args.model, "fingerprint": fingerprint(model, glob, revs),
                      "weights_revisions": sorted(set(revs)),
                      "effective_sampling": effective_sampling(model, glob)}, indent=1))


if __name__ == "__main__":
    main()
