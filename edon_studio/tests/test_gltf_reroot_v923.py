"""V9.2.3: Khronos warns NODE_SKINNED_MESH_NON_ROOT on the PR Flag (source and candidate):
the skinned mesh node 'Mesh_0' is a child of the 'SmartRigArmature' node. Both nodes carry no
transform, so moving the mesh node to the scene root cannot change what any renderer draws.

edon_gltf_fix.reroot_skinned_meshes() does that move as a JSON-only change (BIN chunk byte-identical)
and refuses when any ancestor has a transform, since then the move is not provably neutral."""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import edon_fixtures as fx  # noqa: E402
import edon_gltf_fix as gf  # noqa: E402

VALIDATE = ROOT / "tools" / "node" / "validate.mjs"
HAVE_VALIDATOR = shutil.which("node") and (ROOT / "tools" / "node" / "node_modules").is_dir()


def _wrap_mesh_in_parent(glb: bytes, **transform) -> bytes:
    """Fixture variant where the skinned mesh sits under an extra 'SmartRigArmature' node."""
    gltf, bin_chunk = gf.read_glb(glb)
    mesh_node = next(i for i, n in enumerate(gltf["nodes"]) if "mesh" in n and "skin" in n)
    wrapper = {"name": "SmartRigArmature", "children": [mesh_node], **transform}
    gltf["nodes"].append(wrapper)
    roots = gltf["scenes"][0]["nodes"]
    roots[roots.index(mesh_node)] = len(gltf["nodes"]) - 1
    return gf.write_glb(gltf, bin_chunk)


def test_glb_round_trip_keeps_bytes():
    data = fx.ual65_skinned_fixture_glb()
    gltf, bin_chunk = gf.read_glb(data)
    assert gf.write_glb(gltf, bin_chunk) == data


def test_skinned_mesh_under_identity_parent_moves_to_root():
    before = _wrap_mesh_in_parent(fx.ual65_skinned_fixture_glb())
    after, report = gf.reroot_skinned_meshes(before)

    g_before, bin_before = gf.read_glb(before)
    g_after, bin_after = gf.read_glb(after)
    mesh_node = next(i for i, n in enumerate(g_after["nodes"]) if "mesh" in n and "skin" in n)

    assert bin_after == bin_before
    assert mesh_node in g_after["scenes"][0]["nodes"]
    assert all(mesh_node not in n.get("children", []) for n in g_after["nodes"])
    # the emptied parent must not keep "children": [] (that is the EMPTY_ENTITY error)
    wrapper = next(n for n in g_after["nodes"] if n.get("name") == "SmartRigArmature")
    assert "children" not in wrapper
    assert report["moved"] == [mesh_node]


def test_refuses_when_an_ancestor_has_a_transform():
    before = _wrap_mesh_in_parent(fx.ual65_skinned_fixture_glb(), translation=[0.0, 1.0, 0.0])
    with pytest.raises(ValueError, match="transform"):
        gf.reroot_skinned_meshes(before)


def test_already_root_mesh_is_left_byte_identical():
    data = fx.ual65_skinned_fixture_glb()
    after, report = gf.reroot_skinned_meshes(data)
    assert after == data
    assert report["moved"] == []


@pytest.mark.skipif(not HAVE_VALIDATOR, reason="Node validator not installed")
def test_khronos_warning_is_gone_after_reroot(tmp_path):
    before = tmp_path / "before.glb"
    after = tmp_path / "after.glb"
    before.write_bytes(_wrap_mesh_in_parent(fx.ual65_skinned_fixture_glb()))
    after.write_bytes(gf.reroot_skinned_meshes(before.read_bytes())[0])
    out_b = subprocess.run(["node", str(VALIDATE), str(before)], capture_output=True, text=True).stdout
    out_a = subprocess.run(["node", str(VALIDATE), str(after)], capture_output=True, text=True).stdout
    assert "NODE_SKINNED_MESH_NON_ROOT" in out_b
    assert "NODE_SKINNED_MESH_NON_ROOT" not in out_a
    assert " errors 0 " in out_a


# --- add_tangents: append a TANGENT accessor without touching existing BIN bytes --------------
import array  # noqa: E402


def _fixture_vertex_count(glb: bytes) -> int:
    g, _ = gf.read_glb(glb)
    return g["accessors"][g["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]["count"]


def _unit_tangents(n: int) -> bytes:
    return array.array("f", [1.0, 0.0, 0.0, 1.0] * n).tobytes()


def test_add_tangents_appends_and_keeps_existing_bin_prefix():
    data = fx.ual65_skinned_fixture_glb()
    n = _fixture_vertex_count(data)
    out = gf.add_tangents(data, 0, 0, _unit_tangents(n))

    g0, b0 = gf.read_glb(data)
    g1, b1 = gf.read_glb(out)
    assert b1[:len(b0)] == b0                      # every existing byte unchanged
    prim = g1["meshes"][0]["primitives"][0]
    acc = g1["accessors"][prim["attributes"]["TANGENT"]]
    assert acc["count"] == n and acc["type"] == "VEC4" and acc["componentType"] == 5126
    view = g1["bufferViews"][acc["bufferView"]]
    assert view["byteOffset"] % 4 == 0 and view["byteLength"] == n * 16
    assert g1["buffers"][0]["byteLength"] == len(b1)
    assert g1["accessors"][:len(g0["accessors"])] == g0["accessors"]   # old accessors untouched


def test_add_tangents_rejects_wrong_length_and_existing_tangents():
    data = fx.ual65_skinned_fixture_glb()
    n = _fixture_vertex_count(data)
    with pytest.raises(ValueError, match="expected"):
        gf.add_tangents(data, 0, 0, _unit_tangents(n - 1))
    once = gf.add_tangents(data, 0, 0, _unit_tangents(n))
    with pytest.raises(ValueError, match="already has TANGENT"):
        gf.add_tangents(once, 0, 0, _unit_tangents(n))


def test_add_tangents_rejects_non_unit_or_bad_sign():
    data = fx.ual65_skinned_fixture_glb()
    n = _fixture_vertex_count(data)
    bad_len = array.array("f", [2.0, 0.0, 0.0, 1.0] * n).tobytes()
    bad_sign = array.array("f", [1.0, 0.0, 0.0, 0.5] * n).tobytes()
    with pytest.raises(ValueError, match="unit"):
        gf.add_tangents(data, 0, 0, bad_len)
    with pytest.raises(ValueError, match="sign"):
        gf.add_tangents(data, 0, 0, bad_sign)
