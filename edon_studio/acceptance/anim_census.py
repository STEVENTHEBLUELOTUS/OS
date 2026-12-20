"""Animation census (V9.10.3): how many animations the studio has, counted from GLB bytes.

  python3 -I acceptance/anim_census.py PATH... [--labels LABELS.json] [--json OUT.json] [--target 4000] [--names]

Every glTF animation in every GLB under PATH (files sniffed by their magic, not their extension) is counted three ways:
  instances        every clip in every file (the same 43 clips on 74 rigs are 3,182 instances, not 3,182 animations)
  distinct_bytes   clips whose channel data differ (joint name, path, interpolation, key times, values, bit for bit)
  distinct_motion  clips whose rotation curves differ after quantising (key times to 1 ms, unit quaternions to 1e-3,
                   sign fixed so w >= 0), joints by name: the same motion on two rigs of one joint naming counts once
                   (a fitted rig keeps the clip's rotations and rescales its translations). A retarget onto a rig with
                   another rest pose changes the rotations, so it counts as new curves: label it `retargeted`.
Pose holds (every channel constant) are counted apart from moving clips. The library size that counts toward a
target (--target, e.g. 4000) is the number of moving motions by name (moving_names): an edited copy of a motion that
keeps its name (a loop fix, a re-fit) is a variant, reported as edited_variants, not a new animation; never instances.

--labels LABELS.json: {"files": {"<sha256 or its first 12 hex>": "<source>"}, "clips": {"<clip name>": "<source>"}}
with source one of real, authored, synthetic, simulated, integrated, retargeted (Steven 12-19: every example labelled
by source type). A file label wins over a clip label; anything unmapped is UNLABELLED. Files are listed by SHA-256
prefix; --names adds their names (off by default: some file names must not be published).
Exit 0; 2 usage.
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from edon_gltf_fix import read_glb  # noqa: E402

VERSION = "9.10.3"
SOURCES = ("real", "authored", "synthetic", "simulated", "integrated", "retargeted")
_DT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_N = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _acc(g, blob, i):
    a = g["accessors"][i]
    if "bufferView" not in a or "sparse" in a:
        raise ValueError(f"accessor {i}: sparse or bufferView-less")
    v = g["bufferViews"][a["bufferView"]]
    dt = np.dtype(_DT[a["componentType"]])
    n = _N[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride") or dt.itemsize * n
    arr = np.ndarray((a["count"], n), dt, buffer=blob, offset=start, strides=(stride, dt.itemsize))
    out = np.array(arr, dtype=np.float64)
    if a.get("normalized") and dt.kind in "iu":
        out /= np.iinfo(dt).max
    return out


def _canon_quats(q):
    q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    w = q[:, 3]
    first = np.array([r[np.flatnonzero(np.abs(r) > 1e-9)[0]] if np.any(np.abs(r) > 1e-9) else 1.0 for r in q])
    flip = (w < -1e-9) | ((np.abs(w) <= 1e-9) & (first < 0))
    q[flip] *= -1
    return q


def clip_records(g, blob):
    """One record per animation: name, channels, keys, duration, bytes hash, motion hash, static."""
    nodes = g.get("nodes", [])
    out = []
    for ai, an in enumerate(g.get("animations", [])):
        smp = an.get("samplers", [])
        bh, rot_parts, chans = [], [], []
        static, keys, dur = True, 0, 0.0
        for ch in an.get("channels", []):
            tgt = ch.get("target", {})
            ni = tgt.get("node")
            joint = (nodes[ni].get("name") if ni is not None and ni < len(nodes) else None) or f"node{ni}"
            path = tgt.get("path", "")
            s = smp[ch["sampler"]]
            interp = s.get("interpolation", "LINEAR")
            t = _acc(g, blob, s["input"])[:, 0]
            v = _acc(g, blob, s["output"])
            if interp == "CUBICSPLINE":
                v = v.reshape(len(t), 3, -1)[:, 1, :]
            keys += len(t)
            dur = max(dur, float(t.max()) if len(t) else 0.0)
            if len(v) and not np.allclose(v, v[0], atol=1e-6, rtol=0):
                static = False
            bh.append((joint, path, interp, t.astype(np.float32).tobytes(), v.astype(np.float32).tobytes()))
            chans.append(path)
            if path == "rotation" and v.shape[1] == 4:
                q = np.rint(_canon_quats(v.copy()) * 1000).astype(np.int32)
                tm = np.rint(t * 1000).astype(np.int64)
                rot_parts.append((joint, tm.tobytes(), q.tobytes()))
        hb = hashlib.sha256()
        for j, p, i, tb, vb in sorted(bh):
            hb.update(f"{j}\0{p}\0{i}\0".encode() + tb + b"\0" + vb + b"\n")
        hm = hashlib.sha256()
        if rot_parts:
            for j, tb, qb in sorted(rot_parts):
                hm.update(j.encode() + b"\0" + tb + b"\0" + qb + b"\n")
            motion = hm.hexdigest()
        else:
            motion = "norot:" + hb.hexdigest()
        out.append({"index": ai, "name": an.get("name") or f"animation{ai}", "channels": len(chans),
                    "rotation_channels": len(rot_parts), "keys": keys, "duration_s": round(dur, 4),
                    "bytes_hash": hb.hexdigest(), "motion_hash": motion, "static": static})
    return out


def _glbs(paths):
    for p in paths:
        p = Path(p)
        files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file())
        for f in files:
            try:
                with open(f, "rb") as fh:
                    if fh.read(4) != b"glTF":
                        continue
            except OSError:
                continue
            yield f


def census(paths, labels=None, target=None, names=False) -> dict:
    labels = labels or {}
    flab = {k.lower(): v for k, v in labels.get("files", {}).items()}
    clab = labels.get("clips", {})
    for v in list(flab.values()) + list(clab.values()):
        if v not in SOURCES:
            raise ValueError(f"unknown source type {v!r} (one of {', '.join(SOURCES)})")
    files, seen_files = [], set()
    by_bytes, by_motion = {}, {}
    name_count = Counter()
    errors = []
    for f in _glbs(paths):
        data = f.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if sha in seen_files:
            files.append({"sha12": sha[:12], "duplicate_file": True, **({"name": f.name} if names else {})})
            continue
        seen_files.add(sha)
        try:
            g, blob = read_glb(data)
            recs = clip_records(g, blob) if blob is not None else []
        except (ValueError, KeyError, IndexError, TypeError) as e:
            errors.append({"sha12": sha[:12], "error": str(e)[:200], **({"name": f.name} if names else {})})
            continue
        if not recs:
            continue
        fl = flab.get(sha) or flab.get(sha[:12])
        skins = g.get("skins", [])
        files.append({"sha12": sha[:12], "bytes": len(data), "clips": len(recs),
                      "joints": max((len(s.get("joints", [])) for s in skins), default=0),
                      **({"name": f.name} if names else {})})
        for r in recs:
            src = fl or clab.get(r["name"]) or "UNLABELLED"
            name_count[r["name"]] += 1
            by_bytes.setdefault(r["bytes_hash"], r)
            m = by_motion.setdefault(r["motion_hash"], {"names": Counter(), "sources": Counter(), "files": set(),
                                                        "static": r["static"], "duration_s": r["duration_s"],
                                                        "keys": r["keys"], "instances": 0})
            m["names"][r["name"]] += 1
            m["sources"][src] += 1
            m["files"].add(sha[:12])
            m["instances"] += 1
    moving = {h: m for h, m in by_motion.items() if not m["static"]}
    holds = {h: m for h, m in by_motion.items() if m["static"]}
    per_src = defaultdict(lambda: {"instances": 0, "distinct_motion": 0})
    for m in by_motion.values():
        for s, n in m["sources"].items():
            per_src[s]["instances"] += n
        per_src[m["sources"].most_common(1)[0][0]]["distinct_motion"] += 1
    lib = [{"motion": h[:16], "name": m["names"].most_common(1)[0][0], "other_names": sorted(set(m["names"]) - {m["names"].most_common(1)[0][0]}),
            "source": m["sources"].most_common(1)[0][0], "static": m["static"], "duration_s": m["duration_s"],
            "keys": m["keys"], "instances": m["instances"], "files": len(m["files"])}
           for h, m in sorted(by_motion.items(), key=lambda x: (x[1]["static"], x[1]["names"].most_common(1)[0][0]))]
    rep = {"format": "edon-anim-census/1", "version": VERSION,
           "files_with_clips": sum(1 for f in files if not f.get("duplicate_file")),
           "duplicate_files": sum(1 for f in files if f.get("duplicate_file")),
           "instances": sum(m["instances"] for m in by_motion.values()),
           "distinct_bytes": len(by_bytes), "distinct_motion": len(by_motion),
           "distinct_moving_motion": len(moving), "pose_holds": len(holds), "distinct_names": len(name_count),
           "moving_names": len({m["names"].most_common(1)[0][0] for m in moving.values()}),
           "edited_variants": len(moving) - len({m["names"].most_common(1)[0][0] for m in moving.values()}),
           "by_source": dict(sorted(per_src.items())), "library": lib, "files": files, "errors": errors,
           "rules": "instances = every clip in every distinct file; distinct_motion = rotation curves quantised "
                    "(1 ms, 1e-3), joints by name; library size = moving motions by name"}
    if target:
        rep["target"] = int(target)
        rep["gap"] = max(0, int(target) - rep["moving_names"])
        rep["gap_rule"] = ("counted against moving motions by name (an edited copy of a motion under the same name "
                           "is a variant, not a new animation); distinct curve sets are reported beside it")
    return rep


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    opts = {}
    paths = []
    i = 0
    while i < len(a):
        if a[i] in ("--labels", "--json", "--target"):
            opts[a[i]] = a[i + 1]
            i += 2
        elif a[i] == "--names":
            opts["--names"] = True
            i += 1
        else:
            paths.append(a[i])
            i += 1
    labels = json.loads(Path(opts["--labels"]).read_text()) if "--labels" in opts else None
    rep = census(paths, labels, opts.get("--target"), bool(opts.get("--names")))
    if "--json" in opts:
        Path(opts["--json"]).write_text(json.dumps(rep, indent=1))
    print(f"ANIM_CENSUS files={rep['files_with_clips']} instances={rep['instances']} distinct_bytes={rep['distinct_bytes']} "
          f"distinct_motion={rep['distinct_motion']} moving={rep['distinct_moving_motion']} holds={rep['pose_holds']} "
          f"names={rep['distinct_names']} moving_names={rep['moving_names']} variants={rep['edited_variants']}" + (f" target={rep['target']} gap={rep['gap']}" if "target" in rep else ""))
    for s, v in rep["by_source"].items():
        print(f"  {s:<12} instances={v['instances']} distinct_motion={v['distinct_motion']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
