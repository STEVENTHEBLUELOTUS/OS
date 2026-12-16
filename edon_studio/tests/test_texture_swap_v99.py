"""V9.9: acceptance/texture_swap.py, a master's texture on its capped game build, so the white-triangle check and
the gutter re-cap run on delivered files without Blender (V9.6 lane 2: "swap the textures to tell the mesh from the
texture"). SYNTHETIC: the gutter fixture (tests/gutter_synth.py) is the master; its plain 256 -> 32 cap is the build.
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "acceptance"))
import edon_gltf_fix as gf  # noqa: E402
import edon_textures as tx  # noqa: E402
import gutter_synth as gs  # noqa: E402
import texture_swap as ts  # noqa: E402
import white_tris as wt  # noqa: E402


def white(raw):
    return wt.white_triangles(raw)["white_triangles"]


def master_and_build():
    master = gs.glb()
    return master, tx.downscale_glb_textures(master, gs.CAP)[0]           # the V9.5 cap: the delivered build


def views(raw, skip_images=True):
    g, blob = gf.read_glb(raw)
    img_views = {im["bufferView"] for im in g.get("images", []) if "bufferView" in im}
    return [bytes(blob[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]])
            for i, v in enumerate(g["bufferViews"]) if not (skip_images and i in img_views)]


def with_emissive(raw, side, reverse=False):
    """Add a second image (an emissive texture, side x side) to a fixture GLB; reverse=True lists the images in the
    other order, so pairing by image index would cross them."""
    g, blob = gf.read_glb(raw)
    blob = bytearray(blob)
    png = gs._png(side, side, 3, bytes([250, 30, 30]) * (side * side))
    blob += b"\x00" * (-len(blob) % 4)
    g["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(png)})
    blob += png + b"\x00" * (-len(png) % 4)
    g["buffers"][0]["byteLength"] = len(blob)
    g["images"].append({"bufferView": len(g["bufferViews"]) - 1, "mimeType": "image/png"})
    g["textures"].append({"source": 1, "sampler": 0})
    g["materials"][0]["emissiveTexture"] = {"index": 1}
    if reverse:
        g["images"].reverse()
        for t in g["textures"]:
            t["source"] = 1 - t["source"]
    return gf.write_glb(g, bytes(blob))


def test_the_master_texture_on_the_build_tells_the_texture_from_the_mesh():
    master, build = master_and_build()
    assert white(build) >= 150                                             # the build as delivered
    out, rep = ts.swap(master, build)
    assert white(out) == 0                                                 # same mesh, full texture: no white
    assert gs.image0(out).tobytes() == gs.image0(master).tobytes()
    assert views(out) == views(build) and rep["other_views_byte_identical"]   # geometry and UVs untouched
    p = rep["pairs"][0]
    assert (p["target"]["size"], p["donor"]["size"], p["paired_by"]) == ([32, 32], [256, 256], "material slot")


def test_the_swapped_build_recaps_plain_or_dilated():
    master, build = master_and_build()
    swapped = ts.swap(master, build)[0]
    plain = tx.downscale_glb_textures(swapped, gs.CAP)[0]
    dilated = tx.downscale_glb_textures(swapped, gs.CAP, gutter="auto")[0]
    assert gs.image0(plain).tobytes() == gs.image0(build).tobytes()       # the plain re-cap is the delivered build
    assert white(plain) == white(build) >= 150 and white(dilated) == 0


def test_images_pair_by_material_slot_not_by_index():
    master, build = master_and_build()
    donor, target = with_emissive(master, 64), with_emissive(build, 8, reverse=True)
    out, rep = ts.swap(donor, target)
    pairs = {(p["target_image"], p["donor_image"]) for p in rep["pairs"]}
    assert pairs == {(1, 0), (0, 1)}                                       # base colour to base colour, emissive
    g, blob = gf.read_glb(out)
    base = g["images"][g["textures"][0]["source"]]
    v = g["bufferViews"][base["bufferView"]]
    assert tx.png_decode(bytes(blob[v["byteOffset"]:v["byteOffset"] + v["byteLength"]]))[:2] == (256, 256)
    assert white(out) == 0 and views(out) == views(target)


def test_refused_and_nothing_written_for_another_atlas(tmp_path):
    _, build = master_and_build()
    wide = gs.glb(T=np.full((128, 256, 3), 200, np.uint8))                 # 2:1, the build is 1:1
    (tmp_path / "d.glb").write_bytes(wide)
    (tmp_path / "t.glb").write_bytes(build)
    assert ts.main([str(tmp_path / "d.glb"), str(tmp_path / "t.glb"), str(tmp_path / "o.glb")]) == 3
    assert not (tmp_path / "o.glb").exists()


def test_unpaired_images_need_a_map(tmp_path):
    master, _ = master_and_build()
    unsampled = tx.downscale_glb_textures(gs.glb(used=False), gs.CAP)[0]   # no material slot samples its image
    (tmp_path / "d.glb").write_bytes(master)
    (tmp_path / "t.glb").write_bytes(unsampled)
    args = [str(tmp_path / "d.glb"), str(tmp_path / "t.glb"), str(tmp_path / "o.glb")]
    assert ts.main(args) == 3 and not (tmp_path / "o.glb").exists()
    assert ts.main(args + ["--map", "0:0", "--json", str(tmp_path / "r.json")]) == 0
    rep = json.loads((tmp_path / "r.json").read_text())
    assert rep["pairs"][0]["paired_by"] == "map" and rep["other_views_byte_identical"]
    assert gs.image0((tmp_path / "o.glb").read_bytes()).shape[:2] == (256, 256)
    assert ts.main(args + ["--map", "0:0", "--map", "0:0"]) == 3            # one target image, paired twice


def test_usage():
    assert ts.main([]) == 2 and ts.main(["a.glb", "b.glb"]) == 2 and ts.main(["a", "b", "c", "--map", "x"]) == 2


NODE = __import__("shutil").which("node")
VALIDATOR = HERE.parent / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = NODE is not None and (HERE.parent / "tools" / "node" / "node_modules" / "gltf-validator").exists()


@__import__("pytest").mark.skipif(not HAVE_VALIDATOR, reason="gltf-validator not installed (cd tools/node && npm install)")
def test_validator_lines_carry_the_real_severity(tmp_path):
    """V9.9: validate.mjs printed every message that was not an error as "W". On a CC0 Khronos sample (BoomBox) the
    summary said "warnings 0" under five "W" lines: they were hints (BUFFER_VIEW_TARGET_MISSING, severity 3)."""
    import subprocess
    g, blob = gf.read_glb(gs.glb())
    for v in g["bufferViews"]:
        v.pop("target", None)                                              # a hint, not a warning
    (tmp_path / "hint.glb").write_bytes(gf.write_glb(g, blob))
    out = subprocess.run([NODE, str(VALIDATOR), str(tmp_path / "hint.glb")], capture_output=True, text=True,
                         timeout=120).stdout
    assert "errors 0 warnings 0" in out and "  H BUFFER_VIEW_TARGET_MISSING" in out and "  W " not in out, out
