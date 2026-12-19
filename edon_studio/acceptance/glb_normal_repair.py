#!/usr/bin/env python3
"""Normal and degenerate-triangle repair for GLBs (V9.10.2; AgentGPT 12-19: Sigma's 138 animals are a release blocker:
repair or quarantine per asset).

Sigma's animal pack fails the Khronos validator on every file: zero-length normals (ACCESSOR_VECTOR3_NON_UNIT) on
the vertices of zero-area triangles. This tool writes a repaired COPY of each GLB (the input is never changed):
- triangles whose area is zero (below --area-eps, m^2) are dropped from the index list (they draw nothing);
- every normal that is not unit length gets the area-weighted normal of the kept triangles that use the vertex; a
  vertex no kept triangle uses gets (0, 1, 0) (it is no longer drawn); every other normal is renormalized;
- positions, colours, UVs, skins and animations keep their bytes; the new NORMAL and index data are appended to the
  BIN chunk as new buffer views (with their ARRAY_BUFFER / ELEMENT_ARRAY_BUFFER targets).
Then each copy is validated with the Khronos glTF validator (tools/node/validate.mjs) when Node and the validator are
installed: errors 0 -> REPAIRED, else QUARANTINED with the remaining error codes (and the copy is moved under
quarantine/). Without the validator the status is UNVALIDATED, never REPAIRED.

    python3 -I acceptance/glb_normal_repair.py IN_DIR_OR_GLB... --out OUT_DIR [--report REPORT.json] [--no-validate]
Exit 0 every file REPAIRED (or already clean); 3 any QUARANTINED; 4 any UNVALIDATED; 2 usage/IO error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from edon_fit_rig import FitRigError, accessor  # noqa: E402
from edon_gltf_fix import read_glb, write_glb  # noqa: E402

VALIDATE = Path(__file__).resolve().parent.parent / "tools" / "node" / "validate.mjs"
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def repair_bytes(raw: bytes, area_eps: float = 1e-12) -> tuple:
    """(new GLB bytes, stats). Raises ValueError for GLBs it cannot rewrite safely."""
    g, blob = read_glb(raw)
    if blob is None:
        raise ValueError("no BIN chunk")
    bufs = g.get("buffers", [])
    if not bufs or "uri" in bufs[0]:
        raise ValueError("buffer 0 must be the embedded BIN buffer")
    new = bytearray(blob)
    views = g.setdefault("bufferViews", [])
    accs = g.setdefault("accessors", [])
    st = {"primitives": 0, "triangles_before": 0, "triangles_after": 0, "degenerate_dropped": 0,
          "normals_fixed": 0, "normals_unused_set_up": 0, "normals_renormalized": 0}

    def add_view(data: bytes, target: int) -> int:
        while len(new) % 4:
            new.append(0)
        views.append({"buffer": 0, "byteOffset": len(new), "byteLength": len(data), "target": target})
        new.extend(data)
        return len(views) - 1

    for m in g.get("meshes", []):
        for p in m.get("primitives", []):
            at = p.get("attributes", {})
            if p.get("mode", 4) != 4 or "POSITION" not in at or "NORMAL" not in at:
                continue
            if any("sparse" in accs[a] for a in list(at.values()) + ([p["indices"]] if "indices" in p else [])):
                raise ValueError("sparse accessors are not rewritten")
            st["primitives"] += 1
            P = accessor(g, blob, at["POSITION"])
            N = accessor(g, blob, at["NORMAL"])
            F = (accessor(g, blob, p["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in p
                 else np.arange(len(P), dtype=np.int64).reshape(-1, 3))
            cr = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
            area = np.linalg.norm(cr, axis=1) / 2.0
            keep = area >= area_eps
            st["triangles_before"] += len(F)
            st["triangles_after"] += int(keep.sum())
            st["degenerate_dropped"] += int((~keep).sum())
            Fk = F[keep]
            acc = np.zeros_like(P)
            for k in range(3):
                np.add.at(acc, Fk[:, k], cr[keep])              # area-weighted (|cross| = 2 x area)
            ln = np.linalg.norm(N, axis=1)
            bad = ~np.isfinite(ln) | (np.abs(ln - 1.0) > 1e-3)
            weak = ln < 0.5
            used = np.zeros(len(P), bool)
            used[Fk.ravel()] = True
            an = np.linalg.norm(acc, axis=1)
            Nn = np.where(ln[:, None] > 1e-12, N / np.where(ln > 1e-12, ln, 1.0)[:, None], 0.0)
            fix = (weak | ~np.isfinite(ln)) & used & (an > 0)
            Nn[fix] = acc[fix] / an[fix, None]
            up = (weak | ~np.isfinite(ln)) & ~fix
            Nn[up] = [0.0, 1.0, 0.0]
            st["normals_fixed"] += int(fix.sum())
            st["normals_unused_set_up"] += int(up.sum())
            st["normals_renormalized"] += int((bad & ~weak & np.isfinite(ln)).sum())
            nv = add_view(Nn.astype("<f4").tobytes(), ARRAY_BUFFER)
            accs.append({"bufferView": nv, "componentType": 5126, "count": len(Nn), "type": "VEC3"})
            at["NORMAL"] = len(accs) - 1
            if (~keep).any() or "indices" not in p:
                big = len(P) > 65535
                iv = add_view(Fk.astype("<u4" if big else "<u2").ravel().tobytes(), ELEMENT_ARRAY_BUFFER)
                accs.append({"bufferView": iv, "componentType": 5125 if big else 5123, "count": int(Fk.size),
                             "type": "SCALAR"})
                p["indices"] = len(accs) - 1
    while len(new) % 4:
        new.append(0)
    bufs[0]["byteLength"] = len(new)
    # targets on views that only vertex attributes (or only indices) read: clears the validator's hints
    roles = {}
    for m in g.get("meshes", []):
        for p in m.get("primitives", []):
            for a in p.get("attributes", {}).values():
                if "bufferView" in accs[a]:
                    roles.setdefault(accs[a]["bufferView"], set()).add(ARRAY_BUFFER)
            if "indices" in p and "bufferView" in accs[p["indices"]]:
                roles.setdefault(accs[p["indices"]]["bufferView"], set()).add(ELEMENT_ARRAY_BUFFER)
    other = set()
    for i, a in enumerate(accs):
        if "bufferView" in a and a["bufferView"] not in roles:
            other.add(a["bufferView"])
    for s_ in g.get("skins", []):
        if "inverseBindMatrices" in s_:
            other.add(accs[s_["inverseBindMatrices"]].get("bufferView"))
    for an_ in g.get("animations", []):
        for sm in an_.get("samplers", []):
            other.update({accs[sm["input"]].get("bufferView"), accs[sm["output"]].get("bufferView")})
    for v, rs in roles.items():
        if len(rs) == 1 and v not in other and "target" not in views[v]:
            views[v]["target"] = next(iter(rs))
    return write_glb(g, bytes(new)), st


def primitives(raw: bytes) -> list:
    """[(positions, normals, triangles)] of every triangle primitive with POSITION and NORMAL."""
    g, blob = read_glb(raw)
    out = []
    for m in g.get("meshes", []):
        for p in m.get("primitives", []):
            at = p.get("attributes", {})
            if p.get("mode", 4) != 4 or "POSITION" not in at or "NORMAL" not in at:
                continue
            P = accessor(g, blob, at["POSITION"])
            F = (accessor(g, blob, p["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in p
                 else np.arange(len(P), dtype=np.int64).reshape(-1, 3))
            out.append((P, accessor(g, blob, at["NORMAL"]), F))
    return out


def defects(raw: bytes, area_eps: float = 1e-12) -> dict:
    """Zero-area triangles drawn, and non-unit normals on drawn vertices (what the validator rejects)."""
    d = {"degenerate_triangles": 0, "non_unit_normals_drawn": 0}
    for P, N, F in primitives(raw):
        area = np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1) / 2.0
        d["degenerate_triangles"] += int((area < area_eps).sum())
        used = np.unique(F.ravel())
        ln = np.linalg.norm(N[used], axis=1)
        d["non_unit_normals_drawn"] += int((~np.isfinite(ln) | (np.abs(ln - 1.0) > 1e-3)).sum())
    return d


def same_drawn_geometry(raw_in: bytes, raw_out: bytes, area_eps: float = 1e-12) -> dict:
    """The repaired copy draws exactly the input's non-degenerate triangles (same corner positions, same order) and
    keeps every unit normal it had."""
    a, b = primitives(raw_in), primitives(raw_out)
    if len(a) != len(b):
        return {"ok": False, "reason": "primitive count changed"}
    for (P0, N0, F0), (P1, N1, F1) in zip(a, b):
        area = np.linalg.norm(np.cross(P0[F0[:, 1]] - P0[F0[:, 0]], P0[F0[:, 2]] - P0[F0[:, 0]]), axis=1) / 2.0
        F0k = F0[area >= area_eps]
        if F0k.shape != F1.shape or not np.array_equal(P0[F0k], P1[F1]):
            return {"ok": False, "reason": "drawn triangles changed"}
        ln = np.linalg.norm(N0, axis=1)
        unit = np.isfinite(ln) & (np.abs(ln - 1.0) <= 1e-3)
        if not np.allclose(N0[unit], N1[unit], atol=1e-6):
            return {"ok": False, "reason": "a unit normal changed"}
    return {"ok": True}


def validate(path: Path) -> dict:
    if not VALIDATE.exists() or shutil.which("node") is None:
        return {"ran": False, "reason": "node or tools/node/validate.mjs missing"}
    if not (VALIDATE.parent / "node_modules" / "gltf-validator").exists():
        return {"ran": False, "reason": "gltf-validator not installed (cd tools/node && npm install)"}
    r = subprocess.run(["node", str(VALIDATE), str(path)], capture_output=True, text=True, timeout=300)
    errors = warnings = None
    codes = {}
    for line in r.stdout.splitlines():
        parts = line.split()
        if "errors" in parts and "warnings" in parts:
            try:
                errors = int(parts[parts.index("errors") + 1])
                warnings = int(parts[parts.index("warnings") + 1])
            except (ValueError, IndexError):
                pass
        elif len(parts) >= 2 and parts[0] in ("E", "W", "I", "H"):
            codes[f"{parts[0]} {parts[1]}"] = codes.get(f"{parts[0]} {parts[1]}", 0) + 1
    return {"ran": errors is not None, "errors": errors, "warnings": warnings, "codes": codes,
            "exit": r.returncode, **({} if errors is not None else {"stdout_tail": r.stdout[-400:]})}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report")
    ap.add_argument("--area-eps", type=float, default=1e-12)
    ap.add_argument("--no-validate", action="store_true")
    a = ap.parse_args(argv)
    files = []
    for s in a.inputs:
        p = Path(s)
        files += sorted(p.glob("*.glb")) if p.is_dir() else [p]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for f in files:
        raw = f.read_bytes()
        row = {"file": f.name, "in_sha256": sha256(raw)}
        try:
            row["defects_before"] = defects(raw, a.area_eps)
            data, st = repair_bytes(raw, a.area_eps)
        except (ValueError, FitRigError) as e:
            row.update({"status": "QUARANTINED", "reason": f"not rewritten: {e}"})
            rows.append(row)
            continue
        dst = out / f.name
        dst.write_bytes(data)
        row.update(st)
        row["out_sha256"] = sha256(data)
        row["defects_after"] = defects(data, a.area_eps)
        row["same_drawn_geometry"] = same_drawn_geometry(raw, data, a.area_eps)
        own_ok = row["same_drawn_geometry"]["ok"] and not any(row["defects_after"].values())
        v = {"ran": False, "reason": "--no-validate"} if a.no_validate else validate(dst)
        row["validator"] = v
        if own_ok and v.get("ran") and v["errors"] == 0:
            row["status"] = "REPAIRED"
        elif own_ok and not v.get("ran"):
            row["status"] = "UNVALIDATED"
        else:
            q = out / "quarantine"
            q.mkdir(exist_ok=True)
            shutil.move(str(dst), str(q / f.name))
            row["status"] = "QUARANTINED"
            row["reason"] = ("repair changed drawn geometry or left defects" if not own_ok else
                             "validator errors remain: " + ", ".join(k for k in v["codes"] if k.startswith("E ")))
        rows.append(row)
    summary = {s: sum(1 for r in rows if r["status"] == s) for s in ("REPAIRED", "QUARANTINED", "UNVALIDATED")}
    tot = {k: sum(r.get(k, 0) for r in rows) for k in ("triangles_before", "triangles_after", "degenerate_dropped",
                                                       "normals_fixed", "normals_unused_set_up")}
    rep = {"tool": "glb_normal_repair", "files": len(rows), "summary": summary, "totals": tot, "rows": rows}
    if a.report:
        Path(a.report).write_text(json.dumps(rep, indent=1))
    print("NORMAL_REPAIR", json.dumps(summary), json.dumps(tot))
    if summary["QUARANTINED"]:
        return 3
    if summary["UNVALIDATED"]:
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
