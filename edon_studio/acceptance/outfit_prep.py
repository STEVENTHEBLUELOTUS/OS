"""Outfit prep (V9.10.3): split a dressed static GLB into garment GLBs in a rig's bind frame, for Garment Studio.

  python3 -I acceptance/outfit_prep.py DRESSED.glb OUT_DIR --base NODE [--rig RIG.glb]
          [--group NAME=NODE1,NODE2 ...] [--colors 4] [--json REPORT.json] [--center-on-feet GROUP] [--uv cylinder]

A dressed character delivered as a static GLB (a base body node plus garment and accessory nodes, as in AgentGPT's
12-19 outfits pack) is written as one static GLB per group, in the base node's own mesh space: every position is
taken through inverse(base world matrix) x (its node's world matrix). When the base mesh is the bind-pose mesh of a
rig, that space is the rig's bind frame, so `garment_studio.py fit RIG.glb GROUP.glb` can skin the garment without
any refit. With --rig, the gate `frames_agree` checks it: every base vertex, in base mesh space, lies within 0.01% of
the rig's height of a rig bind vertex and the other way round.

Vertex colours: Garment Studio copies POSITION, NORMAL, UV and materials, not COLOR_0. A primitive coloured by COLOR_0
is split by face colour (the colour two of its corners share, else its first corner's: a face on a colour boundary
takes a side instead of a blend) into at most --colors clusters (deterministic k-means, farthest-point start); each is
its own primitive with a material whose baseColorFactor is the cluster's mean colour (both linear, as glTF stores
them). Primitives without COLOR_0 keep their material's factors. Textures are not carried (the pack has none).

Footwear (--center-on-feet GROUP, needs --rig): each side's part of the group (by the sign of x) is moved in x and z
so the centre of its box sits over the centre of that foot's box (the rig's bind vertices below 7.5% of its height on
that side); heights are kept. AgentGPT's 12-19 sandals sat 6.9 cm too wide, a quarter of each foot inside them.
UVs (--uv cylinder, the CLI default; --uv none adds none): a group primitive without TEXCOORD_0 gets metric cylinder UVs around its vertical axis (u = arc
length / 0.25 m, v = height / 0.25 m in the rig's units, so a fabric swatch tiles every 25 cm); faces across the
seam get their own copies of the seam vertices. The 12-19 garments had no UVs.

Without --group, every mesh node other than the base is its own group. Exit codes: 0 written, 2 usage, 3 a gate
failed (frames_agree) or a named node is missing; nothing is written on exit 3.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np

VERSION = "9.10.3"
_COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
FRAMES_TOL_FRAC = 1e-4
FOOT_FRAC = 0.075          # rig bind vertices below 7.5% of the height are the feet
UV_TILE = 0.25            # metres (rig units) per UV unit for cylinder UVs


class PrepError(ValueError):
    pass


def read_glb(raw: bytes):
    if raw[:4] != b"glTF":
        raise PrepError("not a GLB")
    n = struct.unpack_from("<I", raw, 12)[0]
    g = json.loads(raw[20:20 + n])
    off = 20 + n
    blob = raw[off + 8: off + 8 + struct.unpack_from("<I", raw, off)[0]] if off + 8 <= len(raw) else b""
    return g, blob


def acc(g, blob, i):
    a = g["accessors"][i]
    v = g["bufferViews"][a["bufferView"]]
    dt = np.dtype(_COMP[a["componentType"]])
    k = _NCOMP[a["type"]]
    o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride", 0) or dt.itemsize * k
    if stride == dt.itemsize * k:
        x = np.frombuffer(blob, dt, a["count"] * k, o).reshape(a["count"], k)
    else:
        x = np.stack([np.frombuffer(blob, dt, k, o + j * stride) for j in range(a["count"])])
    x = x.astype(float)
    if a.get("normalized"):
        x = x / float(np.iinfo(dt).max)
    return x


def node_matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    M = np.eye(4)
    M[:3, :3] = R * np.array(n.get("scale", [1, 1, 1]), float)
    M[:3, 3] = n.get("translation", [0, 0, 0])
    return M


def world_matrices(g):
    nodes = g.get("nodes", [])
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    out = []
    for i in range(len(nodes)):
        M, p = node_matrix(nodes[i]), parent.get(i)
        while p is not None:
            M, p = node_matrix(nodes[p]) @ M, parent.get(p)
        out.append(M)
    return out


def kmeans_colours(C, k, iters=20):
    """Deterministic k-means on rows of C (farthest-point start from the first row). Returns labels, centres."""
    k = max(1, min(k, len(np.unique(np.round(C, 4), axis=0))))
    cent = [C[0]]
    for _ in range(1, k):
        d = np.min([((C - c) ** 2).sum(1) for c in cent], axis=0)
        cent.append(C[int(np.argmax(d))])
    cent = np.array(cent)
    for _ in range(iters):
        lab = np.argmin(((C[:, None, :] - cent[None]) ** 2).sum(-1), 1)
        new = np.array([C[lab == j].mean(0) if (lab == j).any() else cent[j] for j in range(len(cent))])
        if np.allclose(new, cent):
            break
        cent = new
    lab = np.argmin(((C[:, None, :] - cent[None]) ** 2).sum(-1), 1)
    return lab, cent


def _prims_of(g, blob, ni, M):
    """Triangle primitives of node ni with positions/normals through M."""
    n = g["nodes"][ni]
    out = []
    for pr in g["meshes"][n["mesh"]]["primitives"]:
        if pr.get("mode", 4) != 4:
            continue
        at = pr["attributes"]
        P = acc(g, blob, at["POSITION"])
        P = P @ M[:3, :3].T + M[:3, 3]
        N = None
        if "NORMAL" in at:
            N = acc(g, blob, at["NORMAL"]) @ np.linalg.inv(M[:3, :3])
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
        F = acc(g, blob, pr["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in pr else \
            np.arange(len(P)).reshape(-1, 3)
        if np.linalg.det(M[:3, :3]) < 0:
            F = F[:, ::-1]
        col = acc(g, blob, at["COLOR_0"])[:, :3] if "COLOR_0" in at else None
        uv = acc(g, blob, at["TEXCOORD_0"]) if "TEXCOORD_0" in at else None
        mat = g.get("materials", [])[pr["material"]] if "material" in pr else {}
        out.append({"P": P, "N": N, "F": F, "col": col, "mat": mat, "UV": uv})
    return out


def split_by_colour(p, k):
    """One primitive per face-colour cluster; each gets the cluster mean as its base colour."""
    if p["col"] is None:
        base = (p["mat"].get("pbrMetallicRoughness") or {}).get("baseColorFactor", [1, 1, 1, 1])
        return [{**p, "rgba": [float(x) for x in base]}]
    vc = p["col"][p["F"]]                                   # (faces, 3 corners, rgb)
    same01 = np.isclose(vc[:, 0], vc[:, 1], atol=1e-3).all(1)
    same12 = np.isclose(vc[:, 1], vc[:, 2], atol=1e-3).all(1)
    fc = np.where(same12[:, None], vc[:, 1], vc[:, 0])          # the colour two corners share, else the first's:
    fc = np.where(same01[:, None], vc[:, 0], fc)                # boundary faces take a side, not a blend
    lab, cent = kmeans_colours(fc, k)
    parts = []
    for j in range(len(cent)):
        F = p["F"][lab == j]
        if not len(F):
            continue
        used, inv = np.unique(F.ravel(), return_inverse=True)
        parts.append({"P": p["P"][used], "N": None if p["N"] is None else p["N"][used], "F": inv.reshape(-1, 3),
                      "UV": None if p.get("UV") is None else p["UV"][used],
                      "col": None, "mat": p["mat"], "rgba": [float(c) for c in np.clip(cent[j], 0, 1)] + [1.0]})
    return parts


class _Glb:
    def __init__(self):
        self.g = {"asset": {"version": "2.0", "generator": f"edon outfit_prep {VERSION}"}, "scene": 0,
                  "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [],
                  "bufferViews": [], "buffers": [{"byteLength": 0}]}
        self.blob = bytearray()

    def acc(self, arr, ctype, typ, target, minmax=False):
        while len(self.blob) % 4:
            self.blob.append(0)
        b = arr.tobytes()
        self.g["bufferViews"].append({"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(b), "target": target})
        self.blob += b
        a = {"bufferView": len(self.g["bufferViews"]) - 1, "componentType": ctype, "count": int(len(arr)), "type": typ}
        if minmax:
            a["min"] = [float(x) for x in arr.min(0)]
            a["max"] = [float(x) for x in arr.max(0)]
        self.g["accessors"].append(a)
        return len(self.g["accessors"]) - 1

    def done(self) -> bytes:
        while len(self.blob) % 4:
            self.blob.append(0)
        self.g["buffers"][0]["byteLength"] = len(self.blob)
        js = json.dumps(self.g, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        body = struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(self.blob), b"BIN\x00") + self.blob
        return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def write_group(name, parts) -> bytes:
    o = _Glb()
    prims = []
    for i, p in enumerate(parts):
        mat = {"name": f"{name}_{i}", "pbrMetallicRoughness": {"baseColorFactor": p["rgba"], "metallicFactor": 0.0,
                                                               "roughnessFactor": 0.9}, "doubleSided": True}
        o.g["materials"].append(mat)
        at = {"POSITION": o.acc(p["P"].astype("<f4"), 5126, "VEC3", 34962, True)}
        if p["N"] is not None:
            at["NORMAL"] = o.acc(p["N"].astype("<f4"), 5126, "VEC3", 34962)
        if p.get("UV") is not None:
            at["TEXCOORD_0"] = o.acc(p["UV"].astype("<f4"), 5126, "VEC2", 34962)
        prims.append({"attributes": at, "indices": o.acc(p["F"].reshape(-1).astype("<u4"), 5125, "SCALAR", 34963),
                      "material": len(o.g["materials"]) - 1})
    o.g["meshes"].append({"name": name, "primitives": prims})
    o.g["nodes"].append({"name": name, "mesh": 0})
    o.g["scenes"][0]["nodes"].append(0)
    return o.done()


def cylinder_uv(p, tile=UV_TILE):
    """Metric cylinder UVs around the primitive's vertical axis; seam-crossing faces get copied seam vertices."""
    P, F = p["P"], p["F"]
    c = P[:, [0, 2]].mean(0)
    th = np.arctan2(P[:, 0] - c[0], P[:, 2] - c[1])
    r = float(np.median(np.linalg.norm(P[:, [0, 2]] - c, axis=1)))
    period = 2 * np.pi * r / tile
    u = th / (2 * np.pi) * period
    v = (P[:, 1] - P[:, 1].min()) / tile
    uf = u[F]
    wrap = (uf.max(1) - uf.min(1)) > 0.5 * period          # faces across the seam
    P2, N2, U2, F2 = [P], [p["N"]] if p["N"] is not None else None, [np.c_[u, v]], F.copy()
    if wrap.any():
        neg = np.unique(F[wrap][uf[wrap] < 0])
        new_id = {int(k): len(P) + i for i, k in enumerate(neg)}
        P2.append(P[neg])
        if N2 is not None:
            N2.append(p["N"][neg])
        U2.append(np.c_[u[neg] + period, v[neg]])
        for fi in np.flatnonzero(wrap):
            F2[fi] = [new_id.get(int(x), int(x)) if u[x] < 0 else int(x) for x in F[fi]]
    return {**p, "P": np.vstack(P2), "N": None if N2 is None else np.vstack(N2), "F": F2, "UV": np.vstack(U2),
            "uv_seam_faces": int(wrap.sum())}


def feet_boxes(rig_raw):
    """Per side (+1 = +x, the character's left when it faces +z): min/max of the rig's bind vertices below FOOT_FRAC
    of its height."""
    g, blob = read_glb(rig_raw)
    P = np.vstack([acc(g, blob, pr["attributes"]["POSITION"]) for n in g["nodes"] if "mesh" in n and "skin" in n
                   for pr in g["meshes"][n["mesh"]]["primitives"]])
    h = P[:, 1].max() - P[:, 1].min()
    foot = P[P[:, 1] < P[:, 1].min() + FOOT_FRAC * h]
    return {s: (foot[np.sign(foot[:, 0]) == s].min(0), foot[np.sign(foot[:, 0]) == s].max(0)) for s in (1, -1)}


def frames_agree(base_P, rig_raw):
    """Base mesh (base mesh space) against the rig's bind vertices: both directions, within FRAMES_TOL_FRAC x height."""
    from scipy.spatial import cKDTree
    g, blob = read_glb(rig_raw)
    W = world_matrices(g)
    P = []
    for i, n in enumerate(g["nodes"]):
        if "mesh" in n and "skin" in n:
            for pr in g["meshes"][n["mesh"]]["primitives"]:
                P.append(acc(g, blob, pr["attributes"]["POSITION"]))   # skinned: mesh space is the bind space
    if not P:
        raise PrepError("the rig has no skinned mesh")
    R = np.vstack(P)
    h = float(R[:, 1].max() - R[:, 1].min())
    d1 = cKDTree(R).query(base_P)[0]
    d2 = cKDTree(base_P).query(R)[0]
    tol = FRAMES_TOL_FRAC * h
    return {"rig_height_m": round(h, 5), "tol_m": round(tol, 7), "base_to_rig_max_m": round(float(d1.max()), 7),
            "rig_to_base_max_m": round(float(d2.max()), 7), "pass": bool(d1.max() <= tol and d2.max() <= tol)}


def prep(raw: bytes, base: str, groups: dict | None = None, colours: int = 4, rig_raw: bytes | None = None,
         center_feet: str | None = None, uv: str | None = None):
    g, blob = read_glb(raw)
    if g.get("skins"):
        raise PrepError("the dressed file is skinned: give the static one")
    names = {n.get("name"): i for i, n in enumerate(g.get("nodes", [])) if "mesh" in n}
    if base not in names:
        raise PrepError(f"base node {base!r} not found; mesh nodes: {sorted(names)}")
    W = world_matrices(g)
    to_base = np.linalg.inv(W[names[base]])
    if groups is None:
        groups = {nm: [nm] for nm in names if nm != base}
    missing = [nm for ns in groups.values() for nm in ns if nm not in names]
    if missing:
        raise PrepError(f"nodes not found: {missing}")
    base_P = np.vstack([p["P"] for p in _prims_of(g, blob, names[base], np.eye(4))])
    rep = {"tool": "outfit_prep", "version": VERSION, "source_sha256": hashlib.sha256(raw).hexdigest(),
           "base": base, "base_world_scale": [round(float(np.linalg.norm(W[names[base]][:3, j])), 7) for j in range(3)],
           "base_height_in_base_space_m": round(float(base_P[:, 1].max() - base_P[:, 1].min()), 5), "groups": {}}
    if center_feet is not None and rig_raw is None:
        raise PrepError("--center-on-feet needs --rig")
    if center_feet is not None and center_feet not in groups:
        raise PrepError(f"--center-on-feet names no group: {center_feet!r}")
    shift = {}                                   # per footwear node: {side: (dx, 0, dz)}
    if center_feet is not None:
        boxes = feet_boxes(rig_raw)
        feet_parts = [p for nm in groups[center_feet] for p in _prims_of(g, blob, names[nm], to_base @ W[names[nm]])]
        allP = np.vstack([p["P"] for p in feet_parts])
        for sd, (fmin, fmax) in boxes.items():
            q = allP[np.sign(allP[:, 0]) == sd]
            if len(q):
                d = (fmin + fmax) / 2 - (q.min(0) + q.max(0)) / 2
                d[1] = 0.0
                shift[sd] = d
        rep["feet_shift_m"] = {("left(+x)" if sd > 0 else "right(-x)"): [round(float(x), 4) for x in d]
                               for sd, d in shift.items()}
    out = {}
    for gname, nodes in groups.items():
        parts = []
        for nm in nodes:
            for p in _prims_of(g, blob, names[nm], to_base @ W[names[nm]]):
                if center_feet is not None and nm in groups[center_feet]:
                    P = p["P"].copy()
                    for sd, d in shift.items():
                        P[np.sign(P[:, 0]) == sd] += d
                    p = {**p, "P": P}
                parts += split_by_colour(p, colours)
        entry = {}
        if uv == "cylinder":
            parts = [cylinder_uv(p) if p.get("UV") is None else p for p in parts]
            entry["uv"] = {"mode": "cylinder", "tile_m": UV_TILE, "seam_faces": int(sum(p.get("uv_seam_faces", 0) for p in parts))}
        data = write_group(gname, parts)
        out[gname] = data
        rep["groups"][gname] = {"nodes": nodes, "triangles": int(sum(len(p["F"]) for p in parts)),
                                "vertices": int(sum(len(p["P"]) for p in parts)), "primitives": len(parts),
                                "colours": [[round(c, 4) for c in p["rgba"][:3]] for p in parts],
                                "sha256": hashlib.sha256(data).hexdigest(), **entry}
    rep["gates"] = {}
    if rig_raw is not None:
        rep["frames"] = frames_agree(base_P, rig_raw)
        rep["gates"]["frames_agree"] = rep["frames"]["pass"]
    rep["result"] = "PASS" if all(rep["gates"].values()) else "FAIL"
    return rep, out


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    valued = ("--base", "--rig", "--colors", "--json", "--group", "--center-on-feet", "--uv")
    pos, opt, groups, i = [], {}, {}, 0
    while i < len(a):
        if a[i] in valued and i + 1 < len(a):
            if a[i] == "--group":
                k, _, v = a[i + 1].partition("=")
                groups[k] = [x for x in v.split(",") if x]
            else:
                opt[a[i]] = a[i + 1]
            i += 2
            continue
        pos.append(a[i])
        i += 1
    if len(pos) != 2 or "--base" not in opt:
        print(__doc__)
        return 2
    src, outdir = Path(pos[0]), Path(pos[1])
    try:
        uvm = opt.get("--uv", "cylinder")            # CLI default cylinder; the Python prep() default adds none
        if uvm not in ("cylinder", "none"):
            raise PrepError("--uv is cylinder or none")
        rep, out = prep(src.read_bytes(), opt["--base"], groups or None, int(opt.get("--colors", 4)),
                        Path(opt["--rig"]).read_bytes() if "--rig" in opt else None,
                        opt.get("--center-on-feet"), None if uvm == "none" else uvm)
    except PrepError as e:
        print(f"OUTFIT PREP: refused: {e}")
        return 3
    rep["files"] = {"dressed": src.name, "rig": Path(opt["--rig"]).name if "--rig" in opt else None}
    if rep["result"] == "PASS":
        outdir.mkdir(parents=True, exist_ok=True)
        for k, data in out.items():
            (outdir / f"{k}.glb").write_bytes(data)
    rep["written"] = rep["result"] == "PASS"
    if "--json" in opt:
        Path(opt["--json"]).write_text(json.dumps(rep, indent=1))
    fr = rep.get("frames")
    print(f"OUTFIT PREP {src.name}: {rep['result']}; groups "
          f"{ {k: (v['triangles'], v['primitives']) for k, v in rep['groups'].items()} }"
          + (f"; frames base->rig max {fr['base_to_rig_max_m']} m, rig->base {fr['rig_to_base_max_m']} m "
             f"(tol {fr['tol_m']})" if fr else "") + ("; written" if rep["written"] else "; nothing written"))
    return 0 if rep["result"] == "PASS" else 3


if __name__ == "__main__":
    sys.exit(main())
