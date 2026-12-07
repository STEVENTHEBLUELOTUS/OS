"""Edon 3-D Labs & Studio v9.1 tests (stdlib + pytest; Node checks run only if node is present)."""
import array
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import edon_mesh_convert as conv  # noqa: E402
import edon_3d_studio_packager as pk  # noqa: E402

TOOLS = Path(os.environ.get("EDON_NODE_TOOLS", str(ROOT / "tools" / "node")))
NODE = shutil.which("node")
HAVE_NODE_TOOLS = bool(NODE) and (TOOLS / "node_modules" / "gltf-validator").exists()

TET_V = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)]
TET_T = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]


def make_3mf(objects, unit="millimeter"):
    xml = [f'<?xml version="1.0"?><model unit="{unit}" '
           'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>']
    for k, (V, T) in enumerate(objects):
        xml.append(f'<object id="{k + 1}" type="model"><mesh><vertices>')
        xml += [f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in V]
        xml.append("</vertices><triangles>")
        xml += [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in T]
        xml.append("</triangles></mesh></object>")
    xml.append("</resources><build/></model>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("3D/3dmodel.model", "".join(xml))
    return buf.getvalue()


def decode_glb(b: bytes):
    """Independent GLB reader: returns (json, positions list, indices list)."""
    magic, ver, total = struct.unpack_from("<4sII", b, 0)
    assert magic == b"glTF" and ver == 2 and total == len(b)
    jl, jt = struct.unpack_from("<I4s", b, 12)
    assert jt == b"JSON"
    j = json.loads(b[20:20 + jl])
    bl, bt = struct.unpack_from("<I4s", b, 20 + jl)
    assert bt == b"BIN\x00"
    binc = b[28 + jl:28 + jl + bl]
    prim = j["meshes"][0]["primitives"][0]

    def acc(i, typecode):
        a = j["accessors"][i]
        v = j["bufferViews"][a["bufferView"]]
        start = v["byteOffset"] + a.get("byteOffset", 0)
        n = a["count"] * {"SCALAR": 1, "VEC3": 3}[a["type"]]
        arr = array.array(typecode)
        arr.frombytes(binc[start:start + n * 4])
        assert v["byteOffset"] + v["byteLength"] <= len(binc)
        return list(arr)
    return j, acc(prim["attributes"]["POSITION"], "f"), acc(prim["indices"], "I")


# ------------------------------------------------------------------ converter
def test_glb_round_trip_positions_and_indices():
    m = conv.Mesh("t", array.array("f", [c for v in TET_V for c in v]), array.array("I", [i for t in TET_T for i in t]))
    j, pos, idx = decode_glb(conv.glb_bytes(m))
    assert pos == [float(c) for v in TET_V for c in v]
    assert idx == [i for t in TET_T for i in t]  # the v9.0 writer returned float bit patterns here
    assert max(idx) < len(pos) // 3
    acc = j["accessors"][j["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    assert acc["min"] == [0.0, 0.0, 0.0] and acc["max"] == [10.0, 10.0, 10.0]
    assert "NORMAL" in j["meshes"][0]["primitives"][0]["attributes"]


def test_normals_are_unit_length():
    m = conv.Mesh("t", array.array("f", [c for v in TET_V for c in v]), array.array("I", [i for t in TET_T for i in t]))
    n = conv.vertex_normals(m)
    for k in range(0, len(n), 3):
        assert abs((n[k] ** 2 + n[k + 1] ** 2 + n[k + 2] ** 2) ** 0.5 - 1.0) < 1e-5


@pytest.mark.parametrize("bad", [b"not a zip", b"", b"PK\x03\x04garbage"])
def test_bad_3mf_raises_instead_of_placeholder_box(bad):
    with pytest.raises(conv.Mesh3MFError):
        conv.parse_3mf(bad, "bad")


def test_3mf_without_model_or_geometry_raises():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme.txt", "x")
    with pytest.raises(conv.Mesh3MFError):
        conv.parse_3mf(buf.getvalue(), "nomodel")
    with pytest.raises(conv.Mesh3MFError):
        conv.parse_3mf(make_3mf([([], [])]), "empty")


def test_3mf_index_out_of_range_raises():
    with pytest.raises(conv.Mesh3MFError):
        conv.parse_3mf(make_3mf([(TET_V, [(0, 1, 9)])]), "oob")


def test_multi_object_indices_are_offset_per_mesh():
    shifted = [(x + 20, y, z) for x, y, z in TET_V]
    m = conv.parse_3mf(make_3mf([(TET_V, TET_T), (shifted, TET_T)]), "two")
    assert m.vertex_count == 8 and m.triangle_count == 8
    second = list(m.indices[12:])
    assert min(second) == 4 and max(second) == 7  # v9.0 offset per .model file, not per mesh


def test_units_and_axes_to_gltf_metres_y_up():
    m = conv.to_gltf_space(conv.parse_3mf(make_3mf([(TET_V, TET_T)]), "tet"))
    (mnx, mny, mnz), (mxx, mxy, mxz) = m.bounds()
    assert m.unit == "meter" and m.up_axis == "Y"
    assert abs((mxy - mny) - 0.010) < 1e-7          # 10 mm tall in Z -> 0.010 m in Y
    assert abs(mny) < 1e-9                          # feet on the ground
    assert abs((mnx + mxx) / 2) < 1e-7 and abs((mnz + mxz) / 2) < 1e-7


def test_target_height_scales_uniformly():
    m = conv.to_gltf_space(conv.parse_3mf(make_3mf([(TET_V, TET_T)]), "tet"), target_height_m=1.75)
    (_, mny, _), (_, mxy, _) = m.bounds()
    assert abs((mxy - mny) - 1.75) < 1e-5


def test_unknown_unit_raises():
    with pytest.raises(conv.Mesh3MFError):
        conv.parse_3mf(make_3mf([(TET_V, TET_T)], unit="furlong"), "u")


def test_fbx_has_geometry_model_and_connections():
    r = conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "tet")
    fbx = r["fbx"]
    for needed in ("Geometry: ", '"Model::tet", "Mesh"', "Connections:", 'C: "OO",1000001,1000002'):
        assert needed in fbx
    assert "PolygonVertexIndex: *12" in fbx and ",-2," in fbx  # last index of a triangle is ~i


def test_obj_counts():
    r = conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "tet")
    lines = r["obj"].splitlines()
    assert sum(l.startswith("v ") for l in lines) == 4 and sum(l.startswith("f ") for l in lines) == 4
    assert r["report"]["vertices"] == 4 and r["report"]["triangles"] == 4


@pytest.mark.skipif(not HAVE_NODE_TOOLS, reason="node + gltf-validator not installed")
def test_khronos_validator_reports_zero_errors(tmp_path):
    p = tmp_path / "tet.glb"
    p.write_bytes(conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "tet")["glb"])
    out = subprocess.run([NODE, str(TOOLS / "validate.mjs"), str(p)], capture_output=True, text=True, timeout=120)
    assert "errors 0 warnings 0" in out.stdout, out.stdout + out.stderr


@pytest.mark.skipif(not (HAVE_NODE_TOOLS and (TOOLS / "fbx_probe.mjs").exists()), reason="three.js probe not installed")
def test_threejs_fbxloader_reads_our_fbx(tmp_path):
    p = tmp_path / "tet.fbx"
    p.write_text(conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "tet")["fbx"])
    out = subprocess.run([NODE, str(TOOLS / "fbx_probe.mjs"), str(p)], capture_output=True, text=True, timeout=120)
    res = json.loads(out.stdout)["tet.fbx"]
    assert res.get("meshes") == 1 and res.get("triangles") == 4, res  # v9.0 FBX loaded as 0 meshes


# ------------------------------------------------------------------ discovery and packaging
@pytest.fixture()
def device_dir(tmp_path):
    """A fake device folder: a Meshy-style bundle (.fbx that is a zip), a GLB and a 3MF in zips."""
    d = tmp_path / "device"
    d.mkdir()
    glb = conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "tet")["glb"]
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("bundle/Character.fbx", b"Kaydara FBX Binary  \x00\x1a\x00" + b"\x00" * 64)
        z.writestr("bundle/Character.png", b"\x89PNG")
    with zipfile.ZipFile(d / "orion_pack.zip", "w") as z:
        z.writestr("export_Meshy_AI.fbx", inner.getvalue())   # the bundle
        z.writestr("prop.glb", glb)
    with zipfile.ZipFile(d / "print.zip", "w") as z:
        z.writestr("statue.3mf", make_3mf([(TET_V, TET_T)]))
    with zipfile.ZipFile(d / "also_named.zip", "w") as z:
        z.writestr("prop.glb", glb)                             # duplicate inner name
    (d / "broken.zip").write_bytes(b"PK\x03\x04 not really")
    return d


def test_discovery_unwraps_bundles_and_measures_glb(device_dir):
    assets, zips, errors = pk.discover_models([str(device_dir)])
    by_label = {a["label"]: a for a in assets}
    fbx = by_label["orion_pack -> Character.fbx"]
    assert fbx["format"] == "FBX" and fbx["source_type"] == "zip_nested"
    assert fbx["vertices"] is None and fbx["joints"] is None and fbx["measured"] is False  # no invented numbers
    glb = by_label["orion_pack -> prop.glb"]
    assert glb["vertices"] == 4 and glb["triangles"] == 4 and glb["joints"] == 0 and glb["animations"] == 0
    assert by_label["print -> statue.3mf"]["format"] == "3MF"
    assert zips == 4 and len(errors) == 1 and "broken.zip" in errors[0]["path"]


def test_read_asset_bytes_returns_real_inner_model(device_dir):
    assets, _, _ = pk.discover_models([str(device_dir)])
    fbx = next(a for a in assets if a["format"] == "FBX")
    assert pk.read_asset_bytes(fbx).startswith(b"Kaydara FBX Binary")


def test_build_pack_converts_3mf_and_excludes_originals_by_default(device_dir, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    res = pk.build_pack([str(device_dir)], str(out), timestamp="T1")
    assert res["originals_packed"] == 0
    names = zipfile.ZipFile(res["zip"]).namelist()
    assert any(n.endswith("statue.glb") for n in names) and any(n.endswith("statue.fbx") for n in names)
    assert not any("Original_Archives" in n for n in names)
    man = res["manifest"]
    assert man["converted_3mf"][0]["triangles"] == 4
    assert man["budget"]["measured_total"] == 4 + 4  # identical prop.glb copies count once (SHA-256) + 3MF
    assert next(m for m in man["models"] if m["format"] == "3MF")["triangles"] == 4
    assert man["budget"]["certified"] is False and man["budget"]["unmeasured_assets"] == 1  # the FBX
    plans = json.loads(zipfile.ZipFile(res["zip"]).read(
        "Edon_3D_Labs_Studio_Workspace/Studio_Configs/rig_plans.json"))
    assert all(p["status"] == "plan_only" for p in plans)


def test_include_originals_dedupes_names(device_dir, tmp_path):
    out = tmp_path / "out2"
    out.mkdir()
    (device_dir / "sub").mkdir()
    shutil.copy(device_dir / "print.zip", device_dir / "sub" / "print.zip")  # same file name, other folder
    res = pk.build_pack([str(device_dir)], str(out), include_originals=True, timestamp="T2")
    names = [n for n in zipfile.ZipFile(res["zip"]).namelist() if "Original_Archives" in n]
    assert any(n.endswith("print.zip") for n in names) and any(n.endswith("print_dup1.zip") for n in names)


def test_unique_arcname():
    used = set()
    assert pk.unique_arcname("d", "a.zip", used) == "d/a.zip"
    assert pk.unique_arcname("d", "a.zip", used) == "d/a_dup1.zip"
    assert pk.unique_arcname("d", "a.zip", used) == "d/a_dup2.zip"


def test_hud_has_real_urls_and_escapes_labels(device_dir):
    assets, z, _ = pk.discover_models([str(device_dir)])
    assets[0]["label"] = "</script><b>x"
    html = pk.hud_html(assets, z)
    assert '"three":"https://unpkg.com/three@0.160.0/build/three.module.js"' in html
    assert "](http" not in html                         # v9.0 had Markdown links in the importmap
    assert "</script><b>x" not in html


def test_hud_server_streams_nested_fbx_and_converted_3mf(device_dir, tmp_path):
    assets, z, _ = pk.discover_models([str(device_dir)])
    hud = tmp_path / "hud"
    hud.mkdir()
    (hud / "index.html").write_text(pk.hud_html(assets, z))
    server, url = pk.start_hud_server(str(hud), assets, open_browser=False)
    try:
        assert url.startswith("http://127.0.0.1:") and url.endswith("/index.html")
        base = url.rsplit("/", 1)[0]
        fbx = next(a for a in assets if a["format"] == "FBX")
        data = urllib.request.urlopen(f"{base}/stream_model?id={fbx['id']}", timeout=10).read()
        assert data.startswith(b"Kaydara FBX Binary")
        tmf = next(a for a in assets if a["format"] == "3MF")
        glb = urllib.request.urlopen(f"{base}/stream_model?id={tmf['id']}", timeout=10).read()
        assert decode_glb(glb)[2] == [i for t in TET_T for i in t]
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/stream_model?id=999", timeout=10)
    finally:
        server.shutdown()


def test_ual65_has_65_unique_bones():
    assert len(pk.UAL65_BONES) == 65 and len(set(pk.UAL65_BONES)) == 65
