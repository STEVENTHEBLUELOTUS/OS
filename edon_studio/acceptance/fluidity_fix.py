"""Smooth top-4 rank-boundary jumps in a rig's weights (V9.7; for "Sofia should move fluid like the elder").

  python3 -I acceptance/fluidity_fix.py RIG.glb OUT.glb [--json REPORT.json] [--radius 0.06]
                                         [--clips A,B] [--deform-fps 10] [--include-fingers]

Plain top-4 (edon_fit_rig.top4 "plain") keeps the four largest weights, so where a fifth bone overtakes the fourth the
fourth switches off in one step between neighbouring vertices. The stored weights no longer hold the fifth bone, so
the rig cannot be re-cut with "continuous" from the file alone. This tool rebuilds the fade near those steps only:
1. find the rank-boundary drops (fluidity_audit.drops: a bone on one vertex, absent on a neighbour that uses all four
   slots) on the welded mesh (UV-seam copies share one set of weights);
2. take the vertices within --radius (a fraction of the height, turned into edge hops with the median edge
   length) of them, leaving out rigid vertices (one bone) and, unless --include-fingers, any vertex with finger
   weight;
3. relax the weights there, 3 steps per hop (each vertex moves toward the mean of its neighbours, halfway at the
   drops and less with every hop away from them; vertices outside the band stay fixed, so no new step or kink);
4. cut the band back to four bones with continuous top-4 (the fifth weight is subtracted, so bones fade to 0).
Only JOINTS_0 / WEIGHTS_0 bytes change. The result is written only when every gate passes: fewer or smaller jumps,
no deformation metric worse by more than 1% in any audited clip, no more folded triangles or over-stretched edges,
the rest pose unchanged, and no byte outside the weight ranges changed. Without --radius it tries 0.04, 0.06 and
0.09 of the height, gates each, and writes the passing one with the lowest transform disagreement.
Exit codes: 0 PASS (written), 2 usage, 3 a gate failed or the file is not a 4-slot skinned GLB (nothing written),
4 nothing to fix (no rank-boundary drops; nothing written).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_anim as ea  # noqa: E402
import edon_fit_rig as fr  # noqa: E402
import finger_donor as fd  # noqa: E402
import fluidity_audit as fa  # noqa: E402
from edon_gltf_fix import read_glb  # noqa: E402

VERSION = "9.7"
WORSE_TOL = 1.01                      # a deformation metric may not grow by more than 1%
AUTO_RADII = (0.04, 0.06, 0.09)       # band radius, fraction of the height (calibrated on tests/anim_synth.py)
MAX_HOPS = 16
DEFORM_KEYS = ("disagreement_p99", "crease_top1_share", "crease_max_deg", "strain_p99")


class FixError(Exception):
    pass


def band_of(seeds, E, n, hops, exclude):
    """Hop level of every vertex within hops edges of the seeds (0 = a seed, -1 = outside), excluded ones outside."""
    level = np.full(n, -1, np.int64)
    level[seeds] = 0
    for h in range(1, hops + 1):
        on = level >= 0
        grow = on[E[:, 0]] | on[E[:, 1]]
        new = np.unique(E[grow].ravel())
        new = new[level[new] < 0]
        level[new] = h
    level[exclude] = -1
    return level


def relax(Ww, E, level, hops, iters, lam=0.5):
    """Each band vertex moves toward its neighbours' mean, iters times; the step fades from lam at the drops to 0
    past the band's edge, so the relaxed weights meet the untouched ones without a new kink."""
    D = Ww.copy()
    band = level >= 0
    rows = np.flatnonzero(band)
    if not len(rows):
        return D
    Eb = E[band[E[:, 0]] | band[E[:, 1]]]
    deg = np.bincount(Eb.ravel(), minlength=len(D)).astype(float)
    step = (lam * (1.0 - level[rows] / (hops + 1.0)))[:, None]
    for _ in range(iters):
        S = np.zeros_like(D)
        np.add.at(S, Eb[:, 0], D[Eb[:, 1]])
        np.add.at(S, Eb[:, 1], D[Eb[:, 0]])
        D[rows] = (1 - step) * D[rows] + step * S[rows] / np.maximum(deg[rows], 1)[:, None]
    return D


def _deform(rep):
    return {c["name"]: c for c in rep["deform"]["per_clip"]}


def gates(before, after, rest_shift, height, outside):
    rb0, rb1 = before["skin"]["rank_boundary"], after["skin"]["rank_boundary"]
    g = {}
    j0, j1 = rb0["median_jump"] or 0.0, rb1["median_jump"] or 0.0
    big0, big1 = rb0["drops_with_jump_ge_0.05"], rb1["drops_with_jump_ge_0.05"]
    g["jumps"] = (rb1["drops"] < rb0["drops"] or j1 < j0) and big1 <= big0
    d0, d1 = _deform(before), _deform(after)
    worse = []
    for name, a in d0.items():
        b = d1.get(name)
        for k in DEFORM_KEYS:
            if a.get(k) is not None and b.get(k) is not None and b[k] > a[k] * WORSE_TOL + 1e-6:
                worse.append(f"{name}: {k} {a[k]} -> {b[k]}")
        for k in ("inverted_triangles", "collapsed_triangles", "edges_stretched_over_25pct"):
            if b[k] > a[k]:
                worse.append(f"{name}: {k} {a[k]} -> {b[k]}")
    g["deformation_not_worse"] = not worse
    g["rest_pose"] = rest_shift <= 1e-4 * height
    g["weights_only"] = outside == 0
    return g, worse


def _rest(rig):
    return rig.deform(rig.blend(rig.skin_mats(rig.world(rig.t0[None], rig.q0[None], rig.s0[None]))), rig.P)[0]


def fix(raw, radius=None, clips=None, deform_fps=10, include_fingers=False):
    """Returns (report, out_bytes or None). radius: band radius as a fraction of the height; None tries AUTO_RADII
    and keeps the passing one with the lowest transform disagreement (each try is gated on its own)."""
    rig = ea.Rig(raw)
    if rig.W.shape[1] != 4:
        raise FixError(f"{rig.W.shape[1]} weight slots per vertex: only 4-slot (JOINTS_0 only) rigs are handled")
    topo = fa.topology(rig)
    inv, n, E, l0 = topo["inv"], topo["n"], topo["E"], topo["l0"]
    Ww = fa.dense_weights(rig)[topo["rep"]]
    A, B, _ = fa.drops(Ww, E, 4)
    rep = {"tool": "fluidity_fix", "version": VERSION, "include_fingers": include_fingers,
           "rank_boundary_drops": int(len(A)), "tries": []}
    if not len(A):
        rep["result"] = "NOTHING TO FIX: no rank-boundary drops"
        return rep, None
    rigid = Ww.max(1) >= 0.999
    finger = np.zeros(n, bool)
    if not include_fingers:
        cols = [k for k, nm in enumerate(rig.joint_names) if any(p in nm.lower() for p in fr.FINGER_PARTS)]
        if cols:
            finger = (Ww[:, cols] > fa.NZ).any(1)
    seeds = np.unique(np.r_[A, B])
    edge = float(np.median(l0))
    kw = {"clips": clips, "deform_fps": deform_fps}
    before = fa.audit(raw, rig=rig, **kw)
    rest0 = _rest(rig)
    g0, blob0 = read_glb(raw)
    best = None
    for r in ([radius] if radius else AUTO_RADII):
        hops = int(min(MAX_HOPS, max(1, math.ceil(r * rig.height / max(edge, 1e-9)))))
        level = band_of(seeds, E, n, hops, rigid | finger)
        band = level >= 0
        D = relax(Ww, E, level, hops, 3 * hops)
        Jb, Wb = fr.top4(np.pad(D[band], ((0, 0), (0, max(0, 5 - D.shape[1])))), "continuous")
        rows = np.flatnonzero(band[inv])                        # original vertices (all UV-seam copies)
        slot = np.searchsorted(np.flatnonzero(band), inv[rows])
        J_all, W_all = rig.J.copy(), rig.W.copy()
        J_all[rows], W_all[rows] = Jb[slot], Wb[slot]
        blob = bytearray(blob0)
        for p in rig.prims:
            at = p["attributes"]
            s, c = p["start"], p["count"]
            fd.encode(g0, at["JOINTS_0"], J_all[s:s + c], blob)
            fd.encode(g0, at["WEIGHTS_0"], W_all[s:s + c], blob)
        out = fd.patch_bin(raw, bytes(blob))
        outside = fd.changed_outside(raw, out, g0)
        r2 = ea.Rig(out)
        after = fa.audit(out, rig=r2, **kw)
        rest_shift = float(np.abs(rest0 - _rest(r2)).max())
        gate, worse = gates(before, after, rest_shift, rig.height, outside)
        t = {"radius_frac": r, "hops": hops, "iters": 3 * hops, "band_welded_vertices": int(band.sum()),
             "vertices_rewritten": int(len(rows)), "rest_shift_m": fa._r(rest_shift, 7),
             "bytes_changed_outside_weights": outside, "after": _summary(after), "worse": worse, "gates": gate,
             "result": "PASS" if all(gate.values()) else "FAIL"}
        rep["tries"].append(t)
        dis = after["deform"]["summary"]["disagreement_p99_max"]
        if t["result"] == "PASS" and (best is None or dis < best[0] - 1e-9):
            best = (dis, t, out)
    rep.update({"median_edge_m": fa._r(edge, 5), "excluded_rigid": int((rigid & ~finger).sum()),
                "excluded_finger": int(finger.sum()), "before": _summary(before)})
    if best is None:
        rep["result"] = "FAIL"
        rep["chosen"] = None
        return rep, None
    rep["result"], rep["chosen"] = "PASS", best[1]["radius_frac"]
    rep.update({k: best[1][k] for k in ("hops", "iters", "vertices_rewritten", "rest_shift_m",
                                        "bytes_changed_outside_weights", "after", "gates", "worse")})
    return rep, best[2]


def _summary(r):
    rb, d = r["skin"]["rank_boundary"], r["deform"]["summary"]
    return {"rank_boundary": {k: rb[k] for k in ("drops", "median_jump", "median_jump_ratio",
                                                 "drops_with_jump_ge_0.05", "inferred_top4")},
            "weight_steps_p99": r["skin"]["weight_steps"]["p99"],
            "deform": {k: d[k] for k in ("disagreement_p99_max", "crease_top1_share_mean", "crease_max_deg",
                                         "strain_p99_max", "inverted_triangles_max")},
            "per_clip": [{k: c[k] for k in ("name",) + DEFORM_KEYS} for c in r["deform"]["per_clip"]]}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2 or a[0].startswith("-") or a[1].startswith("-"):
        print(__doc__)
        return 2
    opt = (lambda k, d=None: a[a.index(k) + 1] if k in a else d)
    clips = opt("--clips")
    try:
        rad = opt("--radius")
        rep, out = fix(Path(a[0]).read_bytes(), radius=float(rad) if rad else None,
                       clips=clips.split(",") if clips else None, deform_fps=float(opt("--deform-fps", 10)),
                       include_fingers="--include-fingers" in a)
    except (FixError, ea.AnimError, ValueError, KeyError, IndexError) as e:
        print(f"FLUIDITY FIX ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    rep["input"], rep["output"] = Path(a[0]).name, Path(a[1]).name if out is not None else None
    if opt("--json"):
        Path(opt("--json")).write_text(json.dumps(rep, indent=1))
    if out is None and rep["result"].startswith("NOTHING"):
        print(f"FLUIDITY FIX {rep['input']}: {rep['result']} (nothing written)")
        return 4
    b = rep["before"]
    for t in rep["tries"]:
        f = t["after"]
        print(f"FLUIDITY FIX {rep['input']} radius {t['radius_frac']} ({t['hops']} hops): {t['result']}; "
              f"{t['vertices_rewritten']} vertices; jump median {b['rank_boundary']['median_jump']} -> "
              f"{f['rank_boundary']['median_jump']}; disagreement p99 {b['deform']['disagreement_p99_max']} -> "
              f"{f['deform']['disagreement_p99_max']}; crease share {b['deform']['crease_top1_share_mean']} -> "
              f"{f['deform']['crease_top1_share_mean']}" + ("" if t["result"] == "PASS" else
                                                            "; worse: " + "; ".join(t["worse"][:3])))
    print(f"FLUIDITY FIX {rep['input']}: {rep['result']}" + (f" (radius {rep['chosen']} written)" if out else
                                                            " (nothing written)"))
    if out is None:
        return 3
    Path(a[1]).write_bytes(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
