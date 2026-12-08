"""Deformation screen for multi-part characters (V9.2.6).

The V9.2 screen (edon_v92_qa.py, shipped in the V9.2.3 core) audits exactly one skinned mesh with one
primitive and refuses anything else. This splits a character into single-part GLBs that keep the
whole node hierarchy, skin, clips and BIN bytes, screens every part, and merges per clip: FLAGGED if
any part is flagged, ERROR if any part errored, peak stretch = max and min compression = min.

usage: python3 acceptance/screen_multipart.py QA_DIR FILE.glb OUT.json [screen options...]
QA_DIR holds edon_v92_qa.py and its helper modules. Screen options are passed through unchanged
(for example: --samples 17 --reference-joint pelvis).
"""
import copy
import json
import os
import runpy
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_gltf_fix as gf  # noqa: E402


def split_skinned_parts(data: bytes):
    """[(label, glb_bytes)], one per skinned mesh primitive; label = 'NodeName#primitive'."""
    g, b = gf.read_glb(data)
    parts = []
    for ni, node in enumerate(g["nodes"]):
        if "mesh" not in node or "skin" not in node:
            continue
        mesh = g["meshes"][node["mesh"]]
        for pi, prim in enumerate(mesh["primitives"]):
            h = copy.deepcopy(g)
            for n in h["nodes"]:
                n.pop("mesh", None)
                n.pop("skin", None)
            h["nodes"][ni]["mesh"] = 0
            h["nodes"][ni]["skin"] = node["skin"]
            h["meshes"] = [{"name": f"{mesh.get('name', 'mesh')}_p{pi}", "primitives": [copy.deepcopy(prim)]}]
            parts.append((f"{node.get('name', ni)}#{pi}", gf.write_glb(h, b)))
    return parts


WHOLE_CHARACTER_FLAGS = {"no_detected_body_local_temporal_motion"}


def merge_reports(reports):
    """reports: {part_label: edon_v92_qa report}. Returns {'clips': {name: merged}, 'parts': [...]}.

    Deformation flags (stretch, compression) flag the clip if ANY part has them. Whole-character flags
    ("no body-local motion") flag it only if EVERY part has them: an accessory rigidly attached to one
    bone does not move relative to the pelvis in a still pose, but the body does."""
    clips = {}
    for label, rep in reports.items():
        for c in rep["clips"]:
            m = clips.setdefault(c["name"], {"status": "SCREEN_PASS", "flagged_parts": [], "error_parts": [],
                                             "flags": set(), "whole_flags_by_part": {}, "parts_seen": 0,
                                             "peak_edge_stretch_p99": None, "min_edge_compression_p01": None,
                                             "worst_samples": {}})
            m["parts_seen"] += 1
            flags = set(c.get("flags") or [])
            whole = flags & WHOLE_CHARACTER_FLAGS
            local = flags - WHOLE_CHARACTER_FLAGS
            m["whole_flags_by_part"][label] = sorted(whole)
            if c["status"] == "ERROR":
                m["error_parts"].append(label)
            elif local:
                m["flagged_parts"].append(label)
            m["flags"].update(local)
            samples = c.get("samples") or []
            if samples and local:
                ws = max(samples, key=lambda x: x.get("edge_stretch_p99", 0))
                wc = min(samples, key=lambda x: x.get("edge_compression_p01", 1))
                m["worst_samples"][label] = {"max_stretch_time_s": ws.get("time_s"), "max_stretch": ws.get("edge_stretch_p99"),
                                             "min_compression_time_s": wc.get("time_s"), "min_compression": wc.get("edge_compression_p01")}
            s, k = c.get("peak_edge_stretch_p99"), c.get("min_edge_compression_p01")
            if s is not None:
                m["peak_edge_stretch_p99"] = s if m["peak_edge_stretch_p99"] is None else max(m["peak_edge_stretch_p99"], s)
            if k is not None:
                m["min_edge_compression_p01"] = k if m["min_edge_compression_p01"] is None else min(m["min_edge_compression_p01"], k)
    for m in clips.values():
        everywhere = set.intersection(*(set(v) for v in m["whole_flags_by_part"].values())) if m["whole_flags_by_part"] else set()
        m["flags"] = sorted(m["flags"] | everywhere)
        if everywhere and not m["flagged_parts"]:
            m["flagged_parts"] = sorted(m["whole_flags_by_part"])
        m["status"] = "ERROR" if m["error_parts"] else ("FLAGGED" if m["flags"] else "SCREEN_PASS")
        del m["whole_flags_by_part"]
    counts = {s: sum(1 for m in clips.values() if m["status"] == s) for s in ("SCREEN_PASS", "FLAGGED", "ERROR")}
    return {"clips": clips, "parts": sorted(reports), "counts": counts}


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    qa_dir, glb, out, extra = argv[0], argv[1], argv[2], argv[3:]
    sys.path.insert(0, qa_dir)
    qa = runpy.run_path(os.path.join(qa_dir, "edon_v92_qa.py"), run_name="edon_v92_qa")
    opts = {"samples": 9, "reference_joint_name": None}
    if "--samples" in extra:
        opts["samples"] = int(extra[extra.index("--samples") + 1])
    if "--reference-joint" in extra:
        opts["reference_joint_name"] = extra[extra.index("--reference-joint") + 1]
    reports, refused = {}, {}
    for label, blob in split_skinned_parts(Path(glb).read_bytes()):
        try:
            reports[label] = qa["audit"](blob, samples=opts["samples"], reference_joint_name=opts["reference_joint_name"])
        except ValueError as exc:                  # the auditor refuses a part: record, never skip silently
            refused[label] = str(exc)
    merged = merge_reports(reports)
    merged.update({"schema": "edon.deformation_screen.multipart.1", "file": os.path.basename(glb),
                   "refused_parts": refused, "options": opts,
                   "thresholds_are_screening_not_certification": True})
    Path(out).write_text(json.dumps(merged, indent=1))
    print(json.dumps({"counts": merged["counts"], "parts": len(merged["parts"]), "refused_parts": refused}))
    return 0 if not refused and not merged["counts"]["ERROR"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
