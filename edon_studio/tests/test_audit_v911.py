"""Tests for edon_fbx_reader, edon_audit and edon_fixtures (v9.1.1)."""
import array
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_audit as au  # noqa: E402
import edon_fbx_reader as fr  # noqa: E402
import edon_fixtures as fx  # noqa: E402
import edon_mesh_convert as conv  # noqa: E402
import edon_3d_studio_packager as pk  # noqa: E402
import fbx_builder as fb  # noqa: E402

TOOLS = Path(os.environ.get("EDON_NODE_TOOLS", str(ROOT / "tools" / "node")))
NODE = shutil.which("node")
HAVE_VALIDATOR = bool(NODE) and (TOOLS / "node_modules" / "gltf-validator").exists()


def tetra_mesh(scale=1.0):
    V = [(0, 0, 0), (scale, 0, 0), (0, scale, 0), (0, 0, scale)]
    T = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    return conv.Mesh("t", positions=array.array("f", [c for v in V for c in v]),
                     indices=array.array("I", [i for t in T for i in t]))


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)


# ------------------------------------------------------------------ FBX reader
@pytest.mark.parametrize("version", [7400, 7500])
@pytest.mark.parametrize("compress", [True, False])
def test_fbx_triangle_plus_quad_is_three_triangles(version, compress):
    m = fr.measure_fbx(fb.build_fbx([fb.TRI_QUAD], version=version, compress=compress))
    assert (m["triangles"], m["polygons"], m["vertices"], m["geometries"]) == (3, 2, 6, 1)
    assert m["fbx_version"] == version and m["fbx_encoding"] == "binary" and m["container"] == "file"


def test_fbx_instancing_reports_unique_and_per_use_counts():
    m = fr.measure_fbx(fb.build_fbx([fb.TRI_QUAD], models_per_mesh=2))
    assert m["triangles"] == 3 and m["triangles_instanced"] == 6 and m["models"] == 2


def test_fbx_bones_are_counted_from_limbnode_models():
    m = fr.measure_fbx(fb.build_fbx([fb.TRI_QUAD], bones=5))
    assert m["bones"] == 5 and m["bone_names_unique"] == 5


def test_fbx_junk_after_magic_is_an_error_not_a_zero():
    for junk in (b"\x00" * 64, b"\x01" * 40, b""):
        with pytest.raises(fr.FBXError):
            fr.measure_fbx(fb.MAGIC + junk)


def test_fbx_truncation_never_yields_a_wrong_number():
    data = fb.build_fbx([fb.TRI_QUAD], version=7500)
    for cut in range(0, len(data), 7):
        try:
            m = fr.measure_fbx(data[:cut])
        except fr.FBXError:
            continue
        assert m["triangles"] == 3, f"cut at {cut} returned {m['triangles']}"


def test_not_an_fbx_is_an_error():
    with pytest.raises(fr.FBXError):
        fr.measure_fbx(b"hello world, definitely not a model")


def test_ascii_fbx_from_our_own_converter_round_trips():
    text = conv.fbx_ascii_text(tetra_mesh()).encode()
    m = fr.measure_fbx(text)
    assert m["fbx_encoding"] == "ascii" and m["triangles"] == 4 and m["vertices"] == 4


def test_zip_bundle_is_unwrapped_and_flagged():
    inner = fb.build_fbx([fb.TRI_QUAD])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("pack/Hero.fbx", inner)
        z.writestr("pack/Hero_diffuse.png", b"\x89PNG")
    m = fr.measure_fbx(buf.getvalue())
    assert m["container"] == "zip_bundle" and m["bundle_inner_name"] == "pack/Hero.fbx" and m["triangles"] == 3


def test_zip_bundle_with_two_fbx_is_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.fbx", fb.build_fbx([fb.TRI_QUAD]))
        z.writestr("b.fbx", fb.build_fbx([fb.TRI_QUAD]))
    with pytest.raises(fr.FBXError):
        fr.measure_fbx(buf.getvalue())


# ------------------------------------------------------------------ other probes
def test_obj_quad_counts_two_triangles():
    raw = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n"
    m = au.probe_obj(raw)
    assert m["vertices"] == 4 and m["triangles"] == 2


def test_obj_without_vertices_is_unmeasured():
    assert au.measure_model("OBJ", b"# empty\n")["triangles"] is None


def test_gltf_json_matches_glb():
    glb = conv.glb_bytes(tetra_mesh())
    clen = struct.unpack_from("<I", glb, 12)[0]
    assert au.probe_gltf(glb[20:20 + clen]) == au.probe_glb(glb)


def test_truncated_glb_is_unmeasured_not_zero():
    m = au.measure_model("GLB", conv.glb_bytes(tetra_mesh())[:-10])
    assert m["triangles"] is None and m["measured"] is False and "truncated" in m["error"]


def test_triangle_strip_primitive_counts_n_minus_two():
    j = {"accessors": [{"count": 5}, {"count": 5}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 5}]}]}
    assert au._count_gltf_json(j)["triangles"] == 3


def test_3mf_is_measured_and_bad_3mf_is_not(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_edon_studio_v91 import make_3mf, TET_V, TET_T
    assert au.measure_model("3MF", make_3mf([(TET_V, TET_T)]))["triangles"] == 4
    assert au.measure_model("3MF", b"PK\x03\x04 nope")["triangles"] is None


# ------------------------------------------------------------------ sensitive names
@pytest.mark.parametrize("name", ["NUANCE_API_Key.zip", ".env", ".env.local", "NUANCE_API_Key.env", "id_rsa",
                                  "server.pem", "my-api-key.txt", "apiKey.json", "client_secret.zip",
                                  "passwords.zip", "tokens.zip"])
def test_key_like_names_are_sensitive(name):
    assert au.is_sensitive_name(name)


@pytest.mark.parametrize("name", ["female_secretary.zip", "keyframes.glb", "monkey_king.obj", "Leo.glb",
                                  "tokenizer_demo.obj", "environment_assets.fbx", "turkey.zip"])
def test_ordinary_names_are_not_sensitive(name):
    assert not au.is_sensitive_name(name)


# ------------------------------------------------------------------ report
def build_dir(tmp_path, with_bad_fbx=False):
    same = conv.glb_bytes(tetra_mesh(1.0))
    make_zip(tmp_path / "v1.zip", {"a/tet.glb": same, "hero.fbx": fb.build_fbx([fb.TRI_QUAD])})
    make_zip(tmp_path / "v2.zip", {"copy/tet.glb": same, "hero.fbx": fb.build_fbx([fb.TRI_QUAD]),
                                   "other.glb": conv.glb_bytes(tetra_mesh(2.0))})
    make_zip(tmp_path / "NUANCE_API_Key.zip", {"NUANCE_API_Key.env": b"KEY=sk-live-LEAK"})
    if with_bad_fbx:
        make_zip(tmp_path / "bad.zip", {"x.fbx": b"Kaydara FBX Binary  \x00\x1a\x00" + b"\x00" * 50})
    skipped, errors = [], []
    assets, zc, errors = au.scan_dirs([str(tmp_path)], skipped, errors)
    return au.build_audit_report(assets, zc, errors, skipped), skipped


def test_report_counts_distinct_models_once_and_certifies(tmp_path):
    rep, skipped = build_dir(tmp_path)
    b = rep["budget"]
    assert rep["model_entries_seen"] == 5 and b["unique_models"] == 3
    assert b["measured_total"] == 4 + 4 + 3          # tet(1.0) + tet(2.0) + the FBX tri+quad
    assert b["duplicate_files"] == 2 and b["duplicate_triangles"] == 4 + 3
    assert b["raw_total_with_duplicates"] == 18 and b["certified"] is True
    assert rep["skipped_key_or_secret_items"] == 1 and len(skipped) == 1
    assert "sk-live" not in json.dumps(rep) and "NUANCE" not in json.dumps(rep)


def test_one_unmeasured_model_blocks_certification_and_is_listed(tmp_path):
    rep, _ = build_dir(tmp_path, with_bad_fbx=True)
    b = rep["budget"]
    assert b["unmeasured_assets"] == 1 and b["certified"] is False and "at least 11" in b["certification_note"]
    assert len(rep["unmeasured_models"]) == 1 and rep["unmeasured_models"][0]["triangles"] is None
    assert rep["by_format"]["FBX"]["unmeasured"] == 1 and rep["by_format"]["FBX"]["measured"] == 1


def test_over_ceiling_is_not_certified():
    a = au.make_asset(format="GLB", triangles=10, vertices=1, measured=True, model_sha256="x", sha256="x")
    assert au.budget_from_assets([a], ceiling=5)["certified"] is False
    assert au.budget_from_assets([a], ceiling=5)["over_ceiling"] is True
    assert au.budget_from_assets([a], ceiling=50)["certified"] is True


def test_empty_audit_is_not_a_certification_of_anything():
    b = au.budget_from_assets([])
    assert b["unique_models"] == 0 and b["measured_total"] == 0


# ------------------------------------------------------------------ legacy v1 report
def legacy_report():
    row = lambda fmt, tri, sha, parsed=True, **kw: dict(  # noqa: E731
        format=fmt, parsed=parsed, vertices=tri, triangles=tri, joints=0, animations=0, filename="f." + fmt.lower(),
        size_bytes=1, sha256=sha, ps2_budget_status="x", inner_path="p", **kw)
    return {"summary": {"zip_archives_audited": 2, "total_triangles_measured": 400, "within_20m_studio_ceiling": True},
            "archives": [{"archive_name": "a.zip", "models": [row("GLB", 100, "g1"), row("FBX", 0, "f1", False)]},
                         {"archive_name": "b.zip", "models": [row("GLB", 100, "g1"), row("FBX", 0, "f2", True)]}],
            "standalone_models": [row("GLB", 100, "g1", archive="STANDALONE")]}


def test_legacy_report_is_deduplicated_and_not_certifiable():
    rep = au.reaudit_legacy_report(legacy_report())
    b = rep["budget"]
    assert b["raw_total_with_duplicates"] == 300 and b["measured_total"] == 100
    assert b["duplicate_triangles"] == 200 and b["unique_models"] == 3 and b["unmeasured_assets"] == 2
    assert b["certified"] is False


def test_legacy_report_uses_fresh_fbx_measurements_by_sha():
    fresh = {"f1": {"triangles": 50, "vertices": 30}, "f2": {"triangles": 70, "vertices": 40}}
    b = au.reaudit_legacy_report(legacy_report(), fresh)["budget"]
    assert b["measured_total"] == 220 and b["unmeasured_assets"] == 0 and b["certified"] is True


# ------------------------------------------------------------------ UAL65 fixture
def _gltf_json(glb):
    clen = struct.unpack_from("<I", glb, 12)[0]
    return json.loads(glb[20:20 + clen])


def test_fixture_is_a_real_65_joint_skin():
    glb = fx.ual65_skinned_fixture_glb()
    j = _gltf_json(glb)
    assert len(j["skins"]) == 1 and len(j["skins"][0]["joints"]) == 65
    assert [j["nodes"][i]["name"] for i in j["skins"][0]["joints"]] == pk.UAL65_BONES
    assert j["accessors"][j["skins"][0]["inverseBindMatrices"]]["count"] == 65
    m = au.probe_glb(glb)
    assert m["joints"] == 65 and m["triangles"] == 65 and m["animations"] == 0


def test_fixture_hierarchy_has_one_root_and_no_cycles():
    j = _gltf_json(fx.ual65_skinned_fixture_glb())
    kids = {i: n.get("children", []) for i, n in enumerate(j["nodes"])}
    has_parent = {c for cs in kids.values() for c in cs}
    joints = j["skins"][0]["joints"]
    roots = [i for i in joints if i not in has_parent]
    assert len(roots) == 1 and j["nodes"][roots[0]]["name"] == "root"
    seen, stack = set(), [roots[0]]
    while stack:
        n = stack.pop()
        assert n not in seen
        seen.add(n)
        stack += kids[n]
    assert seen == set(joints)


def test_fixture_weights_sum_to_one():
    glb = fx.ual65_skinned_fixture_glb()
    j = _gltf_json(glb)
    blob = glb[20 + struct.unpack_from("<I", glb, 12)[0] + 8:]
    acc = j["accessors"][2]
    view = j["bufferViews"][acc["bufferView"]]
    for k in range(acc["count"]):
        w = struct.unpack_from("<4f", blob, view["byteOffset"] + k * 16)
        assert abs(sum(w) - 1.0) < 1e-6


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="node + gltf-validator not installed")
def test_fixture_passes_khronos_validator(tmp_path):
    p = tmp_path / "fixture.glb"
    p.write_bytes(fx.ual65_skinned_fixture_glb())
    out = subprocess.run([NODE, str(TOOLS / "validate.mjs"), str(p)], capture_output=True, text=True, timeout=120)
    assert "errors 0 warnings 0" in out.stdout, out.stdout + out.stderr


# ------------------------------------------------------------------ runner
def run_runner(*args):
    return subprocess.run([sys.executable, "-I", str(ROOT / "edon_studio_runner.py"), *args],
                          capture_output=True, text=True, timeout=120)


def test_runner_audit_strict_exit_codes(tmp_path):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.mkdir(); bad.mkdir()
    make_zip(good / "ok.zip", {"t.glb": conv.glb_bytes(tetra_mesh())})
    make_zip(bad / "no.zip", {"x.fbx": b"Kaydara FBX Binary  \x00\x1a\x00" + b"\x00" * 50})
    r = run_runner("audit", "--scan", str(good), "--out", str(tmp_path / "g.json"), "--strict")
    assert r.returncode == 0 and "certified True" in r.stdout
    r = run_runner("audit", "--scan", str(bad), "--out", str(tmp_path / "b.json"), "--strict")
    assert r.returncode == 3 and "certified False" in r.stdout
    rep = json.loads((tmp_path / "b.json").read_text())
    assert rep["schema_version"] == "edon.audit.evidence.v2" and rep["unmeasured_models"][0]["triangles"] is None


def test_runner_reaudit_merges_fresh_measurements(tmp_path):
    (tmp_path / "old.json").write_text(json.dumps(legacy_report()))
    fresh = {"models": [{"sha256": "f1", "triangles": 50, "vertices": 30}, {"sha256": "f2", "triangles": 70, "vertices": 40}]}
    (tmp_path / "fresh.json").write_text(json.dumps(fresh))
    r = run_runner("reaudit", str(tmp_path / "old.json"), "--fresh", str(tmp_path / "fresh.json"),
                   "--out", str(tmp_path / "new.json"))
    assert r.returncode == 0 and "unmeasured 0" in r.stdout
    assert json.loads((tmp_path / "new.json").read_text())["budget"]["certified"] is True


def test_runner_fbx_reports_error_exit_code(tmp_path):
    ok, junk = tmp_path / "ok.fbx", tmp_path / "junk.fbx"
    ok.write_bytes(fb.build_fbx([fb.TRI_QUAD]))
    junk.write_bytes(fb.MAGIC + b"\x00" * 64)
    assert run_runner("fbx", str(ok)).returncode == 0
    r = run_runner("fbx", str(junk))
    assert r.returncode == 2 and '"measured": false' in r.stdout


def test_default_ceiling_is_200_million_and_overridable(tmp_path):
    assert au.STUDIO_TRI_CEILING == 200_000_000 and pk.STUDIO_TRI_CEILING == 200_000_000
    assert au.budget_from_assets([])["ceiling"] == 200_000_000
    make_zip(tmp_path / "z.zip", {"t.glb": conv.glb_bytes(tetra_mesh())})
    r = run_runner("audit", "--scan", str(tmp_path), "--out", str(tmp_path / "o.json"), "--ceiling", "3", "--strict")
    assert r.returncode == 3 and "NOT certified" in r.stdout  # 4 triangles > ceiling 3
