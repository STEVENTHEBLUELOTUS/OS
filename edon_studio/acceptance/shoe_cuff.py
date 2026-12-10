"""EXPERIMENT, not wired into any pipeline: on Leo the join frays at the Muay Thai kick peak (with a wide band
the cuff wraps the heel again). Kept so the V9.4 evidence (docs/evidence/v94_fix11) can be reproduced.

Shoe / trouser-cuff separation by skin weights only (V9.4, after Sigma's Lane B diagnosis on Leo).

python3 -I acceptance/shoe_cuff.py RIGGED.glb OUT.glb [--sat-max 20] [--band 0.007] [--report REPORT.json]

Sigma measured on Leo (both feet plantarflexed 55 degrees): the trouser cuff hangs behind the heel, carries foot
weight and is dragged over the shoe (cuff hem mean 63.4 mm); the shoe collar takes calf weight from the ankle hinge
blend and flexes like a sock (mean 31.3 mm off rigid). Our 68-clip Leo shows the same wrap at the Muay Thai kick
peak. Sigma's fix cut the surface along the colour boundary and plugged the shoe collar; its renders show a frayed
seam and a fan-shaped plug. This tool keeps the surface whole and rewrites only JOINTS_0 / WEIGHTS_0:

- shoe vertices (texels with saturation below --sat-max, Sigma's rule, between the sole and a quarter of the way
  from ankle to knee, smoothed by graph majority) become rigid on the foot bone;
- every other leg vertex below the knee-ankle midpoint gives its foot and ball weight to the calf;
- trouser vertices within --band (fraction of the character's height, graph distance) of a shoe vertex keep a
  smoothly fading share of foot weight, so the joining triangles stretch like a sock collar instead of tearing.

The colour rule is outfit specific (white/grey shoes, saturated trousers); check the report's counts and the
renders before using it on another character. Every byte outside JOINTS_0 / WEIGHTS_0 is unchanged.
"""
import io
import json
import struct
import sys

import numpy as np
from PIL import Image

SIDES = ("l", "r")
COMP = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(data):
    n = struct.unpack("<I", data[12:16])[0]
    g = json.loads(data[20:20 + n])
    off = 20 + n
    bn = struct.unpack("<I", data[off:off + 4])[0]
    return g, off + 8, bn


def accessor_view(g, data, bin_off, i):
    a = g["accessors"][i]
    v = g["bufferViews"][a["bufferView"]]
    if v.get("byteStride") not in (None, NCOMP[a["type"]] * np.dtype(COMP[a["componentType"]]).itemsize):
        raise SystemExit("interleaved accessors are not supported")
    start = bin_off + v.get("byteOffset", 0) + a.get("byteOffset", 0)
    cnt = a["count"] * NCOMP[a["type"]]
    arr = np.frombuffer(data, COMP[a["componentType"]], cnt, start).reshape(a["count"], NCOMP[a["type"]])
    return arr, start


def smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def classify_and_reweight(P, UV, F, J, W, names, ibm, tex, sat_max=20.0, band=0.007):
    """Pure function (testable): returns new (J, W) top-4 arrays and a report dict."""
    k = {n: i for i, n in enumerate(names)}
    bind = np.linalg.inv(ibm.reshape(-1, 4, 4).transpose(0, 2, 1))          # column-major MAT4 -> world bind
    pos = bind[:, :3, 3]
    H = float(np.ptp(P[:, 1]))
    nj = len(names)
    D = np.zeros((len(P), nj))
    np.add.at(D, (np.repeat(np.arange(len(P)), 4), J.reshape(-1).astype(np.int64)), W.reshape(-1))
    # texture saturation per vertex (nearest texel; glTF UV origin is the top-left corner)
    th, tw = tex.shape[:2]
    px = np.clip((UV[:, 0] % 1.0) * tw, 0, tw - 1).astype(np.int64)
    py = np.clip((UV[:, 1] % 1.0) * th, 0, th - 1).astype(np.int64)
    rgb = tex[py, px, :3].astype(np.float64)
    mx, mn = rgb.max(1), rgb.min(1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-9) * 255.0, 0.0)
    # geometric vertices (UV seams split vertices at one position) for the mesh graph
    key = np.round(P / max(H, 1e-9) * 1e6).astype(np.int64)
    _, gv = np.unique(key, axis=0, return_inverse=True)
    gv = gv.ravel()
    E = np.unique(np.sort(np.concatenate([gv[F[:, [0, 1]]], gv[F[:, [1, 2]]], gv[F[:, [2, 0]]]]), axis=1), axis=0)
    E = E[E[:, 0] != E[:, 1]]
    ng = gv.max() + 1
    gpos = np.zeros((ng, 3))
    gpos[gv] = P
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    L = np.linalg.norm(gpos[E[:, 0]] - gpos[E[:, 1]], axis=1) + 1e-12
    G = coo_matrix((np.r_[L, L], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(ng, ng)).tocsr()
    rep = {"height": H, "sat_max": sat_max, "band_fraction": band, "sides": {}}
    pelvis_x = pos[k["pelvis"], 0]
    for s in SIDES:
        kc, kf, kb = k[f"calf_{s}"], k[f"foot_{s}"], k[f"ball_{s}"]
        kl = k.get(f"ball_leaf_{s}")
        knee, ankle = pos[kc], pos[kf]
        sgn = 1.0 if ankle[0] > pelvis_x else -1.0
        leg = D[:, kc] + D[:, kf] + D[:, kb] + (D[:, kl] if kl is not None else 0)
        lower = (P[:, 1] < ankle[1] + 0.5 * (knee[1] - ankle[1])) & ((P[:, 0] - pelvis_x) * sgn > 0) & (leg > 0.5)
        shoe_zone = lower & (P[:, 1] < ankle[1] + 0.25 * (knee[1] - ankle[1]))
        shoe = shoe_zone & (sat < sat_max)
        # graph majority smoothing of the label inside the shoe zone (3 passes, per geometric vertex)
        gl = np.zeros(ng)
        gz = np.zeros(ng, bool)
        np.maximum.at(gz, gv, shoe_zone)
        np.maximum.at(gl, gv, shoe.astype(float))
        for _ in range(3):
            acc = gl.copy()
            cnt = np.ones(ng)
            np.add.at(acc, E[:, 0], gl[E[:, 1]])
            np.add.at(acc, E[:, 1], gl[E[:, 0]])
            np.add.at(cnt, E[:, 0], 1)
            np.add.at(cnt, E[:, 1], 1)
            gl = np.where(gz, (acc / cnt > 0.5).astype(float), 0.0)
        shoe = (gl[gv] > 0.5) & shoe_zone
        cuff = lower & ~shoe
        moved = D[cuff, kf] + D[cuff, kb] + (D[cuff, kl] if kl is not None else 0)
        D[cuff, kc] += moved
        D[cuff, kf] = 0
        D[cuff, kb] = 0
        if kl is not None:
            D[cuff, kl] = 0
        # fading foot share on trouser vertices near the shoe (graph distance)
        src = np.unique(gv[shoe])
        nb = 0
        if len(src):
            dist = dijkstra(G, indices=src, limit=band * H, min_only=True)
            d = dist[gv]
            near = cuff & np.isfinite(d)
            f = smoothstep(1.0 - d[near] / (band * H))
            m = D[near, kc].copy()
            D[near, kf] = m * f
            D[near, kc] = m * (1 - f)
            nb = int(near.sum())
        others = [j for j in range(nj) if j != kf]
        D[np.ix_(shoe, others)] = 0
        D[shoe, kf] = 1.0
        rep["sides"][s] = {"shoe_vertices": int(shoe.sum()), "trouser_vertices_below_mid_shin": int(cuff.sum()),
                           "band_vertices": nb, "foot_weight_moved_to_calf": round(float(moved.sum()), 2)}
    D = np.clip(D, 0, None)
    top = np.argsort(-D, axis=1)[:, :4]
    tw_ = np.take_along_axis(D, top, axis=1)
    tw_ /= np.maximum(tw_.sum(1, keepdims=True), 1e-12)
    tw_[tw_ < 1e-6] = 0
    top[tw_ == 0] = 0
    tw_ /= np.maximum(tw_.sum(1, keepdims=True), 1e-12)
    return top, tw_.astype(np.float32), rep


def main(argv):
    src, out = argv[0], argv[1]
    opts = argv[2:]
    sat_max = float(opts[opts.index("--sat-max") + 1]) if "--sat-max" in opts else 20.0
    band = float(opts[opts.index("--band") + 1]) if "--band" in opts else 0.007
    data = bytearray(open(src, "rb").read())
    g, bin_off, _ = read_glb(bytes(data))
    if len(g["meshes"]) != 1 or len(g["meshes"][0]["primitives"]) != 1 or len(g.get("skins", [])) != 1:
        raise SystemExit("expected one skinned mesh with one primitive")
    prim = g["meshes"][0]["primitives"][0]
    a = prim["attributes"]
    P = accessor_view(g, data, bin_off, a["POSITION"])[0].astype(np.float64)
    UV = accessor_view(g, data, bin_off, a["TEXCOORD_0"])[0].astype(np.float64)
    F = accessor_view(g, data, bin_off, prim["indices"])[0].reshape(-1, 3).astype(np.int64)
    J, j_start = accessor_view(g, data, bin_off, a["JOINTS_0"])
    W, w_start = accessor_view(g, data, bin_off, a["WEIGHTS_0"])
    if W.dtype != np.float32:
        raise SystemExit("WEIGHTS_0 must be float32")
    skin = g["skins"][0]
    names = [g["nodes"][j]["name"] for j in skin["joints"]]
    ibm = accessor_view(g, data, bin_off, skin["inverseBindMatrices"])[0].astype(np.float64)
    mat = g["materials"][prim["material"]]
    tex_i = mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    img = g["images"][g["textures"][tex_i]["source"]]
    v = g["bufferViews"][img["bufferView"]]
    blob = bytes(data[bin_off + v.get("byteOffset", 0): bin_off + v.get("byteOffset", 0) + v["byteLength"]])
    tex = np.asarray(Image.open(io.BytesIO(blob)).convert("RGB"))
    Jn, Wn, rep = classify_and_reweight(P, UV, F, J, W, names, ibm, tex, sat_max, band)
    if Jn.max() > np.iinfo(J.dtype).max:
        raise SystemExit("joint index does not fit the JOINTS_0 component type")
    data[j_start:j_start + J.nbytes] = Jn.astype(J.dtype).tobytes()
    data[w_start:w_start + W.nbytes] = Wn.tobytes()
    open(out, "wb").write(bytes(data))
    rep.update({"source": src, "output": out, "vertices": int(len(P))})
    if "--report" in opts:
        open(opts[opts.index("--report") + 1], "w").write(json.dumps(rep, indent=1))
    print(json.dumps(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
