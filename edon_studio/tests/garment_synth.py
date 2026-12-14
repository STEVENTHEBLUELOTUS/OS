"""Synthetic garments for Garment Studio V1 (V9.7). No pytest needed.

body_rig(): the V9.2.11 capsule figure (tests/fitrig_synth.py) rigged by edon_fit_rig.build: a real fitted rig with
the production joint names and two clips. shirt(body): the body's torso triangles (every corner mostly on pelvis or
the spine) pushed out along the body normals by `offset`, with UVs, normals and a textured material: an open tube with
hems at the waist, the neck and both arm holes. The capsule figure is a union of overlapping capsules, so the arms
pierce such a sleeveless shirt: a fit that must FAIL honestly.
leg_rig() / sleeve(): a clean single-surface body: the 1.2 m tube of tests/anim_synth.py on three bones named
thigh_l, calf_l, foot_l (the knee at 0.4 m), and a trouser leg cut from it between y0 and y1, pushed out along the
normals by `offset` (two closed 16-vertex hems). `poke` pulls a patch of the leg in (the body shows through);
`rings` sets the tube's density (coarse tubes fail the knee rule).
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import anim_synth as an  # noqa: E402
import edon_anim as ea  # noqa: E402
import edon_fit_rig as fr  # noqa: E402
import edon_garment as eg  # noqa: E402
import fitrig_synth as fs  # noqa: E402

TORSO = ("pelvis", "spine_01", "spine_02", "spine_03")


def body_rig():
    glb, _, _, _ = fs.character_glb()
    return fr.build(glb, fs.template_glb(), smooth=2, rigid_hands_below=0)[0]


def shirt(body, offset=0.015, poke=0.0, name="Shirt", bones=TORSO, texture=True):
    rig = ea.Rig(body)
    top = rig.J[np.arange(len(rig.P)), rig.W.argmax(1)]
    keep_j = {rig.joint(b) for b in bones}
    on = np.isin(top, list(keep_j))
    F = rig.F[on[rig.F].all(1)]
    used = np.unique(F)
    remap = np.full(len(rig.P), -1)
    remap[used] = np.arange(len(used))
    N = eg.vertex_normals(rig.P, rig.F)[used]
    P = rig.P[used] + offset * N
    if poke:
        front = P[:, 2] > np.percentile(P[:, 2], 80)
        mid = np.abs(P[:, 1] - np.median(P[front, 1])) < 0.05
        P[front & mid] -= (offset + poke) * N[front & mid]
    F = remap[F]
    uv = np.c_[(np.arctan2(P[:, 0], P[:, 2]) / (2 * np.pi)) + 0.5, (P[:, 1] - P[:, 1].min()) / np.ptp(P[:, 1])]
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": name, "mesh": 0}], "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    at = {"POSITION": fs._acc(g, chunks, P.astype("<f4"), 5126, "VEC3", 34962, True),
          "NORMAL": fs._acc(g, chunks, N.astype("<f4"), 5126, "VEC3", 34962),
          "TEXCOORD_0": fs._acc(g, chunks, uv.astype("<f4"), 5126, "VEC2", 34962)}
    prim = {"attributes": at, "indices": fs._acc(g, chunks, F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)}
    if texture:
        chunks.append((np.frombuffer(eg.png_rgb(8, 8, (40, 90, 200)), np.uint8), None))
        g["images"] = [{"bufferView": len(chunks) - 1, "mimeType": "image/png", "name": name + "_img"}]
        g["samplers"] = [{"magFilter": 9728, "minFilter": 9728}]
        g["textures"] = [{"sampler": 0, "source": 0}]
        g["materials"] = [{"name": name + "_mat", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0},
                                                                           "metallicFactor": 0.0}}]
        prim["material"] = 0
    g["meshes"].append({"name": name, "primitives": [prim]})
    return fs._glb(g, chunks)


def leg_rig(rings=49):
    return an.chain_glb(n_bones=3, rings=rings, names=("thigh_l", "calf_l", "foot_l"), sigma_bones=0.6, amp_deg=30.0)


def sleeve(body, y0=0.1, y1=1.1, offset=0.01, poke=0.0, name="Trousers", texture=True):
    rig = ea.Rig(body)
    inside = (rig.P[:, 1] >= y0) & (rig.P[:, 1] <= y1) & (np.linalg.norm(rig.P[:, [0, 2]], axis=1) > 1e-6)
    keep = inside[rig.F].all(1)
    return _cut(rig, keep, offset, poke, name, texture)


def _cut(rig, keep, offset, poke, name, texture):
    F = rig.F[keep]
    used = np.unique(F)
    remap = np.full(len(rig.P), -1)
    remap[used] = np.arange(len(used))
    N = eg.vertex_normals(rig.P, rig.F)[used]
    P = rig.P[used] + offset * N
    if poke:
        patch = (P[:, 2] > 0.5 * np.abs(P[:, [0, 2]]).max()) & (np.abs(P[:, 1] - np.median(P[:, 1])) < 0.06)
        P[patch] -= (offset + poke) * N[patch]
    return _static(P, N, remap[F], name, texture)


def _static(P, N, F, name, texture):
    uv = np.c_[(np.arctan2(P[:, 0], P[:, 2]) / (2 * np.pi)) + 0.5, (P[:, 1] - P[:, 1].min()) / max(np.ptp(P[:, 1]), 1e-9)]
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": name, "mesh": 0}], "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    at = {"POSITION": fs._acc(g, chunks, P.astype("<f4"), 5126, "VEC3", 34962, True),
          "NORMAL": fs._acc(g, chunks, N.astype("<f4"), 5126, "VEC3", 34962),
          "TEXCOORD_0": fs._acc(g, chunks, uv.astype("<f4"), 5126, "VEC2", 34962)}
    prim = {"attributes": at, "indices": fs._acc(g, chunks, F.reshape(-1).astype("<u4"), 5125, "SCALAR", 34963)}
    if texture:
        chunks.append((np.frombuffer(eg.png_rgb(8, 8, (40, 90, 200)), np.uint8), None))
        g["images"] = [{"bufferView": len(chunks) - 1, "mimeType": "image/png", "name": name + "_img"}]
        g["samplers"] = [{"magFilter": 9728, "minFilter": 9728}]
        g["textures"] = [{"sampler": 0, "source": 0}]
        g["materials"] = [{"name": name + "_mat", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0},
                                                                           "metallicFactor": 0.0}}]
        prim["material"] = 0
    g["meshes"].append({"name": name, "primitives": [prim]})
    return fs._glb(g, chunks)
