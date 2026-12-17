"""V9.10.1 pack intake: zips 02-04 split training files that are not zips (data_v2/enmd_bodies76.npz.part_aa..ad,
enmd_full.npz.part_aa..ac) and carry a parts manifest in another schema (GPU_DATA_V2_PARTS_MANIFEST.json: "original" /
"original_sha256", parts by "zip"). The V9.10 intake rejoined only NAME.zip.part_*, so these parts were skipped without a
word, and it read only manifests named MANIFEST_SHA256.json.

Every file here is built by the test; none of Sigma's files are used.
"""
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import pack_intake as pi  # noqa: E402


def zip_bytes(members: dict, method=zipfile.ZIP_STORED) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", method) as z:
        for n, data in members.items():
            z.writestr(n, data)
    return b.getvalue()


def write_zip(path: Path, members: dict) -> Path:
    path.write_bytes(zip_bytes(members))
    return path


def npz_bytes(**arrays) -> bytes:
    b = io.BytesIO()
    np.savez_compressed(b, **arrays)
    return b.getvalue()


def npy_bytes(a) -> bytes:
    b = io.BytesIO()
    np.save(b, a)
    return b.getvalue()


def split(data: bytes, n: int) -> list:
    k = -(-len(data) // n)
    return [data[i:i + k] for i in range(0, len(data), k)]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def enmd_like() -> bytes:
    rng = np.random.default_rng(7)               # array contents only: the test checks bytes, not data quality
    return npz_bytes(x=rng.random((300, 6), dtype=np.float32), y=rng.random((300, 6), dtype=np.float32),
                     clip_id=np.repeat(np.arange(10, dtype=np.int32), 30), names=np.array([f"c{i}" for i in range(10)]))


def parts_manifest(original: bytes) -> bytes:
    return json.dumps({"original": "GPU_DATA_V2.zip", "original_bytes": len(original), "original_sha256": sha(original),
                       "parts": [{"part": 1, "zip": "GPU_DATA_V2_part1of2.zip", "bytes": 10, "sha256": "aa" * 32},
                                 {"part": 2, "zip": "GPU_DATA_V2_part2of2.zip", "bytes": 5, "sha256": "bb" * 32}],
                       "reassemble": "cat GPU_DATA_V2_part*of2.bin > GPU_DATA_V2.zip"}).encode()


def test_split_npz_across_two_zips_is_rejoined_checked_and_listed(tmp_path, capsys):
    data = enmd_like()
    a, b, c = split(data, 3)
    whole = npz_bytes(x=np.ones((5, 23), np.float32), y_tag=np.arange(5, dtype=np.int32))
    z3 = write_zip(tmp_path / "PACK_03.zip", {"data_v2/enmd_full.npz.part_aa": a, "data_v2/enmd_full.npz.part_ab": b,
                                              "data_v2/enmd_full.npz.REJOIN.txt": b"cat enmd_full.npz.part_* > ..."})
    z4 = write_zip(tmp_path / "PACK_04.zip", {"data_v2/enmd_full.npz.part_ac": c, "data_v2/map_elements.npz": whole})
    out = tmp_path / "out"
    assert pi.main([str(out), str(z3), str(z4)]) == 0
    rep = json.loads((out / "INTAKE.json").read_text(encoding="utf-8"))
    rows = {r["file"]: r for r in rep["inner"]}
    e = rows["enmd_full.npz"]
    assert (e["parts"], e["from"], e["crc"], e["part_gaps"]) == (["aa", "ab", "ac"], ["PACK_03.zip", "PACK_04.zip"], "OK", [])
    assert (e["bytes"], e["sha256"]) == (len(data), sha(data))
    assert (out / "rejoined" / "enmd_full.npz").read_bytes() == data
    assert (out / "rejoined" / "map_elements.npz").read_bytes() == whole        # whole training files are copied too
    assert (rows["map_elements.npz"]["parts"], rows["map_elements.npz"]["crc"]) == (None, "OK")
    arrays = {n["file"]: n for n in rep["training_files"]["arrays"]}
    assert arrays["enmd_full.npz"]["arrays"]["x"]["shape"] == [300, 6] and arrays["enmd_full.npz"]["rows"] == 300
    assert arrays["PACK_04.zip:data_v2/map_elements.npz"]["rows"] == 5          # listed once, from its outer zip
    assert len(arrays) == 2 and rep["pass"]
    assert "enmd_full.npz (3 parts from PACK_03.zip, PACK_04.zip" in capsys.readouterr().out


def test_split_npz_missing_its_last_part_is_not_whole(tmp_path):
    a, b, _ = split(enmd_like(), 3)
    z3 = write_zip(tmp_path / "PACK_03.zip", {"data_v2/enmd_bodies76.npz.part_aa": a,
                                              "data_v2/enmd_bodies76.npz.part_ab": b})
    out = tmp_path / "out"
    assert pi.main([str(out), str(z3)]) == 3
    rep = json.loads((out / "INTAKE.json").read_text(encoding="utf-8"))
    (row,) = rep["inner"]
    assert row["file"] == "enmd_bodies76.npz" and row["crc"] == "NOT A ZIP" and row["part_gaps"] == []
    assert rep["summary"]["inner_not_whole"] == 1 and not rep["pass"]


def test_split_npy_is_size_checked(tmp_path):
    data = npy_bytes(np.arange(4000, dtype=np.float32).reshape(1000, 4))
    a, b = split(data, 2)
    ok = write_zip(tmp_path / "A.zip", {"poses.npy.part_aa": a, "poses.npy.part_ab": b})
    rep = pi.intake(tmp_path / "o1", [ok])
    assert rep["inner"][0]["crc"] == "OK" and rep["pass"]
    assert rep["training_files"]["arrays"][0] == {"file": "poses.npy", "arrays": {"": {
        "shape": [1000, 4], "dtype": "float32", "object_array": False}}}
    short = write_zip(tmp_path / "B.zip", {"poses.npy.part_aa": a})
    rep = pi.intake(tmp_path / "o2", [short])
    assert rep["inner"][0]["crc"] == "SIZE MISMATCH" and not rep["pass"]


def test_parts_manifest_schema_is_read_and_sources_are_kept(tmp_path):
    original = b"the original zip bytes"
    entries = pi.manifest_entries(json.loads(parts_manifest(original)), "pm.json")
    assert [(e["file"], e["bytes"], e["source"]) for e in entries] == [
        ("GPU_DATA_V2.zip", len(original), "pm.json"), ("GPU_DATA_V2_part1of2.zip", 10, "pm.json"),
        ("GPU_DATA_V2_part2of2.zip", 5, "pm.json")]
    assert pi.manifest_entries({"file": "a.zip", "sha256": "AB" * 32, "bytes": "12"}, "m")[0]["bytes"] is None
    grade = zip_bytes({"README.md": b"grade\n"})
    z4 = write_zip(tmp_path / "PACK_04.zip", {"data_v2/GPU_DATA_V2_PARTS_MANIFEST.json": parts_manifest(original),
                                              "pino/IPMAN_PINO_GRADE.zip": grade})
    handoff = tmp_path / "MANIFEST_SHA256.json"
    handoff.write_text(json.dumps({"external_grade_zips": [{"file": "IPMAN_PINO_GRADE.zip", "sha256": sha(grade),
                                                            "bytes": len(grade)}]}))
    rep = pi.intake(tmp_path / "out", [z4], [handoff])
    (row,) = rep["inner"]
    assert (row["status"], row["entry_source"]) == ("MATCH", str(handoff))
    assert rep["manifest_entries"] == 4 and rep["manifest_sources"] == [str(handoff),
                                                                        "PACK_04.zip:data_v2/GPU_DATA_V2_PARTS_MANIFEST.json"]
    assert rep["manifest_zips_not_received"] == ["GPU_DATA_V2.zip", "GPU_DATA_V2_part1of2.zip", "GPU_DATA_V2_part2of2.zip"]


def test_a_broken_manifest_inside_a_zip_fails_the_intake_without_stopping_it(tmp_path):
    z = write_zip(tmp_path / "PACK_02.zip", {"MANIFEST_SHA256.json": b"{not json", "chaos.npz": npz_bytes(x=np.ones((3, 2)))})
    out = tmp_path / "out"
    assert pi.main([str(out), str(z)]) == 3
    rep = json.loads((out / "INTAKE.json").read_text(encoding="utf-8"))
    assert [m["manifest"] for m in rep["manifest_errors"]] == ["PACK_02.zip:MANIFEST_SHA256.json"]
    assert rep["inner"][0]["crc"] == "OK" and not rep["pass"]
