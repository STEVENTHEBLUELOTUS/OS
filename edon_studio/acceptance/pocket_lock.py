"""Keep a character's hands in their pockets in every clip (V9.3).

python3 -I acceptance/pocket_lock.py RIGGED.glb OUT.glb --sides l,r [--anchor pelvis]

Some Meshy characters were generated with their hands inside their pockets: the hand and the pocket are one
surface, so any clip that moves the arm tears the clothing. This rewrites the arm rotations of the chosen
sides in every clip with two-bone IK, frame by frame:
- the wrist target is the bind wrist carried rigidly by the anchor joint (the pelvis), so the hand stays
  in the pocket wherever the hips go; the hand keeps its bind orientation relative to the anchor;
- the shoulder comes from the clip itself (spine and clavicle motion are kept), the elbow bends in the
  plane given by the bind elbow (carried by the chest), and bone lengths never change;
- fingers keep their bind pose (the hand stays as modelled inside the pocket).
Everything else in the clip (legs, spine, head, the other arm) is unchanged. Existing GLB bytes are kept;
the locked joints get new rotation samplers at the clip's own key times.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import edon_fit_rig as fr  # noqa: E402
from edon_gltf_fix import read_glb, write_glb  # noqa: E402

FINGERS = ("index", "middle", "ring", "pinky", "thumb")


def _rot_between(a, b):
    return fr.rot_between(a, b)


def prune_unused(g):
    """Drop accessors and buffer views nothing refers to (Khronos UNUSED_OBJECT) and renumber references."""
    used_acc = set()
    for m in g.get("meshes", []):
        for p in m["primitives"]:
            used_acc.update(p["attributes"].values())
            if "indices" in p:
                used_acc.add(p["indices"])
            for t in p.get("targets", []):
                used_acc.update(t.values())
    for sk in g.get("skins", []):
        if "inverseBindMatrices" in sk:
            used_acc.add(sk["inverseBindMatrices"])
    for an in g.get("animations", []):
        for sm in an["samplers"]:
            used_acc.update((sm["input"], sm["output"]))
    amap = {old: new for new, old in enumerate(sorted(used_acc))}
    g["accessors"] = [g["accessors"][old] for old in sorted(used_acc)]
    for m in g.get("meshes", []):
        for p in m["primitives"]:
            p["attributes"] = {k: amap[v] for k, v in p["attributes"].items()}
            if "indices" in p:
                p["indices"] = amap[p["indices"]]
            if p.get("targets"):
                p["targets"] = [{k: amap[v] for k, v in t.items()} for t in p["targets"]]
    for sk in g.get("skins", []):
        if "inverseBindMatrices" in sk:
            sk["inverseBindMatrices"] = amap[sk["inverseBindMatrices"]]
    for an in g.get("animations", []):
        for sm in an["samplers"]:
            sm["input"], sm["output"] = amap[sm["input"]], amap[sm["output"]]
    used_bv = {a["bufferView"] for a in g["accessors"] if "bufferView" in a}
    used_bv.update(im["bufferView"] for im in g.get("images", []) if "bufferView" in im)
    vmap = {old: new for new, old in enumerate(sorted(used_bv))}
    g["bufferViews"] = [g["bufferViews"][old] for old in sorted(used_bv)]
    for a in g["accessors"]:
        if "bufferView" in a:
            a["bufferView"] = vmap[a["bufferView"]]
    for im in g.get("images", []):
        if "bufferView" in im:
            im["bufferView"] = vmap[im["bufferView"]]


def lock_hands(data: bytes, sides, anchor="pelvis"):
    g, blob = read_glb(data)
    ids = g["skins"][0]["joints"]
    names = [g["nodes"][i]["name"] for i in ids]
    k = {n: i for i, n in enumerate(names)}
    node_k = {nid: i for i, nid in enumerate(ids)}
    par = {c: i for i, n in enumerate(g["nodes"]) for c in n.get("children", [])}
    n = len(ids)
    R_bind = np.array([fr.quat_to_mat(g["nodes"][i].get("rotation", [0, 0, 0, 1])) for i in ids])
    t_bind = np.array([g["nodes"][i].get("translation", [0, 0, 0]) for i in ids], float)
    parent = np.array([node_k.get(par.get(i), -1) for i in ids])
    order = fr.topo_order(parent)
    Gb = fr.fk(parent, order, R_bind, t_bind)
    locked = {}
    for s in sides:
        chain = [k[f"upperarm_{s}"], k[f"lowerarm_{s}"], k[f"hand_{s}"]]
        fingers = [k[x] for x in names if x.endswith(f"_{s}") and x.split("_")[0] in FINGERS]
        locked[s] = (chain, fingers)
    ka, kchest = k[anchor], k["spine_03"]
    parts = [bytes(blob)]
    size = [len(blob)]

    def add(arr, typ, bounds=False):
        arr = np.ascontiguousarray(arr, "<f4")
        while size[0] % 4:
            parts.append(b"\x00")
            size[0] += 1
        g["bufferViews"].append({"buffer": 0, "byteOffset": size[0], "byteLength": arr.nbytes})
        parts.append(arr.tobytes())
        size[0] += arr.nbytes
        a = {"bufferView": len(g["bufferViews"]) - 1, "componentType": 5126, "count": int(arr.shape[0]), "type": typ}
        if bounds:
            a["min"] = [float(arr.min())]
            a["max"] = [float(arr.max())]
        g["accessors"].append(a)
        return len(g["accessors"]) - 1

    report = []
    for an in g.get("animations", []):
        tracks = {}
        times = set()
        for ch in an["channels"]:
            kk = node_k.get(ch["target"]["node"])
            if kk is None:
                continue
            sm = an["samplers"][ch["sampler"]]
            ti = fr.accessor(g, blob, sm["input"])[:, 0]
            tracks[(kk, ch["target"]["path"])] = (ti, fr.accessor(g, blob, sm["output"]), sm.get("interpolation", "LINEAR"))
            times.update(np.round(ti, 6).tolist())
        times = np.array(sorted(times))

        def value(kk, path, t, default):
            if (kk, path) not in tracks:
                return default
            ti, vo, interp = tracks[(kk, path)]
            if interp == "STEP":
                i = max(0, np.searchsorted(ti, t, side="right") - 1)
                return vo[i]
            v = np.array([np.interp(t, ti, vo[:, c]) for c in range(vo.shape[1])])
            if path == "rotation":
                v /= np.linalg.norm(v)
            return v
        new_rot = {kk: [] for s in sides for kk in locked[s][0] + locked[s][1]}
        worst = 0.0
        for t in times:
            R = np.array([fr.quat_to_mat(value(i, "rotation", t, fr.mat_to_quat(R_bind[i]))) for i in range(n)])
            tt = np.array([value(i, "translation", t, t_bind[i]) for i in range(n)])
            G = fr.fk(parent, order, R, tt)
            A = G[ka] @ np.linalg.inv(Gb[ka])                 # anchor motion since the bind pose
            C = G[kchest][:3, :3] @ Gb[kchest][:3, :3].T      # chest rotation since the bind pose
            for s in sides:
                (ku, kl, kh), fingers = locked[s]
                S = G[ku][:3, 3]
                Wt = (A @ np.append(Gb[kh][:3, 3], 1.0))[:3]
                la = np.linalg.norm(t_bind[kl])
                lb = np.linalg.norm(t_bind[kh])
                dvec = Wt - S
                dist = np.clip(np.linalg.norm(dvec), abs(la - lb) + 1e-6, la + lb - 1e-6)
                dirw = dvec / np.linalg.norm(dvec)
                eb = Gb[kl][:3, 3] - Gb[ku][:3, 3]
                pole = C @ eb                                     # bind elbow, carried by the chest
                pole = pole - dirw * (pole @ dirw)
                pole /= max(np.linalg.norm(pole), 1e-9)
                cos_a = np.clip((la * la + dist * dist - lb * lb) / (2 * la * dist), -1, 1)
                E = S + dirw * la * cos_a + pole * la * np.sqrt(1 - cos_a * cos_a)
                Wreach = S + dirw * dist
                worst = max(worst, float(np.linalg.norm(Wreach - Wt)))
                Rp = G[parent[ku]][:3, :3]
                R0 = Rp @ R_bind[ku]
                Rgu = _rot_between(R0 @ t_bind[kl], E - S) @ R0
                R0l = Rgu @ R_bind[kl]
                Rgl = _rot_between(R0l @ t_bind[kh], Wreach - E) @ R0l
                Rgh = A[:3, :3] @ Gb[kh][:3, :3]
                new_rot[ku].append(fr.mat_to_quat(Rp.T @ Rgu))
                new_rot[kl].append(fr.mat_to_quat(Rgu.T @ Rgl))
                new_rot[kh].append(fr.mat_to_quat(Rgl.T @ Rgh))
                for kf in fingers:
                    new_rot[kf].append(fr.mat_to_quat(R_bind[kf]))
        inp = add(times.reshape(-1, 1), "SCALAR", bounds=True)
        for kk, qs in new_rot.items():
            q = np.array(qs)
            for i in range(1, len(q)):                       # keep quaternions on one hemisphere
                if q[i] @ q[i - 1] < 0:
                    q[i] = -q[i]
            out = add(q, "VEC4")
            an["samplers"].append({"input": inp, "output": out, "interpolation": "LINEAR"})
            si = len(an["samplers"]) - 1
            hit = False
            for ch in an["channels"]:
                if ch["target"]["node"] == ids[kk] and ch["target"]["path"] == "rotation":
                    ch["sampler"] = si
                    hit = True
            if not hit:
                an["channels"].append({"sampler": si, "target": {"node": ids[kk], "path": "rotation"}})
        used = sorted({ch["sampler"] for ch in an["channels"]})
        remap = {v: i for i, v in enumerate(used)}
        an["samplers"] = [an["samplers"][v] for v in used]
        for ch in an["channels"]:
            ch["sampler"] = remap[ch["sampler"]]
        report.append({"clip": an.get("name"), "keys": int(len(times)), "max_wrist_reach_error_m": round(worst, 5)})
    while size[0] % 4:
        parts.append(b"\x00")
        size[0] += 1
    g["buffers"] = [{"byteLength": size[0]}]
    g.setdefault("extras", {})["edon_pocket_lock"] = {"sides": list(sides), "anchor": anchor}
    prune_unused(g)
    return write_glb(g, b"".join(parts)), report


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    src, out = Path(argv[0]), Path(argv[1])
    sides = argv[argv.index("--sides") + 1].split(",") if "--sides" in argv else ["l", "r"]
    anchor = argv[argv.index("--anchor") + 1] if "--anchor" in argv else "pelvis"
    data, rep = lock_hands(src.read_bytes(), sides, anchor)
    out.write_bytes(data)
    print(json.dumps({"clips": len(rep), "worst_wrist_reach_error_m": max(r["max_wrist_reach_error_m"] for r in rep)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
