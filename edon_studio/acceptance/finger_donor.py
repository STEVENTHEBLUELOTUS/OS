"""Finger weights from a donor rig onto a rigid-mitten rig (V9.6, Lane 3: the 4,300 builds carry 0 finger weights).

python3 -I acceptance/finger_donor.py DONOR.glb TARGET.glb OUT.glb REPORT.json [--max-dist-frac 0.006]
    [--skeleton-tol-frac 0.02] [--min-weight 0.01]

Why: edon_fit_rig.rigid_low_poly_hands folds every finger weight into the hand bone when a hand has under 3,000
vertices, so every 4,300 build is a mitten by design (0 of 30 non-leaf finger joints weighted). The donor is the same
character's full-resolution rig (11-28 of 40 finger joints weighted on the high-res rigs, V9.4 hands_fingers.json), or
any rig in the same bind frame (Sigma's preset donor, 30/30 by construction).

What it does, per side (l, r):
1. Frames must agree: every finger and hand joint of the donor (from its inverse bind matrices) within
   --skeleton-tol-frac of the height of the target's; otherwise nothing is written (exit 3).
2. Target vertices whose weights are mostly hand + fingers (>= 0.5) and whose nearest donor surface point is within
   --max-dist-frac of the height are the hand. Their hand + finger share is redistributed as the donor's hand + finger
   weights at that point (barycentric, edon_fit_rig.nearest_surface_weights); other joints (the wrist blend) keep their
   weights. Top 4, normalized, written in the accessor's own component type.
3. Only the JOINTS_0 / WEIGHTS_0 bytes of the BIN chunk change (JSON and every other byte identical, checked).
Report: non-leaf finger joints weighted (any vertex >= --min-weight) before/after, per side; vertices rewritten,
kept (too far), bleed (a vertex with >= 0.1 on two finger chains), joints missing in the target.
Gates (exit 3 unless all pass): frames agree; after >= donor's count of weighted non-leaf finger joints (capped by
what the target can carry); bleed <= 2% of the rewritten vertices; bytes outside the weights identical.
Not a deformation check: run the screen (acceptance/screen_multipart.py with the V9.2 QA overlay) and Khronos after.
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from edon_fit_rig import FINGER_PARTS, LIMB_SIDES, _DT, accessor, nearest_surface_weights  # noqa: E402
from edon_gltf_fix import BIN_CHUNK, read_glb  # noqa: E402

NON_LEAF = ("01", "02", "03")


def finger_names(side):
    return [f"{p}_{k}_{side}" for p in FINGER_PARTS for k in NON_LEAF]


def chain_of(name):
    part = name.split("_")[0]
    return part if part in FINGER_PARTS else None


def load(raw):
    """Skinned primitives of the first skin: positions, top-4 joints/weights (skin indices), joint names, bind heads."""
    g, blob = read_glb(raw)
    skin = g["skins"][0]
    names = [g["nodes"][j].get("name", f"joint{j}") for j in skin["joints"]]
    ibm = accessor(g, blob, skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)   # column-major
    heads = np.array([np.linalg.inv(m)[:3, 3] for m in ibm])
    prims = []
    for mi, mesh in enumerate(g["meshes"]):
        for pi, prim in enumerate(mesh["primitives"]):
            at = prim["attributes"]
            if not all(k in at for k in ("POSITION", "JOINTS_0", "WEIGHTS_0")):
                continue
            F = (accessor(g, blob, prim["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in prim
                 else np.arange(g["accessors"][at["POSITION"]]["count"]).reshape(-1, 3))
            prims.append({"mesh": mi, "prim": pi, "P": accessor(g, blob, at["POSITION"]), "F": F,
                          "J": accessor(g, blob, at["JOINTS_0"]).astype(np.int64),
                          "W": accessor(g, blob, at["WEIGHTS_0"]), "acc_j": at["JOINTS_0"], "acc_w": at["WEIGHTS_0"]})
    return g, blob, names, heads, prims


def dense(J, W, n):
    D = np.zeros((len(J), n))
    for c in range(J.shape[1]):
        np.add.at(D, (np.arange(len(J)), J[:, c]), W[:, c])
    return D


def weighted_fingers(D, names, side, min_w):
    idx = [names.index(n) for n in finger_names(side) if n in names]
    return sorted(names[i] for i in idx if (D[:, i] >= min_w).any())


def top4(D):
    J = np.argsort(-D, axis=1)[:, :4]
    W = np.take_along_axis(D, J, axis=1)
    s = W.sum(1, keepdims=True)
    W = np.where(s > 0, W / np.maximum(s, 1e-12), 0)
    J[W <= 0] = 0
    return J, W


def encode(g, acc_i, arr, blob):
    """Write arr into accessor acc_i's bytes in blob (bytearray), in its own component type and stride."""
    a = g["accessors"][acc_i]
    v = g["bufferViews"][a["bufferView"]]
    dt = np.dtype(_DT[a["componentType"]])
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride") or dt.itemsize * 4
    vals = np.asarray(arr, float)
    if dt.kind in "iu" and a.get("normalized"):
        mx = np.iinfo(dt).max
        q = np.floor(vals * mx + 0.5).astype(np.int64)
        for r in range(len(q)):                     # quantized weights still sum to exactly 1 (glTF rule)
            q[r, int(np.argmax(q[r]))] += mx - q[r].sum() if q[r].sum() else 0
        vals = q
    view = np.ndarray((a["count"], 4), dt, buffer=blob, offset=start, strides=(stride, dt.itemsize))
    view[...] = vals.astype(dt)


def transfer(donor_raw, target_raw, max_dist_frac=0.006, skel_tol_frac=0.02, min_w=0.01):
    dg, dblob, dnames, dheads, dprims = load(donor_raw)
    tg, tblob, tnames, theads, tprims = load(target_raw)
    if not dprims or not tprims:
        raise SystemExit("donor and target need a skinned primitive with JOINTS_0 / WEIGHTS_0")
    BP = np.vstack([p["P"] for p in dprims])
    off = np.cumsum([0] + [len(p["P"]) for p in dprims])
    BF = np.vstack([p["F"] + o for p, o in zip(dprims, off)])
    BJ = np.vstack([p["J"] for p in dprims])
    BW = np.vstack([p["W"] for p in dprims])
    H = float(np.ptp(np.vstack([p["P"] for p in tprims])[:, 1]))
    rep = {"height": round(H, 4), "max_dist": round(max_dist_frac * H, 5), "sides": {}, "missing_in_target": [],
           "gates": {}}
    nd = len(dnames)
    to_t = np.full(nd, -1)
    for i, n in enumerate(dnames):
        to_t[i] = tnames.index(n) if n in tnames else -1
    rep["missing_in_target"] = [n for i, n in enumerate(dnames) if to_t[i] < 0 and chain_of(n)]
    # 1. frames
    worst = 0.0
    for side in LIMB_SIDES:
        for n in [f"hand_{side}"] + finger_names(side):
            if n in dnames and n in tnames:
                worst = max(worst, float(np.linalg.norm(dheads[dnames.index(n)] - theads[tnames.index(n)])))
    rep["skeleton_max_offset"] = round(worst, 5)
    rep["gates"]["frames_agree"] = worst <= skel_tol_frac * H
    Dd_all = dense(BJ, BW, nd)
    out_blob = bytearray(tblob)
    for side in LIMB_SIDES:
        rep["sides"][side] = {"donor_fingers_weighted": len(weighted_fingers(Dd_all, dnames, side, min_w))}
    rewritten = kept = bleed = 0
    before = {s: set() for s in LIMB_SIDES}
    after = {s: set() for s in LIMB_SIDES}
    for prim in tprims:
        Dt = dense(prim["J"], prim["W"], len(tnames))
        for side in LIMB_SIDES:
            before[side] |= set(weighted_fingers(Dt, tnames, side, min_w))
        if not rep["gates"]["frames_agree"]:
            continue
        Dn, dist = nearest_surface_weights(prim["P"], BP, BF, BJ, BW, nd)
        new = Dt.copy()
        for side in LIMB_SIDES:
            hand_t = [tnames.index(n) for n in [f"hand_{side}"] + finger_names(side) + [n for n in tnames
                      if n.endswith(f"_{side}") and "leaf" in n and chain_of(n)] if n in tnames]
            hand_d = [i for i, n in enumerate(dnames) if to_t[i] in hand_t]
            share = Dt[:, hand_t].sum(1)
            cand = share >= 0.5
            near = dist <= max_dist_frac * H
            sub = Dn[:, hand_d]
            tot = sub.sum(1)
            ok = cand & near & (tot > 1e-6)
            kept += int((cand & ~ok).sum())
            rows = np.where(ok)[0]
            new[np.ix_(rows, hand_t)] = 0
            for k, di in enumerate(hand_d):
                new[rows, to_t[di]] += share[rows] * sub[rows, k] / tot[rows]
            rewritten += len(rows)
            chains = {}
            for i in hand_t:
                c = chain_of(tnames[i])
                if c:
                    chains.setdefault(c, []).append(i)
            cw = np.stack([new[rows][:, ix].sum(1) for ix in chains.values()], axis=1) if chains else np.zeros((len(rows), 0))
            bleed += int(((cw >= 0.1).sum(1) >= 2).sum())
        J4, W4 = top4(new)
        for side in LIMB_SIDES:
            after[side] |= set(weighted_fingers(dense(J4, W4, len(tnames)), tnames, side, min_w))
        encode(tg, prim["acc_j"], J4, out_blob)
        encode(tg, prim["acc_w"], W4, out_blob)
    for side in LIMB_SIDES:
        s = rep["sides"][side]
        s["target_before"] = len(before[side])
        s["target_after"] = len(after[side])
        s["after_joints"] = sorted(after[side])
        s["can_carry"] = sum(1 for n in finger_names(side) if n in tnames)
    rep.update({"vertices_rewritten": rewritten, "vertices_kept_too_far": kept, "bleed_vertices": bleed})
    rep["gates"]["fingers"] = all(rep["sides"][s]["target_after"] >= min(rep["sides"][s]["donor_fingers_weighted"],
                                                                         rep["sides"][s]["can_carry"]) for s in LIMB_SIDES)
    rep["gates"]["bleed"] = bleed <= 0.02 * max(1, rewritten)
    return rep, bytes(out_blob)


def patch_bin(raw, new_bin):
    """The GLB with its BIN chunk body replaced (same length): every other byte is kept."""
    off = 12
    total = struct.unpack_from("<I", raw, 8)[0]
    while off + 8 <= total:
        length, kind = struct.unpack_from("<II", raw, off)
        if kind == BIN_CHUNK:
            if length < len(new_bin) or raw[off + 8 + len(new_bin): off + 8 + length].strip(b"\x00"):
                raise ValueError("BIN chunk size changed")
            return raw[:off + 8] + new_bin + raw[off + 8 + len(new_bin):]
        off += 8 + length
    raise ValueError("no BIN chunk")


def changed_outside(raw, out, g):
    """Bytes that differ outside the JOINTS_0 / WEIGHTS_0 ranges (should be 0)."""
    a, b = np.frombuffer(raw, np.uint8), np.frombuffer(out, np.uint8)
    if len(a) != len(b):
        return -1
    diff = a != b
    off, total = 12, len(raw)
    base = None
    while off + 8 <= total:
        length, kind = struct.unpack_from("<II", raw, off)
        if kind == BIN_CHUNK:
            base = off + 8
            break
        off += 8 + length
    for mesh in g["meshes"]:
        for prim in mesh["primitives"]:
            for key in ("JOINTS_0", "WEIGHTS_0"):
                if key in prim["attributes"]:
                    acc = g["accessors"][prim["attributes"][key]]
                    v = g["bufferViews"][acc["bufferView"]]
                    s = base + v.get("byteOffset", 0)
                    diff[s:s + v["byteLength"]] = False
    return int(diff.sum())


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 4:
        print(__doc__)
        return 2
    donor, target, out, report = map(Path, a[:4])
    opt = {"max_dist_frac": float(a[a.index("--max-dist-frac") + 1]) if "--max-dist-frac" in a else 0.006,
           "skel_tol_frac": float(a[a.index("--skeleton-tol-frac") + 1]) if "--skeleton-tol-frac" in a else 0.02,
           "min_w": float(a[a.index("--min-weight") + 1]) if "--min-weight" in a else 0.01}
    raw = target.read_bytes()
    rep, new_bin = transfer(donor.read_bytes(), raw, **opt)
    rep.update({"donor": donor.name, "target": target.name, "options": opt})
    result = None
    if rep["gates"]["frames_agree"]:
        result = patch_bin(raw, new_bin)
        g, _ = read_glb(raw)
        rep["bytes_changed_outside_weights"] = changed_outside(raw, result, g)
        rep["gates"]["bytes"] = rep["bytes_changed_outside_weights"] == 0
    rep["result"] = "PASS" if all(rep["gates"].values()) else "FAIL"
    if rep["result"] == "PASS":
        out.write_bytes(result)
    report.write_text(json.dumps(rep, indent=1))
    s = rep["sides"]
    print(f"FINGER_DONOR {rep['result']}: non-leaf finger joints weighted l {s['l'].get('target_before')} -> "
          f"{s['l'].get('target_after')}, r {s['r'].get('target_before')} -> {s['r'].get('target_after')} "
          f"(donor {s['l']['donor_fingers_weighted']}/{s['r']['donor_fingers_weighted']}); rewritten "
          f"{rep['vertices_rewritten']}, kept {rep['vertices_kept_too_far']}, bleed {rep['bleed_vertices']}")
    return 0 if rep["result"] == "PASS" else 3


if __name__ == "__main__":
    sys.exit(main())
