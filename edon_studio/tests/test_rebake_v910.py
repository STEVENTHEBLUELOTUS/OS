"""V9.10 texture re-bake (edon_rebake, acceptance/texture_rebake.py, acceptance/texture_fidelity.py).

On the leg fixture (tests/rebake_synth.py) the decimated build shows the white hem band stretched to the wrong
heights: 14% of its surface is off by more than 0.25 from the source. The tools that existed before V9.10 cannot
change that (the texture cap and gutter dilation filter the same texture on the same UVs); the re-bake must bring it
under 2%, change only image bytes, leave the normal map, and refuse meshes that are not in one frame.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import edon_gltf_fix as gf  # noqa: E402
import edon_rebake as rb  # noqa: E402
import rebake_synth as rs  # noqa: E402

TOOLS = HERE.parent / "acceptance"


@pytest.fixture(scope="module")
def files():
    s, t = rs.source(), rs.target()
    out, rep = rb.rebake(s, t)
    return {"source": s, "target": t, "out": out, "rep": rep}


def _views(raw):
    g, blob = gf.read_glb(raw)
    return g, [bytes(blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]) for v in g["bufferViews"]]


def test_closest_points_on_the_triangle_and_no_farther_than_a_dense_grid():
    rng = np.random.default_rng(1)
    n = 600
    a, b, c, p = (rng.normal(size=(n, 3)) for _ in range(4))
    bar, d2 = rb.closest_points(p, a, b, c)
    assert np.allclose(bar.sum(axis=1), 1) and bar.min() >= -1e-12
    q = bar[:, :1] * a + bar[:, 1:2] * b + bar[:, 2:] * c
    assert np.allclose(((p - q) ** 2).sum(axis=1), d2)
    g = np.linspace(0, 1, 101)
    U, V = np.meshgrid(g, g)
    keep = U + V <= 1
    U, V = U[keep], V[keep]
    for i in range(0, n, 20):
        pts = (1 - U - V)[:, None] * a[i] + U[:, None] * b[i] + V[:, None] * c[i]
        assert d2[i] <= ((pts - p[i]) ** 2).sum(axis=1).min() + 1e-12


def test_surface_search_is_exact_next_to_a_huge_triangle():
    """Small triangles beside one huge one: the k nearest samples can all be the small ones'; the certified search
    must still find the huge triangle when it is the nearest (brute force over every triangle agrees)."""
    rng = np.random.default_rng(2)
    small = rng.random((300, 3, 3)) * 0.02 + np.array([0.0, 0.0, 0.05])
    huge = np.array([[[-5.0, -5.0, 0.0], [5.0, -5.0, 0.0], [0.0, 5.0, 0.0]]])
    T = np.concatenate([small, huge])
    m = {"A": T[:, 0], "B": T[:, 1], "C": T[:, 2]}
    fn = np.cross(m["B"] - m["A"], m["C"] - m["A"])
    m["fn"] = fn / np.linalg.norm(fn, axis=1, keepdims=True)
    surf = rb.Surface(m)
    P = rng.random((400, 3)) * np.array([0.04, 0.04, 0.1]) - np.array([0.01, 0.01, 0.0])
    tri, bar, dist, fall = surf.nearest(P)
    nT = len(T)
    _, d2 = rb.closest_points(np.repeat(P, nT, axis=0), np.tile(m["A"], (len(P), 1)), np.tile(m["B"], (len(P), 1)),
                              np.tile(m["C"], (len(P), 1)))
    brute = np.sqrt(d2.reshape(len(P), nT).min(axis=1))
    assert surf.brute_force > 0                        # rows the k-nearest rounds could not certify, solved exactly
    assert np.allclose(dist, brute, atol=1e-12)
    assert (tri == nT - 1).any()                       # some answers are on the huge triangle


def test_fidelity_of_a_file_against_itself_is_zero():
    s = rs.source()
    f = rb.fidelity(s, s, points=5000)
    assert f["frame"]["same_frame"] and f["frame"]["median"] == 0
    assert f["diff_mean"] == 0 and f["off_share_0.25"] == 0


def test_fidelity_sees_the_stretched_hem(files):
    f = rb.fidelity(files["source"], files["target"], points=20000)
    assert f["frame"]["same_frame"]
    assert f["off_share_0.25"] >= 0.10, f                       # measured 0.1439 on this fixture


def test_rebake_brings_the_colours_back(files):
    before = rb.fidelity(files["source"], files["target"], points=20000)
    after = rb.fidelity(files["source"], files["out"], points=20000)
    assert after["off_share_0.25"] <= 0.02, after              # measured 0.0115
    assert after["off_share_0.25"] <= before["off_share_0.25"] / 5
    assert after["diff_mean"] < before["diff_mean"] / 5


def test_rebake_changes_image_bytes_only_and_leaves_the_normal_map(files):
    g0, v0 = _views(files["target"])
    g1, v1 = _views(files["out"])
    rep = files["rep"]
    assert rep["other_views_byte_identical"] is True
    changed = [i for i, (a, b) in enumerate(zip(v0, v1)) if a != b]
    base_view = g0["images"][0]["bufferView"]
    assert changed == [base_view] == rep["views_changed"]
    assert v0[g0["images"][1]["bufferView"]] == v1[g1["images"][1]["bufferView"]]       # the normal map
    for key in ("accessors", "meshes", "materials", "textures", "samplers", "nodes"):
        assert g0[key] == g1[key], key
    rows = {r["image"]: r for r in rep["images"]}
    assert rows[1]["skipped"].startswith("normal maps are never re-baked")
    assert rows[0]["size"] == [rs.TEX_T, rs.TEX_T] and rows[0]["normal_fallback"] == 0


def test_rebake_refuses_another_frame():
    with pytest.raises(rb.RebakeRefused, match="not in one frame"):
        rb.rebake(rs.source(), rs.target(shift=(0.15, 0.0, 0.0)))


def test_node_transforms_are_applied():
    """The same world positions under a node translation: one frame, and the same result as without it."""
    s = rs.source()
    t = rs.target(translation=(0.5, 0.0, 0.0))
    f = rb.fidelity(s, t, points=5000)
    assert f["frame"]["same_frame"] and f["frame"]["median"] < 1e-6
    ref = rb.fidelity(s, rs.target(), points=5000)
    assert f["off_share_0.25"] == ref["off_share_0.25"]


def test_texels_too_far_keep_their_colour():
    out, rep = rb.rebake(rs.source(), rs.target(), max_dist=1e-9)
    row = rep["images"][0]
    assert row["kept_too_far"] > 0.9 * row["covered_bake_texels"]
    g, v = _views(out)
    g0, v0 = _views(rs.target())
    import edon_textures as et
    w, h, ch, px = et.png_decode(v[g["images"][0]["bufferView"]])
    w0, h0, ch0, px0 = et.png_decode(v0[g0["images"][0]["bufferView"]])
    a = np.frombuffer(bytes(px), np.uint8).astype(int)
    b = np.frombuffer(bytes(px0), np.uint8).astype(int)
    assert np.abs(a - b).mean() < 2.0


def _run(tool, *args, cwd):
    return subprocess.run([sys.executable, "-I", str(TOOLS / tool), *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, timeout=600)


def test_cli_exit_codes(tmp_path):
    (tmp_path / "s.glb").write_bytes(rs.source())
    (tmp_path / "t.glb").write_bytes(rs.target())
    (tmp_path / "far.glb").write_bytes(rs.target(shift=(0.15, 0.0, 0.0)))
    assert _run("texture_rebake.py", "s.glb", cwd=tmp_path).returncode == 2
    assert _run("texture_rebake.py", "s.glb", "t.glb", "o.glb", "--bogus", cwd=tmp_path).returncode == 2
    r = _run("texture_rebake.py", "s.glb", "far.glb", "o.glb", cwd=tmp_path)
    assert r.returncode == 3 and "REFUSED" in r.stdout and not (tmp_path / "o.glb").exists()
    r = _run("texture_rebake.py", "s.glb", "t.glb", "o.glb", "--json", "r.json", cwd=tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "other views byte-identical True" in r.stdout
    import json
    rep = json.loads((tmp_path / "r.json").read_text())
    assert rep["fidelity_after"]["off_share_0.25"] < rep["fidelity_before"]["off_share_0.25"]
    assert _run("texture_fidelity.py", "s.glb", cwd=tmp_path).returncode == 2
    assert _run("texture_fidelity.py", "s.glb", "far.glb", cwd=tmp_path).returncode == 3
    r = _run("texture_fidelity.py", "s.glb", "o.glb", "--points", "5000", cwd=tmp_path)
    assert r.returncode == 0 and "TEXTURE_FIDELITY" in r.stdout
