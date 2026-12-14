"""V9.6 (Lane 2): joint zones (hands, neck, knees), UV seam modes, island coverage and the white-triangle counter.

The Blender tests decimate a small version of tests/seam_synth.py's figure (sawtooth hem seams on the upper arms and
thighs, five-finger hands) to 2,400 triangles in each mode.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import edon_joint_zones as jz  # noqa: E402
import edon_region_alloc as ra  # noqa: E402
import edon_textures as et  # noqa: E402
import edon_uv_cover as uc  # noqa: E402
import fitrig_synth as fs  # noqa: E402
import seam_synth as ss  # noqa: E402

sys.path.insert(0, str(ROOT / "acceptance"))
import white_tris as wt  # noqa: E402

BLENDER = shutil.which("blender")
SCRIPT = ROOT / "acceptance" / "blender_region_decimate.py"
HEMS = (0.5, 3, 2)


# ---------------------------------------------------------------- island coverage (numpy)
def _u_island():
    """A U-shaped island: bottom bar plus two posts; the notch between the posts is gutter."""
    rects = [(0.1, 0.1, 0.9, 0.4), (0.1, 0.4, 0.3, 0.9), (0.7, 0.4, 0.9, 0.9)]
    UV, F = [], []
    for x0, y0, x1, y1 in rects:
        b = len(UV)
        UV += [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        F += [(b, b + 1, b + 2), (b, b + 2, b + 3)]
    return np.array(UV), np.array(F)


def test_cover_flags_a_chord_over_a_notch():
    UV, F = _u_island()
    mask = uc.coverage_mask(UV, F, res=128)
    tri = np.array([(0.2, 0.85), (0.8, 0.85), (0.5, 0.45), (0.15, 0.15), (0.85, 0.15), (0.5, 0.35)])
    off = uc.off_island(mask, tri, np.array([(0, 1, 2), (3, 4, 5)]))
    assert off[0] >= 0.5          # spans the notch: most of it samples the gutter
    assert off[1] == 0.0          # inside the bottom bar
    rep = uc.report(mask, tri, np.array([(0, 1, 2), (3, 4, 5)]))
    assert rep["off_island_triangles"] == 1


def test_source_figure_is_clean_against_its_own_islands():
    glb, info = ss.character(rings=12, seg=16, hems=HEMS)
    P, UV, F = ss.read_glb_mesh(glb)
    mask = uc.coverage_mask(UV, F)
    rep = uc.report(mask, UV, F, P)
    assert rep["off_island_triangles"] == 0 and rep["off_island_area_share"] == 0.0
    assert ss.cross_island_triangles(UV, F) == 0
    assert info["hems"] == list(HEMS) and info["atlas"]["cells_used"] > 20      # hems add cells


# ---------------------------------------------------------------- white-triangle counter
def _textured_glb(png, mime="image/png", sampler=None):
    """Three triangles: two on a red island, one on the white gutter sharing a position with a red one (a seam)."""
    P = np.array([(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0), (2, 0, 0), (1, 1, 0)], "<f4")
    UV = np.array([(0.0, 0.0), (0.5, 0.0), (0.0, 0.5), (0.5, 0.5),
                   (0.6, 0.6), (0.95, 0.6), (0.6, 0.95)], "<f4")
    F = np.array([0, 1, 2, 1, 3, 2, 4, 5, 6], "<u4")
    g = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [], "accessors": [], "bufferViews": []}
    chunks = []
    pa = fs._acc(g, chunks, P, 5126, "VEC3", 34962, True)
    ta = fs._acc(g, chunks, UV, 5126, "VEC2", 34962)
    ia = fs._acc(g, chunks, F, 5125, "SCALAR", 34963)
    chunks.append((np.frombuffer(png, np.uint8), None))
    g["images"] = [{"bufferView": len(chunks) - 1, "mimeType": mime}]
    g["textures"] = [{"source": 0, **({"sampler": 0} if sampler else {})}]
    if sampler:
        g["samplers"] = [sampler]
    g["materials"] = [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}]
    g["meshes"].append({"primitives": [{"attributes": {"POSITION": pa, "TEXCOORD_0": ta}, "indices": ia,
                                        "material": 0}]})
    return fs._glb(g, chunks)


def _png_red_island(n=32):
    px = bytearray(b"\xff\xff\xff" * n * n)                  # white gutter
    for y in range(n // 2):
        for x in range(n // 2):
            px[(y * n + x) * 3:(y * n + x) * 3 + 3] = b"\xcc\x10\x10"
    return et.png_encode(n, n, 3, bytes(px))


def test_white_tris_counts_gutter_triangles_and_seams():
    rep = wt.white_triangles(_textured_glb(_png_red_island()))
    assert rep["triangles"] == 3 and rep["white_triangles"] == 1 and rep["white_on_seams"] == 1
    prim = rep["primitives"][0]
    assert prim["gutter_mean_rgb"] == [1.0, 1.0, 1.0] and 0.6 < prim["gutter_share"] < 0.8


def test_white_tris_never_reports_zero_for_an_undecodable_texture(monkeypatch):
    monkeypatch.setattr(et, "_pillow", lambda: None)
    rep = wt.white_triangles(_textured_glb(b"\xff\xd8\xff\xe0" + b"\x00" * 60, mime="image/jpeg"))
    assert rep["primitives"][0]["white_triangles"] is None and rep["unmeasured_primitives"] == 1


# ---------------------------------------------------------------- zone planning and finding (numpy)
def test_zone_goals_shares_and_cap():
    g, rest, note = ra.zone_goals(2300, {z: 1000 for z in ra.ZONES}, 40000, 4300)
    assert [g[z] for z in ra.ZONES] == [211, 211, 108, 108, 108] and rest == 1554 and note == "zones at their shares"
    g, rest, _ = ra.zone_goals(2300, {z: 2000 for z in ra.ZONES}, 40000, 4300)
    assert [g[z] for z in ra.ZONES] == [211, 211, 115, 115, 115] and rest == 1533    # body survival 2300/40000 x 2000
    g, rest, note = ra.zone_goals(1505, {z: 2000 for z in ra.ZONES}, 40000, 4300)
    assert sum(g.values()) <= 0.45 * 1505 + 1 and "45%" in note
    g, _, _ = ra.zone_goals(2300, {"hand_l": 50, "hand_r": 50, "neck": 10, "knee_l": 10, "knee_r": 10}, 40000, 4300)
    assert g["hand_l"] == 50 and g["neck"] == 10                     # never more than the zone has


def test_find_zones_lands_on_the_joints():
    glb, P, B, V = fs.character_glb()
    from edon_gltf_fix import read_glb
    from edon_fit_rig import accessor
    g, blob = read_glb(glb)
    prim = g["meshes"][0]["primitives"][0]
    Vg = accessor(g, blob, prim["attributes"]["POSITION"])
    F = accessor(g, blob, prim["indices"]).astype(np.int64).reshape(-1, 3)
    Vz = ra.normalize_zup_positions(np.c_[Vg[:, 0], -Vg[:, 2], Vg[:, 1]])     # glTF Y-up -> Blender Z-up
    zid, rep = jz.find_zones(Vz, F)
    for z in jz.ZONES:
        assert (zid == jz.ZONE_ID[z]).sum() > 0, z
    assert not rep.get("flags")
    y0, h = Vg[:, 1].min(), np.ptp(Vg[:, 1])                      # ground truth: the figure's joints, in heights
    L = rep["landmarks"]
    for joint, z in (("calf_l", L["knee_z"]), ("hand_l", L["wrist_l"][2]), ("hand_r", L["wrist_r"][2]),
                     ("neck_01", L["neck_z"])):
        assert abs((P[joint][1] - y0) / h - z / rep["height"]) < 0.03, (joint, z)


# ---------------------------------------------------------------- Blender: every mode on the hem figure
@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    if BLENDER is None:
        pytest.skip("Blender not installed")
    d = tmp_path_factory.mktemp("v96")
    glb, info = ss.character(rings=18, seg=24, hems=HEMS)
    src = d / "fig.glb"
    src.write_bytes(glb)
    out = {"info": info, "src": src}
    for name, extra in (("v95", ["--uv-seams", "off", "--joint-zones", "off"]), ("default", []),
                        ("guard", ["--uv-seams", "guard"]), ("lock", ["--uv-seams", "lock"])):
        o, r = d / f"{name}.glb", d / f"{name}.json"
        p = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", str(SCRIPT), "--", str(src), str(o), str(r),
                            "--budget", "2400"] + extra, capture_output=True, text=True, timeout=900)
        rec = {"exit": p.returncode, "report": json.loads(r.read_text())}
        if o.exists():
            rec["mesh"] = ss.read_glb_mesh(o.read_bytes())
        out[name] = rec
    return out


def _hand_tris(run, info):
    P, UV, F = run["mesh"]
    return [ss.hand_triangles(P, F, info["hands"][s]) for s in ("l", "r")]


def test_v95_path_is_kept_by_the_off_flags(runs):
    r = runs["v95"]
    assert r["exit"] == 0 and r["report"]["result"] == "PASS"
    assert r["report"]["joint_zones"] == {"mode": "off"} and "zones" not in r["report"]["gates"]
    assert r["report"]["uv_seams"]["mode"] == "off" and "uv_seam_vertices_guarded" not in r["report"]["density_normalization"]


def test_default_is_zones_on_seams_off(runs):
    r = runs["default"]["report"]
    assert r["joint_zones"]["mode"] == "on" and r["uv_seams"]["mode"] == "off"


def test_zones_keep_more_hand_triangles_and_pass_their_gate(runs):
    info = runs["info"]
    old, new = _hand_tris(runs["v95"], info), _hand_tris(runs["default"], info)
    r = runs["default"]["report"]
    assert runs["default"]["exit"] == 0 and r["gates"]["zones"] is True and r["final_triangles"] <= 2400
    for o, n in zip(old, new):
        assert n >= 1.2 * o, (old, new)           # V9.5 gives the hands what the body collapse leaves them
    for z, goal in r["joint_zones"]["goals"].items():
        assert r["joint_zones"]["achieved"][z] >= min(goal, r["joint_zones"]["raw"][z])


def test_lock_fails_honestly_when_seams_exceed_the_goal(runs):
    r = runs["lock"]
    assert r["exit"] == 3 and "exceed the budget" in r["report"]["result"]
    assert "mesh" not in r                                       # nothing is shipped


def test_guard_spares_seams_and_still_meets_the_budget(runs):
    r = runs["guard"]
    rep = r["report"]
    assert r["exit"] == 0 and rep["final_triangles"] <= 2400
    body = rep["attempts"][-1]["regions"]["body"]
    assert body["uv_seam_vertices_guarded"] > 0
    assert rep["uv_seams"]["result_cover"]["triangles"] == rep["final_triangles"]
    P, UV, F = r["mesh"]
    assert ss.cross_island_triangles(UV, F) == 0
