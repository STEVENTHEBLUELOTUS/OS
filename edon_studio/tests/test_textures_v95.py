"""V9.5: texture downscale for the PS2 look (CLAUDE_CODE_NEXT_V9_1_4.md item 1; CLAUDE.md next work 2).

Decimated characters still carry 2048x2048 textures. edon_textures caps every embedded image at
--max-texture pixels on its longer side: decode, box-filter down, re-encode as PNG. The stdlib path
decodes PNG only; JPEG needs Pillow (optional). When an over-cap image cannot be resized the report
says textures_resized: false with a reason; nothing is skipped silently.

Every test here was written before edon_textures existed and failed with ModuleNotFoundError."""
import io
import json
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import edon_gltf_fix as gf  # noqa: E402
import edon_textures as tx  # noqa: E402

VALIDATE = ROOT / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = shutil.which("node") and (ROOT / "tools" / "node" / "node_modules").is_dir()
try:
    from PIL import Image  # test-only cross-check; the module itself never needs Pillow
    HAVE_PIL = True
except ImportError:  # pragma: no cover
    HAVE_PIL = False
needs_pil = pytest.mark.skipif(not HAVE_PIL, reason="Pillow not installed (cross-check only)")


# ------------------------------------------------------------------ fixtures (stdlib only)
def _png(w, h, channels, pixels: bytes) -> bytes:
    """Minimal PNG writer for fixtures (filter 0), independent of the module under test."""
    ctype = {1: 0, 2: 4, 3: 2, 4: 6}[channels]
    raw = b"".join(b"\x00" + pixels[y * w * channels:(y + 1) * w * channels] for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _gradient(w, h, channels):
    out = bytearray()
    for y in range(h):
        for x in range(w):
            px = [(x * 7 + y * 3) % 256, (x * 2 + y * 11) % 256, (x * y) % 256, 255 - (x % 256)]
            out += bytes(px[:channels])
    return bytes(out)


def _textured_quad_glb(images, samplers=None) -> bytes:
    """One textured quad. images: list of (bytes, mimeType). Geometry first, then image bytes."""
    pos = struct.pack("<12f", 0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0)
    uv = struct.pack("<8f", 0, 1, 1, 1, 1, 0, 0, 0)
    idx = struct.pack("<6H", 0, 1, 2, 0, 2, 3) + b"\x00\x00"
    blob = bytearray(pos + uv + idx)
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": 48, "target": 34962},
             {"buffer": 0, "byteOffset": 48, "byteLength": 32, "target": 34962},
             {"buffer": 0, "byteOffset": 80, "byteLength": 12, "target": 34963}]
    gl_images = []
    for data, mime in images:
        blob += b"\x00" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        gl_images.append({"bufferView": len(views) - 1, "mimeType": mime})
        blob += data
    blob += b"\x00" * (-len(blob) % 4)
    gltf = {
        "asset": {"version": "2.0", "generator": "edon test"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2,
                                    "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": i, "sampler": 0} for i in range(len(images))],
        "samplers": samplers or [{"magFilter": 9729, "minFilter": 9987}],
        "images": gl_images,
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3",
             "min": [0, 0, 0], "max": [1, 1, 0]},
            {"bufferView": 1, "componentType": 5126, "count": 4, "type": "VEC2"},
            {"bufferView": 2, "componentType": 5123, "count": 6, "type": "SCALAR"}],
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    return gf.write_glb(gltf, bytes(blob))


def _image_bytes(glb: bytes, i: int):
    g, b = gf.read_glb(glb)
    v = g["bufferViews"][g["images"][i]["bufferView"]]
    off = v.get("byteOffset", 0)
    return b[off:off + v["byteLength"]], g["images"][i].get("mimeType")


def _png_size(data: bytes):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def _jpeg(w, h) -> bytes:
    buf = io.BytesIO()
    Image.frombytes("RGB", (w, h), _gradient(w, h, 3)).save(buf, "JPEG", quality=90)
    return buf.getvalue()


# ------------------------------------------------------------------ PNG codec (stdlib)
def test_png_round_trip_all_channel_counts():
    for ch in (1, 2, 3, 4):
        px = _gradient(13, 7, ch)
        w, h, c, out = tx.png_decode(_png(13, 7, ch, px))
        assert (w, h, c) == (13, 7, ch)
        assert out == px
        w2, h2, c2, out2 = tx.png_decode(tx.png_encode(13, 7, ch, px))
        assert (w2, h2, c2, out2) == (13, 7, ch, px)


@needs_pil
def test_stdlib_decoder_matches_pillow_on_real_filtered_pngs():
    """Pillow writes adaptive per-row filters (Sub/Up/Average/Paeth); all must decode exactly."""
    for mode, ch in (("L", 1), ("LA", 2), ("RGB", 3), ("RGBA", 4)):
        im = Image.frombytes(mode, (37, 23), _gradient(37, 23, ch))
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        w, h, c, out = tx.png_decode(buf.getvalue())
        assert (w, h, c) == (37, 23, ch)
        assert out == im.tobytes()


@needs_pil
def test_palette_png_with_transparency_expands_to_rgba():
    im = Image.frombytes("RGBA", (9, 5), _gradient(9, 5, 4)).quantize(colors=16)
    im.info["transparency"] = 0
    buf = io.BytesIO()
    im.save(buf, "PNG", transparency=0)
    w, h, c, out = tx.png_decode(buf.getvalue())
    ref = Image.open(io.BytesIO(buf.getvalue())).convert("RGBA").tobytes()
    assert (w, h, c) == (9, 5, 4)
    assert out == ref


def test_encoder_output_is_a_valid_png_for_pillow():
    if not HAVE_PIL:
        pytest.skip("Pillow not installed (cross-check only)")
    px = _gradient(20, 10, 3)
    im = Image.open(io.BytesIO(tx.png_encode(20, 10, 3, px)))
    assert im.size == (20, 10) and im.mode == "RGB" and im.tobytes() == px


# ------------------------------------------------------------------ box filter
def test_box_filter_averages_exactly():
    # 4x2 grey -> 2x1: each output pixel is the rounded mean of a 2x2 block
    px = bytes([0, 10, 100, 200,
                20, 30, 101, 255])
    w, h, out = tx.box_downscale(4, 2, 1, px, 2, 1)
    assert (w, h) == (2, 1)
    assert list(out) == [round((0 + 10 + 20 + 30) / 4), round((100 + 200 + 101 + 255) / 4)]


def test_target_size_keeps_aspect_and_never_upscales():
    assert tx.target_size(2048, 2048, 256) == (256, 256)
    assert tx.target_size(2048, 1024, 256) == (256, 128)
    assert tx.target_size(1000, 3000, 512) == (171, 512)
    assert tx.target_size(200, 100, 256) == (200, 100)


def test_non_integer_factor_still_covers_every_source_pixel():
    w, h, out = tx.box_downscale(5, 3, 1, bytes([90] * 15), 2, 2)
    assert (w, h) == (2, 2) and list(out) == [90, 90, 90, 90]


# ------------------------------------------------------------------ GLB rewrite
def test_png_texture_is_capped_with_stdlib_and_geometry_is_unchanged():
    png = _png(64, 32, 3, _gradient(64, 32, 3))
    src = _textured_quad_glb([(png, "image/png")])
    out, rep = tx.downscale_glb_textures(src, 16, use_pillow=False)

    data, mime = _image_bytes(out, 0)
    assert mime == "image/png"
    assert _png_size(data) == (16, 8)
    assert rep["textures_resized"] is True
    assert rep["images"][0]["method"] == "stdlib"
    assert rep["images"][0]["before"]["size"] == [64, 32]
    assert rep["images"][0]["after"]["size"] == [16, 8]
    g0, b0 = gf.read_glb(src)
    g1, b1 = gf.read_glb(out)
    for view in (0, 1, 2):  # positions, UVs, indices: same bytes, same accessors
        v0, v1 = g0["bufferViews"][view], g1["bufferViews"][view]
        assert b0[v0["byteOffset"]:v0["byteOffset"] + v0["byteLength"]] == \
            b1[v1["byteOffset"]:v1["byteOffset"] + v1["byteLength"]]
    assert g1["accessors"] == g0["accessors"]
    assert g1["buffers"][0]["byteLength"] == len(b1)


def test_downscaled_pixels_are_the_box_average():
    px = _gradient(8, 8, 3)
    src = _textured_quad_glb([(_png(8, 8, 3, px), "image/png")])
    out, _ = tx.downscale_glb_textures(src, 2, use_pillow=False)
    w, h, c, got = tx.png_decode(_image_bytes(out, 0)[0])
    want = tx.box_downscale(8, 8, 3, px, 2, 2)[2]
    assert (w, h, c) == (2, 2, 3) and got == want


def test_image_under_the_cap_is_left_byte_identical():
    png = _png(16, 16, 4, _gradient(16, 16, 4))
    src = _textured_quad_glb([(png, "image/png")])
    out, rep = tx.downscale_glb_textures(src, 256, use_pillow=False)
    assert _image_bytes(out, 0) == (png, "image/png")
    assert rep["textures_resized"] is True
    assert rep["images"][0]["action"] == "kept (under cap)"


@needs_pil
def test_jpeg_without_pillow_reports_textures_resized_false():
    jpg = _jpeg(64, 64)
    src = _textured_quad_glb([(jpg, "image/jpeg"), (_png(64, 64, 3, _gradient(64, 64, 3)), "image/png")])
    out, rep = tx.downscale_glb_textures(src, 32, use_pillow=False)
    assert rep["textures_resized"] is False
    jrow = rep["images"][0]
    assert jrow["action"] == "not resized"
    assert "JPEG" in jrow["reason"] and "Pillow" in jrow["reason"]
    assert _image_bytes(out, 0) == (jpg, "image/jpeg")          # untouched, not dropped
    assert _png_size(_image_bytes(out, 1)[0]) == (32, 32)      # the PNG is still done


@needs_pil
def test_jpeg_with_pillow_is_resized_and_reencoded_as_png():
    src = _textured_quad_glb([(_jpeg(64, 48), "image/jpeg")])
    out, rep = tx.downscale_glb_textures(src, 16, use_pillow=True)
    data, mime = _image_bytes(out, 0)
    assert mime == "image/png" and _png_size(data) == (16, 12)
    assert rep["textures_resized"] is True and rep["images"][0]["method"] == "pillow"


def test_nearest_option_sets_ps2_samplers():
    src = _textured_quad_glb([(_png(8, 8, 3, _gradient(8, 8, 3)), "image/png")])
    out, rep = tx.downscale_glb_textures(src, 256, use_pillow=False, nearest=True)
    g, _ = gf.read_glb(out)
    assert g["samplers"] == [{"magFilter": 9728, "minFilter": 9984}]
    assert rep["samplers_set_nearest"] == 1


def test_texture_without_sampler_gets_a_nearest_one():
    src = _textured_quad_glb([(_png(8, 8, 3, _gradient(8, 8, 3)), "image/png")])
    g, b = gf.read_glb(src)
    del g["samplers"]
    for t in g["textures"]:
        del t["sampler"]
    out, _ = tx.downscale_glb_textures(gf.write_glb(g, b), 256, use_pillow=False, nearest=True)
    g2, _ = gf.read_glb(out)
    assert all(g2["samplers"][t["sampler"]]["magFilter"] == 9728 for t in g2["textures"])


def test_external_uri_image_is_reported_not_skipped_silently():
    src = _textured_quad_glb([(_png(64, 64, 3, _gradient(64, 64, 3)), "image/png")])
    g, b = gf.read_glb(src)
    g["images"].append({"uri": "base_color.png"})
    out, rep = tx.downscale_glb_textures(gf.write_glb(g, b), 32, use_pillow=False)
    row = rep["images"][1]
    assert row["action"] == "not resized" and "external" in row["reason"]
    assert rep["textures_resized"] is False


def test_unused_bufferview_gaps_are_not_kept_and_offsets_are_aligned():
    src = _textured_quad_glb([(_png(64, 64, 3, _gradient(64, 64, 3)), "image/png")])
    out, _ = tx.downscale_glb_textures(src, 8, use_pillow=False)
    g, b = gf.read_glb(out)
    assert all(v.get("byteOffset", 0) % 4 == 0 for v in g["bufferViews"])
    assert len(out) < len(src)


def test_refuses_bad_cap():
    src = _textured_quad_glb([(_png(8, 8, 3, _gradient(8, 8, 3)), "image/png")])
    with pytest.raises(ValueError):
        tx.downscale_glb_textures(src, 0)


# ------------------------------------------------------------------ CLI + Khronos
def test_runner_textures_command_writes_glb_and_report(tmp_path):
    import edon_studio_runner as runner
    src = tmp_path / "in.glb"
    out = tmp_path / "out.glb"
    rep = tmp_path / "rep.json"
    src.write_bytes(_textured_quad_glb([(_png(64, 64, 3, _gradient(64, 64, 3)), "image/png")]))
    code = runner.main(["textures", str(src), str(out), "--max-texture", "256", "--no-pillow",
                        "--report", str(rep)])
    assert code == 0 and out.is_file()
    r = json.loads(rep.read_text())
    assert r["max_texture"] == 256 and r["textures_resized"] is True
    assert r["input_sha256"] and r["output_sha256"]


def test_runner_refuses_to_overwrite_its_input(tmp_path):
    import edon_studio_runner as runner
    src = tmp_path / "in.glb"
    src.write_bytes(_textured_quad_glb([(_png(8, 8, 3, _gradient(8, 8, 3)), "image/png")]))
    assert runner.main(["textures", str(src), str(src), "--max-texture", "256"]) == 2


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="Node validator not installed")
def test_khronos_zero_errors_after_downscale(tmp_path):
    src = _textured_quad_glb([(_png(64, 32, 4, _gradient(64, 32, 4)), "image/png")])
    out = tmp_path / "out.glb"
    out.write_bytes(tx.downscale_glb_textures(src, 16, use_pillow=False, nearest=True)[0])
    res = subprocess.run(["node", str(VALIDATE), str(out)], capture_output=True, text=True)
    assert " errors 0 " in res.stdout, res.stdout
