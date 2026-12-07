"""Regression tests for the audit problems found in the evidence zip review.
Each one fails on the v9.1.0 packager and passes after the v9.1.1 fixes."""
import array
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_mesh_convert as conv  # noqa: E402
import edon_3d_studio_packager as pk  # noqa: E402
import fbx_builder as fb  # noqa: E402


def tetra_glb(scale=1.0):
    V = [(0, 0, 0), (scale, 0, 0), (0, scale, 0), (0, 0, scale)]
    T = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    m = conv.Mesh("t", positions=array.array("f", [c for v in V for c in v]),
                  indices=array.array("I", [i for t in T for i in t]))
    return conv.glb_bytes(m)


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)


def test_duplicate_models_are_counted_once_in_the_budget(tmp_path):
    same = tetra_glb(1.0)
    make_zip(tmp_path / "a.zip", {"m/tet.glb": same})
    make_zip(tmp_path / "b.zip", {"copy/tet_copy.glb": same, "other.glb": tetra_glb(2.0)})
    assets, _, _ = pk.discover_models([str(tmp_path)])
    s = pk.budget_summary(assets, [])
    assert len(assets) == 3
    assert s["measured_total"] == 8, "two distinct tetrahedra = 8 triangles; the copy must not add 4 more"
    assert s["duplicate_files"] == 1 and s["duplicate_triangles"] == 4


def test_valid_binary_fbx_is_measured_not_left_at_none(tmp_path):
    make_zip(tmp_path / "c.zip", {"hero.fbx": fb.build_fbx([fb.TRI_QUAD])})
    assets, _, _ = pk.discover_models([str(tmp_path)])
    assert assets[0]["triangles"] == 3 and assets[0]["measured"] is True


def test_corrupt_fbx_stays_unmeasured_and_blocks_certification(tmp_path):
    make_zip(tmp_path / "d.zip", {"bad.fbx": b"Kaydara FBX Binary  \x00\x1a\x00" + b"\x01" * 40,
                                  "ok.glb": tetra_glb()})
    assets, _, _ = pk.discover_models([str(tmp_path)])
    bad = [a for a in assets if a["inner_path"] == "bad.fbx"][0]
    assert bad["triangles"] is None and bad["measured"] is False and bad["error"]
    s = pk.budget_summary(assets, [])
    assert s["unmeasured_assets"] == 1 and s["certified"] is False


def test_key_files_and_key_zips_are_never_opened(tmp_path):
    secret = b"NUANCE_KEY=sk-live-DO-NOT-LEAK"
    make_zip(tmp_path / "NUANCE_API_Key.zip", {"NUANCE_API_Key.env": secret, "m.glb": tetra_glb()})
    (tmp_path / ".env").write_bytes(secret)
    make_zip(tmp_path / "fine.zip", {"ok.glb": tetra_glb(3.0), ".env.local": secret})
    skipped = []
    assets, zip_count, errors = pk.discover_models([str(tmp_path)], skipped=skipped)
    assert [a["archive"] for a in assets] == ["fine.zip"]
    assert len(skipped) >= 2
    blob = json.dumps([assets, errors, skipped])
    assert "sk-live" not in blob and "NUANCE_API_Key" not in blob, "skipped names must not be listed"
