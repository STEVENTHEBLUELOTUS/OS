"""V9.5 transfer: get EDON_V9_5_GAME_BUILDS_4300.zip (76 game GLBs) onto another machine and prove it arrived.

Sigma's council brief (2026-12-13): the zip is still not on Sigma's disk. A 121.6 MB file is above common chat
upload limits, and one earlier upload to a Claude.ai sandbox arrived as an unreadable zip (REPORT_V9_1_1_EZRA_EVIDENCE
3.3). edon_transfer checks the zip on the phone, repacks it into normal zips under the limit, and verifies every GLB
on arrival against the delivery manifest (sha256, bytes, triangles, joints, clips).

Every test here was written before edon_transfer existed and failed with ModuleNotFoundError."""
import csv
import hashlib
import json
import os
import random
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import edon_audit as audit  # noqa: E402
import edon_fixtures as fx  # noqa: E402
import edon_transfer as tf  # noqa: E402

REPO_MANIFEST = ROOT.parent / "docs" / "evidence" / "v95_new_characters" / "delivery_manifest.csv"


# ------------------------------------------------------------------ fixtures (independent of the module under test)
def _glb(n_tris, joints=65, clips=43, payload=0, seed=0):
    """A GLB with one indexed mesh of n_tris triangles, a skin of `joints` nodes, `clips` animations and `payload`
    bytes of incompressible data in the BIN chunk (so parts really split)."""
    nv = n_tris + 2
    pos = b"".join(struct.pack("<3f", float(i), float(i % 7), 0.0) for i in range(nv))
    idx = b"".join(struct.pack("<3I", i, i + 1, i + 2) for i in range(n_tris))
    rnd = random.Random(seed).randbytes(payload) if payload else b""
    blob = pos + idx + rnd
    blob += b"\x00" * (-len(blob) % 4)
    nodes = [{"name": "mesh", "mesh": 0, "skin": 0}] + [{"name": "j%d" % k} for k in range(joints)]
    anims = [{"name": "clip%d" % k, "channels": [], "samplers": []} for k in range(clips)]
    j = {"asset": {"version": "2.0", "generator": "test_transfer_v95 seed %d" % seed},
         "buffers": [{"byteLength": len(blob)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos)},
                         {"buffer": 0, "byteOffset": len(pos), "byteLength": len(idx)}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": nv, "type": "VEC3"},
                       {"bufferView": 1, "componentType": 5125, "count": 3 * n_tris, "type": "SCALAR"}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
         "nodes": nodes, "skins": [{"joints": list(range(1, joints + 1))}], "animations": anims,
         "samplers": [{"magFilter": 9728, "minFilter": 9984}], "scenes": [{"nodes": [0]}], "scene": 0}
    js = json.dumps(j).encode()
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    return (b"glTF" + struct.pack("<II", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(blob), b"BIN\x00") + blob)


def _delivery(tmp, n=5, payload=200_000):
    """A fake delivery: zip of n GLBs + README in a subfolder, and its manifest CSV (the real CSV's columns)."""
    glbs = {"char%02d__4300_UAL65_tex512.glb" % i: _glb(100 + i, payload=payload, seed=i) for i in range(n)}
    src = tmp / "delivery" / "FAKE_GAME_BUILDS.zip"
    src.parent.mkdir(parents=True)
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("FAKE/README.md", "fake delivery for tests\n")
        for name, data in glbs.items():
            z.writestr("FAKE/" + name, data)
    man = tmp / "delivery" / "MANIFEST.csv"
    with open(man, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "set", "id", "master_file", "master_tris", "master_screen", "master_khronos", "game_file",
                    "game_tris", "game_bytes", "game_screen", "game_khronos", "game_sha256"])
        for i, (name, data) in enumerate(glbs.items()):
            w.writerow(["c%d" % i, "test", "id%d" % i, "", "", "", "", name, 100 + i, len(data), "43/43",
                        "errors 0 warnings 0", hashlib.sha256(data).hexdigest()])
    return src, man, glbs


# ------------------------------------------------------------------ counting
def test_glb_counts_agree_with_edon_audit_on_the_ual65_fixture():
    raw = fx.ual65_skinned_fixture_glb()
    mine, theirs = tf.glb_counts(raw), audit.probe_glb(raw)
    assert (mine["triangles"], mine["vertices"], mine["joints"]) == \
           (theirs["triangles"], theirs["vertices"], theirs["joints"])
    assert mine["joints"] == 65


def test_truncated_glb_is_an_error_not_a_count():
    raw = _glb(10)
    with pytest.raises(ValueError, match="truncated or padded"):
        tf.glb_counts(raw[:-8])


def test_built_in_table_is_the_repo_manifest_not_typed_in():
    """The 76 expected rows must be the delivered manifest's rows, byte for byte in their values."""
    assert hashlib.sha256(REPO_MANIFEST.read_bytes()).hexdigest() == tf.MANIFEST_SHA256
    assert tf.expected_table() == tf.expected_table(str(REPO_MANIFEST))
    assert len(tf.expected_table()) == 76


# ------------------------------------------------------------------ pack + verify
def test_pack_splits_under_the_cap_and_verify_passes_every_glb(tmp_path):
    src, man, glbs = _delivery(tmp_path)
    out, tr = tf.pack(str(src), str(tmp_path / "parts"), part_mib=0.5)
    assert len(tr["parts"]) >= 2
    assert all(p["bytes"] <= int(0.5 * tf.MIB) for p in tr["parts"])
    assert tr["glb_count"] == len(glbs)
    rep = tf.verify([out], manifest_csv=str(man), extract_dir=str(tmp_path / "x"))
    assert rep["ok"], rep
    assert rep["verified"] == len(glbs)
    for name, data in glbs.items():                    # extracted bytes are the delivered bytes
        assert (tmp_path / "x" / name).read_bytes() == data


def test_verify_accepts_the_original_zip_as_well(tmp_path):
    src, man, glbs = _delivery(tmp_path, n=3, payload=1000)
    rep = tf.verify([str(src)], manifest_csv=str(man))
    assert rep["ok"] and rep["verified"] == 3


def test_a_part_altered_in_transit_fails_with_the_file_named(tmp_path):
    src, man, glbs = _delivery(tmp_path)
    out, tr = tf.pack(str(src), str(tmp_path / "parts"), part_mib=0.5)
    victim = Path(out) / tr["parts"][1]["name"]
    with zipfile.ZipFile(victim) as z:
        items = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    altered = None
    with zipfile.ZipFile(victim, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in items:
            if name.endswith(".glb") and altered is None:
                data = data[:-1] + bytes([data[-1] ^ 0xFF])
                altered = os.path.basename(name)
            z.writestr(name, data)
    rep = tf.verify([out], manifest_csv=str(man))
    assert not rep["ok"]
    assert any(m["file"] == altered and "sha256 differs" in m["issues"] for m in rep["mismatched"])
    assert any("part missing or altered" in p for p in rep["problems"])


def test_a_missing_part_lists_the_missing_glbs(tmp_path):
    src, man, glbs = _delivery(tmp_path)
    out, tr = tf.pack(str(src), str(tmp_path / "parts"), part_mib=0.5)
    gone = tr["parts"][-1]
    os.remove(Path(out) / gone["name"])
    rep = tf.verify([out], manifest_csv=str(man))
    assert not rep["ok"]
    assert set(rep["missing"]) == {os.path.basename(e["name"]) for e in gone["entries"] if e["name"].endswith(".glb")}


def test_pack_refuses_a_damaged_download(tmp_path):
    src, man, glbs = _delivery(tmp_path, n=2, payload=5000)
    raw = src.read_bytes()
    bad = tmp_path / "damaged.zip"
    bad.write_bytes(raw[: len(raw) // 2])                # a half-finished download
    with pytest.raises(SystemExit, match="STOP"):
        tf.pack(str(bad), str(tmp_path / "parts"))


def test_check_holds_the_delivery_name_to_the_delivery_record(tmp_path):
    src, man, glbs = _delivery(tmp_path, n=1, payload=10)
    fake = tmp_path / tf.ZIP_NAME
    fake.write_bytes(src.read_bytes())
    r = tf.check_zip(str(fake), tf.ZIP_SHA256, tf.ZIP_BYTES)
    assert not r["ok"]
    assert any(p.startswith("size") for p in r["problems"]) and any(p.startswith("sha256") for p in r["problems"])


def test_unsafe_member_paths_are_flagged_and_never_used_for_extraction(tmp_path):
    data = _glb(5)
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../escape.glb", data)
    assert not tf.check_zip(str(z))["ok"]
    rep = tf.verify([str(z)], extract_dir=str(tmp_path / "x"))
    assert not (tmp_path.parent / "escape.glb").exists()
    assert rep["glbs"][0]["issues"] == ["not in the manifest"]


def test_built_in_mode_checks_joints_and_clips(tmp_path):
    """Without --manifest the built-in table applies, and every GLB must also carry 65 joints and 43 clips."""
    name, sha, nbytes, tris = tf.EXPECTED[0]
    data = _glb(tris, joints=64, clips=43)
    z = tmp_path / "one.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(name, data)
    rep = tf.verify([str(z)])
    issues = rep["mismatched"][0]["issues"]
    assert "joints 64 vs 65" in issues and "sha256 differs" in issues
    assert len(rep["missing"]) == 75


def test_cli_exit_codes(tmp_path):
    src, man, glbs = _delivery(tmp_path, n=3, payload=50_000)
    script = str(ROOT / "edon_transfer.py")
    r = subprocess.run([sys.executable, "-I", script, "pack", str(src), "--out", str(tmp_path / "p"),
                        "--part-mib", "0.1"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "p" / "edon_transfer.py").is_file() and (tmp_path / "p" / "TRANSFER.json").is_file()
    ok = subprocess.run([sys.executable, "-I", script, "verify", str(tmp_path / "p"), "--manifest", str(man),
                         "--report", str(tmp_path / "r.json")], capture_output=True, text=True)
    assert ok.returncode == 0 and "VERIFY PASS: 3 of 3" in ok.stdout, ok.stdout + ok.stderr
    bad = subprocess.run([sys.executable, "-I", script, "verify", str(tmp_path / "p")], capture_output=True, text=True)
    assert bad.returncode == 3 and "VERIFY FAIL" in bad.stdout
