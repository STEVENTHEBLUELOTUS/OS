"""V9.9 (council handoff v2): gutter dilation in the texture cap, against the white triangles.

The V9.6 lane-2 finding: big3's white triangles point at the texture cap, not the collapse. The cap's box filter
averages each UV island's border texels with the gutter (the texels no triangle covers, white on Meshy atlases),
so triangles along island borders sample a washed-out rim after a 2048 -> 512 cap. Sigma's facade atlas used the
same fix ("edge-extended padding against mip bleed"): fill the gutter outward from each island before filtering.

SYNTHETIC fixture (tests/gutter_synth.py, shared with the kit self-test): a 256 x 256 white atlas with two light
islands, each 24 x 24 texels, starting on the last texel of an 8 x 8 cap cell; one quad per texel. It reproduces the
mechanism, not big3's numbers.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "acceptance"))
import edon_textures as tx  # noqa: E402
import white_tris as wt  # noqa: E402
from gutter_synth import CAP, ISLANDS, SIZE, atlas, glb, image0  # noqa: E402


def test_the_cap_turns_island_borders_white_without_gutter_dilation():
    src = glb()
    assert wt.white_triangles(src)["white_triangles"] == 0                  # full size: every sample is island
    out, rep = tx.downscale_glb_textures(src, CAP)                         # the V9.5 cap (gutter off)
    n = wt.white_triangles(out)["white_triangles"]
    assert n >= 150, n                                                     # left and top border rows of both islands
    assert rep["images"][0].get("gutter", {}).get("mode") in (None, "off")


def test_gutter_dilation_keeps_island_borders_their_colour():
    out, rep = tx.downscale_glb_textures(glb(), CAP, gutter="auto")
    assert wt.white_triangles(out)["white_triangles"] == 0
    g = rep["images"][0]["gutter"]
    assert g["mode"] == "auto" and g["action"] == "dilated" and g["passes"] >= 8
    assert g["island_texels"] == sum(n * n for _, n, _ in ISLANDS)         # seeds: texel centres under a triangle
    far = sum(2 * n + 1 for _, n, _ in ISLANDS)              # kept, not seeds: the corner texels past the far edges
    assert g["kept_texels"] == g["island_texels"] + far
    assert g["filled_texels"] == SIZE * SIZE - g["kept_texels"]             # every other gutter texel is filled
    small = image0(out)
    assert (small[..., :3] < 230).any(axis=-1).all()                       # not one near-white output texel


def test_cells_inside_an_island_are_the_plain_box_average():
    off = image0(tx.downscale_glb_textures(glb(), CAP)[0]).astype(int)
    on = image0(tx.downscale_glb_textures(glb(), CAP, gutter="auto")[0]).astype(int)
    for (x0, y0), n, col in ISLANDS:
        inner = slice((y0 + 8) // 8, (y0 + n) // 8), slice((x0 + 8) // 8, (x0 + n) // 8)   # cells wholly inside
        assert (on[inner] == off[inner]).all() and (on[inner][..., :3] == col).all()


def test_dilation_never_changes_an_island_texel():
    T = atlas(4, gutter=0)                                                 # RGBA, transparent black gutter
    mask = (T[..., 3] > 0)
    out, info = tx.dilate_gutter(T, mask, passes=6)
    assert (out[mask] == T[mask]).all() and out.dtype == np.uint8
    assert info["filled_texels"] == int((~mask).sum()) and info["ring_texels"] > 0
    ring = (~mask) & np.pad(mask, 1)[2:, 1:-1]                             # the gutter row just above each island
    assert (out[ring][..., 3] == 255).all()


def test_gutter_is_skipped_with_a_reason_where_it_would_be_wrong():
    for kw, why in (({"uv_offset": (1.0, 0.0)}, "outside 0-1"),
                    ({"tex_ext": {"KHR_texture_transform": {"scale": [2, 2]}}}, "KHR_texture_transform"),
                    ({"used": False}, "no primitive")):
        out, rep = tx.downscale_glb_textures(glb(**kw), CAP, gutter="auto")
        g = rep["images"][0]["gutter"]
        assert g["action"] == "skipped" and why in g["reason"], (kw, g)
        assert out == tx.downscale_glb_textures(glb(**kw), CAP)[0]         # then it is the plain cap


def test_gutter_off_is_the_v95_cap_and_bad_modes_are_refused():
    src = glb()
    assert tx.downscale_glb_textures(src, CAP)[0] == tx.downscale_glb_textures(src, CAP, gutter="off")[0]
    with pytest.raises(ValueError):
        tx.downscale_glb_textures(src, CAP, gutter="on")


@pytest.mark.skipif(tx._pillow() is None, reason="Pillow not installed")
def test_pillow_path_dilates_too():
    out, rep = tx.downscale_glb_textures(glb(), CAP, use_pillow=True, gutter="auto")
    assert rep["images"][0]["method"] == "pillow" and rep["images"][0]["gutter"]["action"] == "dilated"
    assert wt.white_triangles(out)["white_triangles"] == 0


def test_cli_dilates_by_default_and_off_restores_v95(tmp_path):
    (tmp_path / "in.glb").write_bytes(glb())
    assert tx.main([str(tmp_path / "in.glb"), str(tmp_path / "a.glb"), "--max-texture", str(CAP)]) == 0
    rep = json.loads((tmp_path / "a.textures.json").read_text())
    assert rep["images"][0]["gutter"]["action"] == "dilated" and rep["gutter"] == "auto"
    assert tx.main([str(tmp_path / "in.glb"), str(tmp_path / "b.glb"), "--max-texture", str(CAP),
                    "--gutter", "off"]) == 0
    assert (tmp_path / "b.glb").read_bytes() == tx.downscale_glb_textures(glb(), CAP)[0]


def test_runner_textures_command_passes_the_gutter_mode(tmp_path):
    import edon_studio_runner as runner
    (tmp_path / "in.glb").write_bytes(glb())
    for mode in ("off", "auto"):
        assert runner.main(["textures", str(tmp_path / "in.glb"), str(tmp_path / f"{mode}.glb"),
                            "--max-texture", str(CAP), "--gutter", mode]) == 0
        assert json.loads((tmp_path / f"{mode}.textures.json").read_text())["gutter"] == mode
    assert wt.white_triangles((tmp_path / "off.glb").read_bytes())["white_triangles"] >= 150
    assert wt.white_triangles((tmp_path / "auto.glb").read_bytes())["white_triangles"] == 0
