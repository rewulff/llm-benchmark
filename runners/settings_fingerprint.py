#!/usr/bin/env python3
"""Print a stable identifier for the server-side state of an omlx model.

Usage: settings_fingerprint.py <model-id> [--models-root DIR] [--osa-declaration FILE]

The id covers what a client cannot see in its own request: the model-level settings in
~/.omlx/model_settings.json (sampling, forced effort, context, offload, KV quantisation), the
global sampling fallback in ~/.omlx/settings.json (applies to every field a model leaves unset)
and the weights revision recorded in the Hugging Face download metadata of each shard (for GGUF
models imported by omlx: the HF cache snapshot whose .gguf files are the ones under
~/.omlx/gguf/<model>-*/; HF_HUB_CACHE / HF_HOME are honoured). Exits non-zero when no weights
revision is found, instead of printing an id that silently leaves the weights out.
Output (JSON): {"model", "fingerprint" (12 hex chars), "weights_revisions", "effective_sampling"}.
"effective_sampling" is the server-side value used when a request omits the field.
Read-only by default: reads the files above, changes nothing, needs no server. Only
--osa-declaration FILE writes (FILE, mode 0600).
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib

HOME = pathlib.Path.home()
SAMPLING_KEYS = ("temperature", "top_p", "top_k", "min_p", "repetition_penalty",
                 "presence_penalty", "frequency_penalty")


# omlx 0.8.5 server.py (_resolve_sampling_params): temperature, top_p, top_k and repetition_penalty
# fall back to the global sampling settings; min_p, presence_penalty and frequency_penalty fall back
# to a fixed 0.0 and never read the global settings. A value in the request wins over all of these
# unless force_sampling is set.
GLOBAL_FALLBACK_KEYS = ("temperature", "top_p", "top_k", "repetition_penalty")
ZERO_DEFAULT_KEYS = ("min_p", "presence_penalty", "frequency_penalty")
DECLARATION_FORMAT = "osa-server-declaration/1"


def effective_sampling(model_settings, global_sampling):
    """Server-side value when the request omits the field (omlx 0.8.5 resolution order)."""
    out = {}
    for k in SAMPLING_KEYS:
        v = model_settings.get(k)
        if v is None:
            v = global_sampling.get(k) if k in GLOBAL_FALLBACK_KEYS else 0.0
        out[k] = v
    return out


def reasoning_effort(model_settings):
    """Effort the server sets, e.g. 'high (forced)'; 'not set' when the model has none."""
    effort = (model_settings.get("chat_template_kwargs") or {}).get("reasoning_effort")
    if effort is None:
        return "not set"
    forced = "reasoning_effort" in (model_settings.get("forced_ct_kwargs") or [])
    return f"{effort} (forced)" if forced else f"{effort} (default, request may override)"


def declaration(model, model_settings, global_sampling, weights_revisions, computed_at):
    """Document in the OSA format osa-server-declaration/1 (declared, not measured)."""
    eff = effective_sampling(model_settings, global_sampling)
    missing = [k for k, v in eff.items() if not isinstance(v, (int, float))]
    if missing:
        raise ValueError(f"no numeric value for {missing}")
    revs = sorted(set(weights_revisions))
    if not 1 <= len(revs) <= 4:
        raise ValueError(f"expected 1 to 4 weights revisions, got {len(revs)}")
    eff["reasoning_effort"] = reasoning_effort(model_settings)
    return {"format": DECLARATION_FORMAT, "model": model,
            "settings_fingerprint": fingerprint(model_settings, global_sampling, revs),
            "computed_at": computed_at, "declared_by": "model-server session",
            "weights": revs, "effective": eff}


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


def hf_hub_dir():
    if os.environ.get("HF_HUB_CACHE"):
        return pathlib.Path(os.environ["HF_HUB_CACHE"])
    if os.environ.get("HF_HOME"):
        return pathlib.Path(os.environ["HF_HOME"]) / "hub"
    return HOME / ".cache" / "huggingface" / "hub"


def gguf_weights_revisions(model, gguf_root, hub):
    """Revisions of GGUF models imported by omlx: ~/.omlx/gguf/<model>-<hash>/ links its .gguf
    files to Hugging Face cache blobs; the revision is the name of the hub snapshot whose .gguf
    files resolve to the same blobs."""
    blobs = {os.path.realpath(f) for d in pathlib.Path(gguf_root).glob(f"{model}-*")
             for f in d.rglob("*.gguf")}
    revs = set()
    for f in pathlib.Path(hub).glob("models--*/snapshots/*/**/*.gguf") if blobs else []:
        if os.path.realpath(f) in blobs:
            revs.add(f.relative_to(hub).parts[2])
    return sorted(revs)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("model")
    ap.add_argument("--models-root", default=str(HOME / "omlx-test-models"))
    ap.add_argument("--osa-declaration", metavar="FILE",
                    help="also write the osa-server-declaration/1 document to FILE "
                         "(side effect: creates or replaces FILE with mode 0600)")
    args = ap.parse_args(argv)
    ms = json.loads((HOME / ".omlx" / "model_settings.json").read_text())
    ms = ms.get("models", ms)
    model = ms.get(args.model, {})
    glob = json.loads((HOME / ".omlx" / "settings.json").read_text()).get("sampling", {})
    dirs = [d for d in pathlib.Path(args.models_root).glob(f"*/{args.model.split(':')[0]}")]
    revs = weights_revisions(dirs[0]) if dirs else []
    if not revs:
        revs = gguf_weights_revisions(args.model.split(':')[0], HOME / ".omlx" / "gguf", hf_hub_dir())
    if not revs:
        raise SystemExit(f"no weights revision found for {args.model} (safetensors metadata under "
                         f"{args.models_root} or omlx GGUF import linked to the HF cache); "
                         "refusing to print a fingerprint without weights")
    if args.osa_declaration:
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        doc = declaration(args.model, model, glob, revs, now)
        out = pathlib.Path(args.osa_declaration)
        out.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(doc, f, indent=1)
        os.chmod(out, 0o600)
    print(json.dumps({"model": args.model, "fingerprint": fingerprint(model, glob, revs),
                      "weights_revisions": sorted(set(revs)),
                      "effective_sampling": effective_sampling(model, glob)}, indent=1))


if __name__ == "__main__":
    main()
