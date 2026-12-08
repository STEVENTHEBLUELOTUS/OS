"""Leo weight lab (V9.2.10): per-part deformation metric, failure diagnosis and gated weight repair.

The metric is the V9.2 deformation screen's own (edon_v92_qa.audit): linear blend skinning of one
primitive, every clip sampled at `samples` evenly spaced times, joint motion compensated about the
reference joint, edge length / bind edge length per triangle edge; a clip is flagged when the 99th
percentile ratio exceeds 2.0 or the 1st percentile falls below 0.35. Pose sampling and skinning reuse
the screen's functions (QA_DIR on the path), so the verdicts match the screen.

usage (diagnose): python3 -I acceptance/weight_lab.py QA_DIR CHARACTER.glb MESH_NAME PRIMITIVE OUT.json
"""
import json
import math
import sys
from collections import Counter

import numpy as np

STRETCH_LIMIT, COMPRESSION_LIMIT = 2.0, 0.35


def load_qa(qa_dir):
    sys.path.insert(0, qa_dir)
    import edon_v92_qa as qa  # noqa: E402
    import edon_rig_transfer as r  # noqa: E402
    return qa, r


class PartModel:
    """One primitive of a skinned mesh with every clip's sampled skinning matrices precomputed."""

    def __init__(self, glb_bytes, mesh_name, prim_index, qa, r, samples=17, reference_joint="pelvis"):
        self.qa, self.r = qa, r
        j, b = r.split_glb(glb_bytes)
        self.j, self.b = j, b
        skin = j["skins"][0]
        ids = skin["joints"]
        nodes = j["nodes"]
        self.joint_names = [nodes[i].get("name") for i in ids]
        mi = next(i for i, n in enumerate(nodes) if "mesh" in n and j["meshes"][n["mesh"]].get("name") == mesh_name)
        prim = j["meshes"][nodes[mi]["mesh"]]["primitives"][prim_index]
        self.prim = prim
        a = prim["attributes"]
        self.P = qa.read(j, b, a["POSITION"]).astype(float)
        self.J = qa.read(j, b, a["JOINTS_0"]).astype(int)
        self.W = qa.read(j, b, a["WEIGHTS_0"]).astype(float)
        inv_bind = qa.read(j, b, skin["inverseBindMatrices"]).astype(float).reshape(-1, 4, 4).transpose(0, 2, 1)
        parents = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        root = [i for i in ids if parents.get(i) not in ids][0]
        refs = [i for i in ids if nodes[i].get("name") == reference_joint]
        if refs:
            root = refs[0]
        G0 = r._pose_globals(j, b)
        M = np.linalg.inv(G0[mi])
        self.height = float(np.ptp(self.P[:, 1]))
        tri = (qa.read(j, b, prim["indices"]).reshape(-1).astype(int) if "indices" in prim
               else np.arange(len(self.P))).reshape(-1, 3)
        self.tri = tri
        edges = np.unique(np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1), axis=0)
        mats0 = np.stack([M @ G0[n] @ inv_bind[k] for k, n in enumerate(ids)])
        base = self._skin(mats0, self.J, self.W)
        base_len = np.linalg.norm(base[edges[:, 0]] - base[edges[:, 1]], axis=1)
        keep = base_len > self.height * 1e-5
        self.edges, self.base_len = edges[keep], base_len[keep]
        self.clips = []                               # (name, [mats per sample])
        for ci, clip in enumerate(j.get("animations", [])):
            tracks, start, end = [], math.inf, -math.inf
            for ch in clip["channels"]:
                s = clip["samplers"][ch["sampler"]]
                t = qa.read(j, b, s["input"]).reshape(-1).astype(float)
                v = qa.read(j, b, s["output"]).astype(float)
                start, end = min(start, float(t[0])), max(end, float(t[-1]))
                tracks.append((ch["target"]["node"], ch["target"]["path"], t, v, s.get("interpolation", "LINEAR")))
            mats = []
            for time in np.linspace(start, end, samples):
                posed = [dict(n) for n in nodes]
                for ni, path, t, v, mode in tracks:
                    posed[ni][path] = qa.sample_track(t, v, mode, path, time).tolist()
                G = r._pose_globals({"nodes": posed}, b)
                corr = G0[root] @ np.linalg.inv(G[root])
                mats.append(np.stack([M @ (corr @ G[n]) @ inv_bind[k] for k, n in enumerate(ids)]))
            self.clips.append((clip.get("name", f"unnamed_{ci}"), np.stack(mats)))

    def _skin(self, mats, J, W):
        Ph = np.c_[self.P, np.ones(len(self.P))]
        out = np.zeros((len(self.P), 3))
        for c in range(J.shape[1]):
            out += W[:, c:c + 1] * np.einsum("vij,vj->vi", mats[J[:, c]], Ph)[:, :3]
        return out

    def ratios(self, mats, J, W):
        pos = self._skin(mats, J, W)
        return np.linalg.norm(pos[self.edges[:, 0]] - pos[self.edges[:, 1]], axis=1) / self.base_len

    def evaluate(self, J=None, W=None):
        """{clip: (stretch_p99_max, compression_p01_min, flagged)} for the given weights (default: current)."""
        J = self.J if J is None else J
        W = self.W if W is None else W
        out = {}
        for name, mats in self.clips:
            st, co = 0.0, math.inf
            for m in mats:
                rr = self.ratios(m, J, W)
                st, co = max(st, float(np.quantile(rr, .99))), min(co, float(np.quantile(rr, .01)))
            out[name] = (st, co, st > STRETCH_LIMIT or co < COMPRESSION_LIMIT)
        return out

    def diagnose(self, clip_names=None, J=None, W=None, top=12):
        """For each flagged clip: the worst sample and the bone pairs on edges beyond the limits."""
        J = self.J if J is None else J
        W = self.W if W is None else W
        dom = np.array([self.joint_names[J[i, int(np.argmax(W[i]))]] for i in range(len(self.P))])
        rep = {}
        for name, mats in self.clips:
            if clip_names and name not in clip_names:
                continue
            worst = None
            for si, m in enumerate(mats):
                rr = self.ratios(m, J, W)
                bad = np.flatnonzero((rr > STRETCH_LIMIT) | (rr < COMPRESSION_LIMIT))
                score = float(np.quantile(rr, .99)) - STRETCH_LIMIT, COMPRESSION_LIMIT - float(np.quantile(rr, .01))
                if worst is None or max(score) > max(worst[1]):
                    worst = (si, score, rr, bad)
            si, score, rr, bad = worst
            pairs = Counter(tuple(sorted((dom[a], dom[b]))) for a, b in self.edges[bad])
            rep[name] = {"sample": si, "stretch_p99": round(score[0] + STRETCH_LIMIT, 3),
                         "compression_p01": round(COMPRESSION_LIMIT - score[1], 3), "edges_beyond_limits": int(len(bad)),
                         "edges_total": int(len(rr)), "bone_pairs": {f"{a}|{b}": n for (a, b), n in pairs.most_common(top)}}
        return rep


def dense(J, W, n):
    D = np.zeros((len(J), n))
    for c in range(J.shape[1]):
        np.add.at(D, (np.arange(len(J)), J[:, c]), W[:, c])
    return D


def sparse4(D):
    """Top-4 influences per vertex, renormalised; empty slots get joint 0 and weight 0 (Khronos-clean)."""
    order = np.argsort(-D, axis=1)[:, :4]
    W = np.take_along_axis(D, order, axis=1)
    W[W < 1e-6] = 0.0
    W /= W.sum(axis=1, keepdims=True)
    J = np.where(W > 0, order, 0)
    return J.astype(int), W


def smooth(D, edges, zone, lam, iters, locked):
    """Laplacian smoothing of the weight rows of `zone` vertices (locked vertices never change)."""
    n = len(D)
    nbr = [[] for _ in range(n)]
    for a, b in edges:
        nbr[a].append(b); nbr[b].append(a)
    move = np.array([i for i in zone if not locked[i] and nbr[i]], dtype=int)
    D = D.copy()
    for _ in range(iters):
        avg = np.array([D[nbr[i]].mean(axis=0) for i in move]) if len(move) else np.zeros((0, D.shape[1]))
        D[move] = (1 - lam) * D[move] + lam * avg
    return D


def failing_vertices(model, clip_names, J, W):
    """Vertices on edges beyond the limits at any sample of the named clips."""
    out = set()
    for name, mats in model.clips:
        if name not in clip_names:
            continue
        for m in mats:
            rr = model.ratios(m, J, W)
            bad = (rr > STRETCH_LIMIT) | (rr < COMPRESSION_LIMIT)
            out.update(model.edges[bad].ravel().tolist())
    return out


def ring(model, verts, k):
    zone = set(verts)
    for _ in range(k):
        grow = set()
        for a, b in model.edges:
            if a in zone or b in zone:
                grow.update((int(a), int(b)))
        zone |= grow
    return zone


def search(model, fit_clips, locked, lams=(0.25, 0.5, 0.75, 1.0), iters=(1, 2, 4), rings=(0, 1, 2)):
    """Pick (lam, iters, ring) that minimises flagged fit clips, then total exceedance, without turning any
    currently passing clip (fit or not) into a failing one. Returns the trial log and the best candidate."""
    n = len(model.joint_names)
    D0 = dense(model.J, model.W, n)
    base = model.evaluate()

    def excess(ev, names):
        return sum(max(0.0, ev[c][0] - STRETCH_LIMIT) + max(0.0, COMPRESSION_LIMIT - ev[c][1]) for c in names)
    fail_v = failing_vertices(model, [c for c in fit_clips if base[c][2]], model.J, model.W)
    trials, best = [], None
    base_key = (sum(base[c][2] for c in fit_clips), excess(base, fit_clips))
    for k in rings:
        zone = ring(model, fail_v, k)
        for lam in lams:
            for it in iters:
                J, W = sparse4(smooth(D0, model.edges, zone, lam, it, locked))
                ev = model.evaluate(J, W)
                regress = [c for c in ev if not base[c][2] and ev[c][2]]
                key = (sum(ev[c][2] for c in fit_clips), excess(ev, fit_clips))
                trials.append({"ring": k, "lam": lam, "iters": it, "zone": len(zone), "fit_flagged": key[0],
                               "fit_excess": round(key[1], 4), "all_flagged": sum(v[2] for v in ev.values()),
                               "regressions": regress})
                if not regress and key < base_key and (best is None or key < best[0]):
                    best = (key, {"ring": k, "lam": lam, "iters": it}, J, W, ev)
    return {"base_fit_flagged": base_key[0], "base_fit_excess": round(base_key[1], 4),
            "base_all_flagged": sum(v[2] for v in base.values()), "zone_seed_vertices": len(fail_v),
            "trials": trials}, best


def coincident_locks(glb_bytes, mesh_name, prim_index, qa, r, tol=1e-5):
    """Vertices of the primitive that share a rest position with a vertex of any other primitive."""
    j, b = r.split_glb(glb_bytes)
    mine, others = None, []
    for m in j["meshes"]:
        for pi, p in enumerate(m["primitives"]):
            P = qa.read(j, b, p["attributes"]["POSITION"]).astype(float)
            if m.get("name") == mesh_name and pi == prim_index:
                mine = P
            else:
                others.append(P)
    other = np.concatenate(others) if others else np.zeros((0, 3))
    key = {tuple(np.round(p / tol).astype(np.int64)) for p in other}
    return np.array([tuple(np.round(p / tol).astype(np.int64)) in key for p in mine])


def main(argv):
    qa_dir, glb, mesh, prim, out = argv[1:6]
    qa, r = load_qa(qa_dir)
    model = PartModel(open(glb, "rb").read(), mesh, int(prim), qa, r)
    ev = model.evaluate()
    flagged = [n for n, v in ev.items() if v[2]]
    rep = {"part": f"{mesh}#{prim}", "vertices": len(model.P), "edges": len(model.edges), "clips": len(ev),
           "flagged": flagged, "metrics": {n: [round(v[0], 4), round(v[1], 4)] for n, v in ev.items()},
           "diagnosis": model.diagnose(flagged)}
    json.dump(rep, open(out, "w"), indent=1)
    print(json.dumps({"part": rep["part"], "flagged": len(flagged)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
