"""Animation certification ledger (V9.2.6): Tier 1 numeric status per clip, keyed by file SHA-256 + clip.

Tier 1 (pre-registered, docs/evidence/v926/neural/PREREGISTRATION_V926.md section 4): the file passes
Blender acceptance AND has 0 Khronos errors AND the clip gets SCREEN_PASS from the V9.2 deformation screen.
Lab clips (fight lab, sport lab) must also pass their own pre-registered gates and the export round trip.
Tier 2 (human visual sign-off) and Tier 3 (engine/device playback) are recorded as not done (None).

usage: python3 acceptance/cert_ledger.py CONFIG.json OUT.json [--csv OUT.csv]

CONFIG: {"target": 4000, "files": [{"label", "glb", "acceptance", "khronos", "screen",
         "roundtrip" (optional), "labs": {clip: report.json} (optional), "roundtrip_clips": [clip] (optional:
         exported clips without a lab that still need the round trip), "sources": {clip: kind} (optional)}]}
"""
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_gltf_fix as gf  # noqa: E402


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def clip_names(glb_path):
    g, _ = gf.read_glb(Path(glb_path).read_bytes())
    return [a.get("name") for a in g.get("animations", [])]


def khronos_counts(text):
    m = re.search(r"errors\s+(\d+)\s+warnings\s+(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def acceptance_ok(acc, glb_path, sha):
    """File-level Blender acceptance: imported, no error, every sampled action finite."""
    for f in acc.get("files", []):
        if f.get("sha256") == sha or Path(f.get("path", "")).name == Path(glb_path).name and f.get("sha256") is None:
            acts = f.get("actions", [])
            ok = bool(f.get("imported")) and f.get("error") is None and bool(acts) and all(
                a.get("error") is None and a.get("nan_vertices", 1) == 0 for a in acts)
            return ok, None if ok else "Blender acceptance failed for the file"
    return False, "file not in the Blender acceptance report"


def screen_status(screen):
    """{clip: (status, flags)} from either the single-mesh V9.2 report (list) or the multipart merge (dict)."""
    clips = screen.get("clips", [])
    if isinstance(clips, dict):
        return {n: (c.get("status"), c.get("flags") or []) for n, c in clips.items()}
    return {c.get("name"): (c.get("status"), c.get("flags") or []) for c in clips}


def armature_suffix(clips, actions):
    """Blender names an imported action '<clip>_<armature>': recover the armature part."""
    cnt = Counter()
    for a in actions:
        best = max((c for c in clips if a.startswith(c + "_")), key=len, default=None)
        if best:
            cnt[a[len(best) + 1:]] += 1
    return cnt.most_common(1)[0][0] if cnt else None


def lab_ok(report):
    if not report.get("all_gates_pass", False):
        failed = [k for k, g in report.get("gates", {}).items() if isinstance(g, dict) and g.get("pass") is False]
        return False, "lab gates failed: " + ", ".join(failed)
    return True, None


def build(config):
    rows, seen = [], set()
    for f in config["files"]:
        glb = f["glb"]
        sha = sha256(glb)
        names = clip_names(glb)
        acc = json.loads(Path(f["acceptance"]).read_text())
        acc_ok, acc_why = acceptance_ok(acc, glb, sha)
        k_err, k_warn = khronos_counts(Path(f["khronos"]).read_text())
        scr = screen_status(json.loads(Path(f["screen"]).read_text()))
        rt = {}
        if f.get("roundtrip"):
            summary = json.loads(Path(f["roundtrip"]).read_text())
            file_rows = [r for r in summary["rows"] if r.get("file") == Path(glb).name]
            suffix = armature_suffix(names, [r["clip"] for r in file_rows])
            for r in file_rows:
                rt[r["clip"]] = r
        else:
            suffix = None
        labs = {c: json.loads(Path(p).read_text()) for c, p in (f.get("labs") or {}).items()}
        sources = f.get("sources") or {}
        for clip in names:
            key = (sha, clip)
            if key in seen:
                continue
            seen.add(key)
            why = []
            if not acc_ok:
                why.append(acc_why)
            if k_err != 0:
                why.append(f"Khronos errors {k_err}")
            status, flags = scr.get(clip, (None, []))
            if status != "SCREEN_PASS":
                why.append(f"deformation screen {status or 'missing'}" + (f" ({', '.join(flags)})" if flags else ""))
            if clip in labs:
                ok, w = lab_ok(labs[clip])
                if not ok:
                    why.append(w)
            if clip in labs or clip in (f.get("roundtrip_clips") or []):
                r = rt.get(f"{clip}_{suffix}") or rt.get(clip)
                if r is None:
                    why.append("round trip missing")
                elif not r.get("passed"):
                    why.append(f"round trip failed ({r.get('max_vertex_error_m')} m)")
            rows.append({"file": f["label"], "glb": Path(glb).name, "sha256": sha, "clip": clip,
                         "source": sources.get(clip, "original"), "tier1": not why, "tier1_reasons": why,
                         "tier2": None, "tier3": None, "khronos": {"errors": k_err, "warnings": k_warn}})
    per_source = {}
    for r in rows:
        d = per_source.setdefault(r["source"], {"clips": 0, "tier1": 0})
        d["clips"] += 1; d["tier1"] += int(r["tier1"])
    target = int(config.get("target", 4000))
    t1 = sum(r["tier1"] for r in rows)
    return {"schema": "edon.cert_ledger.1", "target": target, "clips_listed": len(rows), "tier1": t1,
            "tier2": 0, "tier3": 0, "tier1_progress_pct": round(100.0 * t1 / target, 2), "per_source": per_source,
            "definition": "Tier 1 = Blender acceptance (file) + 0 Khronos errors (file) + V9.2 SCREEN_PASS (clip); "
                          "lab clips also need their lab gates and the export round trip", "rows": rows}


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    led = build(json.loads(Path(argv[1]).read_text()))
    Path(argv[2]).write_text(json.dumps(led, indent=1))
    if "--csv" in argv:
        with open(argv[argv.index("--csv") + 1], "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["file", "clip", "source", "tier1", "reasons", "sha256"])
            for r in led["rows"]:
                w.writerow([r["file"], r["clip"], r["source"], r["tier1"], "; ".join(r["tier1_reasons"]), r["sha256"]])
    print(json.dumps({k: led[k] for k in ("clips_listed", "tier1", "target", "tier1_progress_pct", "per_source")}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
