"""Cloth IPC check (V9.10.4, Round 2): a fitted garment against its body at rest and in sampled clip frames, with the
IPC Toolkit's geometry queries (ipctk 1.6.2, MIT licence).

  python -I acceptance/cloth_ipc_check.py FITTED.glb [--garment NAME] [--clips A,B] [--fps 5] [--max-frames 24]
          [--dhat-frac 0.002] [--threads 1] [--json REPORT.json]

FITTED.glb is Garment Studio's output: the body with the garment as a second skinned mesh node on the same skin (the
body culled where the garment covers it). --garment names the garment's mesh (default: the smaller skinned mesh). The
Python that runs it needs numpy, scipy and ipctk (pip install ipctk); without ipctk it exits 4.

Every frame is posed with edon_anim (the posing Garment Studio uses); both meshes are welded by position (their UV
seams would read as crossings) and ipctk answers:
  - crossings: body edges through garment triangles and garment edges through body triangles, counted pair by pair
    (ipctk's hash-grid broad phase with a two-patch filter, then is_edge_intersecting_triangle), and checked against
    ipctk.has_intersections on the same two-patch mesh;
  - self-crossings: garment edges through the garment's own triangles (elements that share a vertex are skipped);
  - contact: the body-garment pairs closer than dhat (default 0.2% of the body's height) and the smallest distance,
    in frames without crossings.
Gate: PASS when no sampled frame (rest or pose) has a body-garment crossing or a garment self-crossing.
This is a discrete check of the sampled frames with IPC's geometry. It is not an IPC cloth simulation, and the
motion between frames (continuous collision) is not tested.
Exit codes: 0 PASS, 3 FAIL or unreadable input, 2 usage, 4 ipctk not importable.
"""
from __future__ import annotations

import collections
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_anim as ea  # noqa: E402

VERSION = "9.10.4"
DHAT_FRAC = 0.002
WELD_TOL = 1e-6


class IpcError(Exception):
    pass


def _ipctk():
    try:
        import ipctk
    except ImportError as e:                      # the check needs the library; nothing is guessed without it
        raise ImportError(f"ipctk is not importable ({e}); pip install ipctk") from e
    return ipctk


def _mesh_key(g, i):
    """The name skinned_meshes() gives node i."""
    nd = g["nodes"][i]
    return nd.get("name") or g["meshes"][nd["mesh"]].get("name") or f"mesh{nd['mesh']}"


def _node_of(raw, key):
    g, _ = ea.read_glb(raw)
    for i, nd in enumerate(g.get("nodes", [])):
        if "mesh" in nd and "skin" in nd and _mesh_key(g, i) == key:
            return i
    raise IpcError(f"no skinned mesh named {key!r}")


def skinned_meshes(raw):
    """Every mesh node with a skin: name -> (P, F, J, W) as stored (bind space), primitives stacked."""
    g, blob = ea.read_glb(raw)
    out = {}
    for i, nd in enumerate(g.get("nodes", [])):
        if "mesh" not in nd or "skin" not in nd:
            continue
        m = g["meshes"][nd["mesh"]]
        P, F, J, W, base = [], [], [], [], 0
        for pr in m["primitives"]:
            at = pr.get("attributes", {})
            if pr.get("mode", 4) != 4 or "POSITION" not in at or "JOINTS_0" not in at:
                continue
            p = ea.accessor(g, blob, at["POSITION"])
            f = (ea.accessor(g, blob, pr["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in pr
                 else np.arange(len(p)).reshape(-1, 3))
            P.append(p)
            F.append(f + base)
            J.append(ea.accessor(g, blob, at["JOINTS_0"]).astype(np.int64))
            W.append(ea.accessor(g, blob, at["WEIGHTS_0"]))
            base += len(p)
        if P:
            Wm = np.vstack(W)
            s = Wm.sum(1, keepdims=True)
            out[_mesh_key(g, i)] = (
                np.vstack(P), np.vstack(F), np.vstack(J), Wm / np.where(s > 0, s, 1.0))
    return out


def weld_mesh(P, F, tol=WELD_TOL):
    """(representative vertex per welded position, welded faces without degenerate ones)."""
    inv, n = ea.weld(P, tol)
    rep = np.zeros(n, np.int64)
    rep[inv[::-1]] = np.arange(len(inv))[::-1]
    Fw = inv[F]
    ok = (Fw[:, 0] != Fw[:, 1]) & (Fw[:, 1] != Fw[:, 2]) & (Fw[:, 2] != Fw[:, 0])
    return rep, Fw[ok]


class Pair:
    """A body and a garment as one two-patch collision mesh (welded, int32, as ipctk wants it)."""

    def __init__(self, body_F, garment_F, nb, ng):
        self.nb, self.ng = nb, ng
        self.F = np.vstack([body_F, garment_F + nb]).astype(np.int32)
        self.E = ea.edges_of(self.F).astype(np.int32)
        self.gF = garment_F.astype(np.int32)
        self.gE = ea.edges_of(garment_F).astype(np.int32)
        self.patch = np.r_[np.zeros(nb, np.int32), np.ones(ng, np.int32)]


def _crossings(ipctk, V, E, F, flt=None):
    """Edge-triangle crossings (edge id, face id) among the broad phase's candidates; pairs sharing a vertex skipped."""
    bp = ipctk.HashGrid()
    if flt is not None:
        bp.can_vertices_collide = flt
    bp.build(V, E, F, 0.0)
    hits = []
    for c in bp.detect_edge_face_candidates():
        a, b = E[c.edge_id]
        t = F[c.face_id]
        if a in t or b in t:
            continue
        if ipctk.is_edge_intersecting_triangle(V[a], V[b], V[t[0]], V[t[1]], V[t[2]]):
            hits.append((int(c.edge_id), int(c.face_id)))
    return hits


def check_frame(ipctk, pair, Xb, Xg, dhat):
    """One frame: body-garment crossings, garment self-crossings, contact pairs within dhat and the smallest distance
    (None when the frame has crossings). Xb, Xg: welded vertex positions of the body and the garment."""
    V = np.asfortranarray(np.vstack([Xb, Xg]).astype(np.float64))
    flt = ipctk.make_vertex_patches_filter(pair.patch)
    hits = _crossings(ipctk, V, pair.E, pair.F, flt)
    mesh = ipctk.CollisionMesh(V, pair.E, pair.F)
    mesh.can_collide = flt
    agrees = bool(ipctk.has_intersections(mesh, V)) == bool(hits)
    Vg = np.asfortranarray(Xg.astype(np.float64))
    self_hits = _crossings(ipctk, Vg, pair.gE, pair.gF)
    contact, dmin = None, None
    if not hits:
        col = ipctk.NormalCollisions()
        col.build(mesh, V, dhat)
        contact = int(len(col))
        # ipctk returns the squared distance (a 5 mm gap reads 2.5e-05; test_cloth_ipc_v9104)
        dmin = float(np.sqrt(col.compute_minimum_distance(mesh, V))) if len(col) else None
    body_v = []
    for e, f in hits:
        ev, fv = pair.E[e], pair.F[f]
        body_v.append(int(ev[0]) if ev[0] < pair.nb else int(fv[0]))
    return {"crossings": len(hits), "self_crossings": len(self_hits), "has_intersections_agrees": agrees,
            "contact_pairs": contact, "min_distance_m": None if dmin is None else round(dmin, 6)}, body_v


def check(raw, garment=None, clips=None, fps=5.0, max_frames=24, dhat_frac=DHAT_FRAC, threads=1):
    ipctk = _ipctk()
    ipctk.set_num_threads(int(threads))
    meshes = skinned_meshes(raw)
    if garment is not None and garment in meshes and len(meshes) > 1:
        # the body is the largest skinned mesh that is not the garment (Round 3: a jumpsuit outnumbered the culled
        # hero, and the largest-mesh rule took it for the body)
        body_name = max((k for k in meshes if k != garment), key=lambda k: len(meshes[k][0]))
        rig = ea.Rig(raw, mesh=_node_of(raw, body_name))
    else:
        rig = ea.Rig(raw)
        body_name = _mesh_key(rig.g, rig.mesh_node)
    others = {k: v for k, v in meshes.items() if k != body_name}
    if not others:
        raise IpcError("no garment mesh: the file has one skinned mesh")
    if garment is None:
        garment = min(others, key=lambda k: len(others[k][0]))
    if garment not in others:
        raise IpcError(f"no skinned mesh named {garment!r} (have {sorted(others)})")
    gP, gF, gJ, gW = others[garment]
    if gJ.shape[1] < rig.J.shape[1]:
        gJ = np.pad(gJ, ((0, 0), (0, rig.J.shape[1] - gJ.shape[1])))
        gW = np.pad(gW, ((0, 0), (0, rig.J.shape[1] - gW.shape[1])))
    brep, bF = weld_mesh(rig.P, rig.F)
    grep_, gFw = weld_mesh(gP, gF)
    pair = Pair(bF, gFw, len(brep), len(grep_))
    H = rig.height
    dhat = dhat_frac * H
    names = rig.joint_names
    bdom = rig.J[np.arange(len(rig.J)), rig.W.argmax(1)][brep]
    where = collections.Counter()
    rest, bv = check_frame(ipctk, pair, rig.P[brep], gP[grep_], dhat)
    where.update(names[bdom[v]] for v in bv)
    rest_where = dict(collections.Counter(names[bdom[v]] for v in bv).most_common())
    wanted = None if clips is None else set(clips)
    per_clip, frames = [], 0
    worst = {"crossings": 0, "self_crossings": 0}
    for clip in rig.clips:
        if wanted is not None and clip.name not in wanted:
            continue
        times = rig.frames(clip, fps, lo=2, hi=max_frames)
        _, Mj = rig.pose(clip, times)
        Xb = rig.deform(rig.blend(Mj, idx=brep), rig.P[brep])
        Xg = rig.deform(rig.blend(Mj, J=gJ[grep_], W=gW[grep_]), gP[grep_])
        rows = []
        for t in range(len(times)):
            r, bv = check_frame(ipctk, pair, Xb[t], Xg[t], dhat)
            where.update(names[bdom[v]] for v in bv)
            rows.append(r)
        frames += len(rows)
        dm = [r["min_distance_m"] for r in rows if r["min_distance_m"] is not None]
        row = {"name": clip.name, "frames": len(rows),
               "frames_crossing": sum(r["crossings"] > 0 for r in rows),
               "max_crossings": max(r["crossings"] for r in rows),
               "frames_self_crossing": sum(r["self_crossings"] > 0 for r in rows),
               "max_self_crossings": max(r["self_crossings"] for r in rows),
               "min_distance_m": round(min(dm), 6) if dm else None,
               "has_intersections_agrees": all(r["has_intersections_agrees"] for r in rows)}
        worst["crossings"] = max(worst["crossings"], row["max_crossings"])
        worst["self_crossings"] = max(worst["self_crossings"], row["max_self_crossings"])
        per_clip.append(row)
    if wanted is not None and len(per_clip) != len(wanted):
        missing = sorted(wanted - {c["name"] for c in per_clip})
        raise IpcError(f"clips not in the file: {missing}")
    totals = {"frames": frames + 1,
              "frames_crossing": int(rest["crossings"] > 0) + sum(c["frames_crossing"] for c in per_clip),
              "frames_self_crossing": int(rest["self_crossings"] > 0) + sum(c["frames_self_crossing"] for c in per_clip),
              "clips_crossing": sum(c["frames_crossing"] > 0 for c in per_clip),
              "max_crossings_in_a_pose": worst["crossings"], "max_self_crossings_in_a_pose": worst["self_crossings"],
              "has_intersections_agrees": rest["has_intersections_agrees"] and all(
                  c["has_intersections_agrees"] for c in per_clip)}
    ok = totals["frames_crossing"] == 0 and totals["frames_self_crossing"] == 0
    return {"tool": "cloth_ipc_check", "version": VERSION, "library": f"ipctk {getattr(ipctk, '__version__', '?')}",
            "input_sha256": hashlib.sha256(raw).hexdigest(), "body": body_name, "garment": garment,
            "welded_vertices": {"body": pair.nb, "garment": pair.ng},
            "faces": {"body": int(len(bF)), "garment": int(len(gFw))},
            "dhat_m": round(dhat, 5), "fps": fps, "max_frames_per_clip": max_frames, "threads": int(threads),
            "rest": rest, "rest_crossings_by_body_joint": rest_where, "clips": per_clip, "totals": totals,
            "crossings_by_body_joint": dict(where.most_common()),
            "result": "PASS" if ok else "FAIL",
            "note": "discrete check of the sampled frames with ipctk's geometry queries; not an IPC cloth simulation; "
                    "the motion between frames is not tested"}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in (
        "--garment", "--clips", "--fps", "--max-frames", "--dhat-frac", "--threads", "--json"))]
    if len(pos) != 1:
        print(__doc__)
        return 2

    def opt(k, d=None):
        return a[a.index(k) + 1] if k in a else d
    try:
        rep = check(Path(pos[0]).read_bytes(), garment=opt("--garment"),
                    clips=opt("--clips").split(",") if opt("--clips") else None, fps=float(opt("--fps", 5)),
                    max_frames=int(opt("--max-frames", 24)), dhat_frac=float(opt("--dhat-frac", DHAT_FRAC)),
                    threads=int(opt("--threads", 1)))
    except ImportError as e:
        print(f"CLOTH IPC: {e}")
        return 4
    except (IpcError, ea.AnimError, OSError, ValueError) as e:
        print(f"CLOTH IPC: refused: {e}")
        return 3
    js = json.dumps(rep, indent=1)
    if opt("--json"):
        Path(opt("--json")).write_text(js)
    t = rep["totals"]
    print(f"CLOTH IPC {rep['garment']} on {rep['body']}: {rep['result']}; rest crossings {rep['rest']['crossings']}, "
          f"self {rep['rest']['self_crossings']}; poses: {t['frames_crossing']} of {t['frames']} frames crossing "
          f"({t['clips_crossing']} clips, at most {t['max_crossings_in_a_pose']} pairs), {t['frames_self_crossing']} "
          f"self-crossing; ipctk has_intersections agrees: {t['has_intersections_agrees']}")
    return 0 if rep["result"] == "PASS" else 3


if __name__ == "__main__":
    sys.exit(main())
