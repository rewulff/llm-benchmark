#!/usr/bin/env python3
"""Baut die 3 geaenderten Shards mit den neuen MTP-Gewichten (Splice).

Grundlage: Der safetensors-Header ist zwischen den Revisionen byte-identisch,
alle Nicht-MTP-Tensoren sind bit-identisch. Daher genuegt es, nur die
MTP-Tensor-Bereiche aus der neuen Revision zu holen und in die lokale Datei
zu schreiben — der Rest bleibt unangetastet.

Ergebnis muss byteweise dem Upstream entsprechen; das prueft der SHA256-
Vergleich gegen die neuen OIDs.

Aufruf:
  python3 build_new_shards.py --stage /private/tmp/delete/stage --verify-only
  python3 build_new_shards.py --stage <dir>          # baut + verifiziert
"""
import argparse, hashlib, json, os, struct, subprocess, sys, urllib.request
from pathlib import Path

REPO = "mlx-community/Qwen4-35B-A3B-oQ4e-mtp"
OLD_REV = "1818a053e7a73515b84be7661dd628c4db7e375f"
NEW_REV = "b2ba2a33a33b9885ec2795ad418bcf54735499d1"
BASE = f"https://huggingface.co/{REPO}/resolve"
LOCAL = Path("/Users/rwu/omlx-test-models/mlx-community/Qwen4-35B-A3B-oQ4e-mtp")
SHARDS = ["model-00003-of-00007.safetensors",
          "model-00004-of-00007.safetensors",
          "model-00007-of-00007.safetensors"]
EXPECT = {}


def hub_header(rev, shard):
    """Header der Upstream-Revision (byteweise, inkl. Laengenprefix)."""
    req = urllib.request.Request(f"{BASE}/{rev}/{shard}",
                                 headers={"Range": "bytes=0-400000"})
    with urllib.request.urlopen(req, timeout=120) as r:
        blob = r.read()
    n = struct.unpack("<Q", blob[:8])[0]
    raw = blob[:8 + n]
    return raw, json.loads(blob[8:8 + n])


def local_header(shard):
    with open(LOCAL / shard, "rb") as fh:
        head = fh.read(8)
        n = struct.unpack("<Q", head)[0]
        raw = head + fh.read(n)
    return raw, json.loads(raw[8:])


def fetch_range(rev, shard, start, end):
    """Byte-Range aus Upstream holen (HTTP 206 erwartet)."""
    req = urllib.request.Request(f"{BASE}/{rev}/{shard}",
                                 headers={"Range": f"bytes={start}-{end}"})
    with urllib.request.urlopen(req, timeout=600) as r:
        data = r.read()
    if len(data) != end - start + 1:
        raise RuntimeError(f"Range-Fehler {shard} {start}-{end}: {len(data)} Bytes")
    return data


def mtp_ranges(header, hdr_len):
    """(start, end) der MTP-Tensor-Daten, absolut in der Datei."""
    out = []
    for name, meta in header.items():
        if name == "__metadata__" or not name.startswith("mtp."):
            continue
        s, e = meta["data_offsets"]
        out.append((8 + hdr_len + s, 8 + hdr_len + e))
    out.sort()
    return out


def build(shard, stage_dir):
    """Klon der lokalen Datei + Ueberschreiben der MTP-Bereiche.

    APFS-Klon (`cp -c`) teilt die Datenbloecke mit dem Original — kostet
    praktisch keinen Plattenplatz. Danach werden nur die MTP-Bereiche
    aus der neuen Revision ueberschrieben; die Kop-on-Write-Mechanik
    allokiert nur die geaenderten Bloecke neu.
    """
    new_raw, new_hdr = hub_header(NEW_REV, shard)
    old_raw, old_hdr = local_header(shard)
    if new_raw != old_raw:
        raise RuntimeError(f"{shard}: Header weicht ab — Splice nicht sicher")
    hdr_len = struct.unpack("<Q", new_raw[:8])[0]

    ranges = mtp_ranges(new_hdr, hdr_len)
    mtp_bytes = sum(e - s for s, e in ranges)
    print(f"{shard}: {len(ranges)} MTP-Bereiche, {mtp_bytes/1e6:.1f} MB", flush=True)

    stage = Path(stage_dir) / shard
    stage.parent.mkdir(parents=True, exist_ok=True)
    if stage.exists():
        stage.unlink()
    # APFS-Klon: gleiche inode-Bloecke, kein Platzverbrauch
    subprocess.run(["cp", "-c", str(LOCAL / shard), str(stage)], check=True)
    if stage.stat().st_size != (LOCAL / shard).stat().st_size:
        raise RuntimeError(f"{shard}: Klon-Groesse weicht ab")

    # MTP-Bereiche ueberschreiben (in aufsteigender Offset-Reihenfolge)
    with open(stage, "r+b") as dst:
        for s, e in ranges:
            dst.seek(s)
            dst.write(fetch_range(NEW_REV, shard, s, e - 1))
        dst.flush()
        os.fsync(dst.fileno())
    return stage


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True)
    ap.add_argument("--expect", help="JSON-Datei mit erwarteten SHA256 pro Shard")
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    expect = json.load(open(args.expect)) if args.expect else {}

    for shard in SHARDS:
        stage = Path(args.stage) / shard
        if not args.verify_only:
            build(shard, args.stage)
        digest = sha256(stage)
        want = expect.get(shard)
        status = "?"
        if want:
            status = "OK" if digest == want else "MISMATCH"
        print(f"  {shard}: sha256={digest} {status}")
        if want and digest != want:
            print(f"    erwartet: {want}")
            sys.exit(1)


if __name__ == "__main__":
    main()
