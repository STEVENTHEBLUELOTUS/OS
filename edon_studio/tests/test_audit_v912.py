"""v9.1.2 regressions found while reviewing Orion's device helper (2026-12-07).

1. A model file (.glb/.gltf/.fbx/.obj/.3mf) was skipped because its NAME looked like a key
   ("token_coin.glb"), and the library still certified. Model files are now measured by content;
   the name filter applies to archives and non-model files only.
2. A zip that could not be read (truncated download) was logged as a scan error, but the library
   still certified with its models missing. Scan errors now block certification.
"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edon_audit as au  # noqa: E402
import edon_mesh_convert as conv  # noqa: E402
import edon_studio_runner as runner  # noqa: E402
from test_edon_studio_v91 import TET_T, TET_V, make_3mf  # noqa: E402


def glb(shift=0):
    return conv.convert_3mf(make_3mf([(TET_V, TET_T), ([(x + 20 + shift, y, z) for x, y, z in TET_V], TET_T)]),
                            f"m{shift}")["glb"]


def test_model_files_with_key_like_names_are_measured(tmp_path):
    names = ["token_coin.glb", "Monkey_Mascot.glb", "Secret_Agent.fbx", "env_props.obj", "passwords_door.glb"]
    for i, n in enumerate(names):
        data = glb(i) if n.endswith(".glb") else (b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n" if n.endswith(".obj")
                                                 else conv.convert_3mf(make_3mf([(TET_V, TET_T)]), "s")["fbx"].encode())
        (tmp_path / n).write_bytes(data)
    with zipfile.ZipFile(tmp_path / "props.zip", "w") as z:
        z.writestr("tokens/token_stack.glb", glb(9))
    rep = runner.audit([str(tmp_path)])
    found = {Path(m["first_seen_path"]).name for m in rep["models"]}
    assert found == set(names) | {"token_stack.glb"}
    assert rep["skipped_key_or_secret_items"] == 0
    assert rep["budget"]["certified"] is True


def test_real_key_files_and_key_named_archives_are_still_skipped(tmp_path):
    (tmp_path / "ok.glb").write_bytes(glb())
    (tmp_path / "Meshy_API_Key.txt").write_text("not read")
    (tmp_path / ".env").write_text("not read")
    with zipfile.ZipFile(tmp_path / "NUANCE_API_Key.zip", "w") as z:
        z.writestr("hidden.glb", glb(5))          # never opened, so never counted
    rep = runner.audit([str(tmp_path)])
    assert [Path(m["first_seen_path"]).name for m in rep["models"]] == ["ok.glb"]
    assert rep["skipped_key_or_secret_items"] == 3
    assert "NUANCE" not in str(rep) and "Meshy_API" not in str(rep)


def test_unreadable_zip_blocks_certification(tmp_path):
    (tmp_path / "ok.glb").write_bytes(glb())
    (tmp_path / "big_character_pack.zip").write_bytes(b"PK\x03\x04 truncated download")
    rep = runner.audit([str(tmp_path)])
    b = rep["budget"]
    assert len(rep["scan_errors"]) == 1 and b["unmeasured_assets"] == 0
    assert b["certified"] is False and "could not be read" in b["certification_note"]


def test_budget_from_assets_counts_scan_errors():
    a = au.make_asset(label="x", archive="", inner_path="x.glb", format="GLB", sha256="s", model_sha256="s",
                      triangles=4, vertices=4, measured=True, id=0)
    assert au.budget_from_assets([a])["certified"] is True
    assert au.budget_from_assets([a], scan_errors=2)["certified"] is False
