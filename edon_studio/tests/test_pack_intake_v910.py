"""V9.10 pack intake (pack_intake.py): Sigma's council-pack zips. Split parts rejoined across two zips, manifest
matching, missing and damaged parts, a truncated upload, key-file names, and the training-file inventory (headers
only: nothing is loaded or unpickled).

Every zip here is built by the test; none of Sigma's files are used.
"""
import hashlib
import io
import json
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import pack_intake as pi  # noqa: E402

SECRET = b"sk-NOT-A-REAL-KEY-0123456789"


def zip_bytes(members: dict, method=zipfile.ZIP_DEFLATED) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", method) as z:
        for n, data in members.items():
            z.writestr(n, data)
    return b.getvalue()


def write_zip(path: Path, members: dict, method=zipfile.ZIP_DEFLATED) -> Path:
    path.write_bytes(zip_bytes(members, method))
    return path


def inner_grade_zip() -> bytes:
    return zip_bytes({"README.md": b"grade\n" * 50, "rows.json": json.dumps(list(range(300))).encode()})


def split(data: bytes, n: int) -> list:
    k = -(-len(data) // n)
    return [data[i:i + k] for i in range(0, len(data), k)]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def manifest(path: Path, files: dict) -> Path:
    path.write_text(json.dumps({"files": [{"file": f"x/{n}", "sha256": sha(b), "bytes": len(b)} for n, b in files.items()]}))
    return path


def damaged(data: bytes, name: str) -> bytes:
    """A stored zip's bytes with one byte of member `name` flipped (its CRC no longer holds)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        off = z.getinfo(name).header_offset
    n, m = struct.unpack("<HH", data[off + 26:off + 30])
    raw = bytearray(data)
    raw[off + 30 + n + m + 3] ^= 0xFF
    return bytes(raw)


def npy_bytes(a) -> bytes:
    b = io.BytesIO()
    np.save(b, a)
    return b.getvalue()


def npz_bytes(**arrays) -> bytes:
    b = io.BytesIO()
    np.savez(b, **arrays)
    return b.getvalue()


def object_npy_bytes() -> bytes:
    """An object-array .npy whose payload is not a pickle: anything that unpickled it would raise."""
    b = io.BytesIO()
    np.lib.format.write_array_header_1_0(b, {"descr": "|O", "fortran_order": False, "shape": (3,)})
    b.write(b"NOT-A-PICKLE")
    return b.getvalue()


def bomb_pickle() -> bytes:
    """A pickle that imports a module that does not exist, if anything ever unpickles it."""
    return b"cedon_no_such_module_v910\nboom\n(tR."


def safetensors_bytes(tensors: dict) -> bytes:
    head, off = {"__metadata__": {"format": "pt"}}, 0
    for name, (dtype, shape) in tensors.items():
        n = int(np.prod(shape)) * {"F32": 4, "F16": 2}[dtype]
        head[name] = {"dtype": dtype, "shape": list(shape), "data_offsets": [off, off + n]}
        off += n
    h = json.dumps(head).encode()
    return struct.pack("<Q", len(h)) + h + bytes(off)


def read_report(out: Path) -> dict:
    return json.loads((out / "INTAKE.json").read_text(encoding="utf-8"))


def test_split_across_two_zips_is_rejoined_and_matched(tmp_path, capsys):
    data = inner_grade_zip()
    a, b, c = split(data, 3)
    za = write_zip(tmp_path / "Zip 03.zip", {"gpu/GPU_DATA_V2.zip.part_aa": a, "gpu/GPU_DATA_V2.zip.part_ab": b,
                                             "gpu/GPU_DATA_V2.zip.REJOIN.txt": b"cat GPU_DATA_V2.zip.part_* > ..."})
    zb = write_zip(tmp_path / "Zip 04.zip", {"gpu/GPU_DATA_V2.zip.part_ac": c})
    m = manifest(tmp_path / "MANIFEST_SHA256.json", {"GPU_DATA_V2.zip": data})
    out = tmp_path / "out"
    assert pi.main([str(out), str(za), str(zb), "--manifest", str(m)]) == 0
    rep = read_report(out)
    (row,) = rep["inner"]
    assert (row["status"], row["entry"], row["parts"]) == ("MATCH", "GPU_DATA_V2.zip", ["aa", "ab", "ac"])
    assert row["from"] == ["Zip 03.zip", "Zip 04.zip"] and row["crc"] == "OK" and row["part_gaps"] == []
    assert (out / "rejoined" / "GPU_DATA_V2.zip").read_bytes() == data
    assert row["contents"] == {".json": [1, len(json.dumps(list(range(300))))], ".md": [1, 300]}
    assert rep["pass"] and rep["manifest_zips_not_received"] == []
    assert "INTAKE PASS" in capsys.readouterr().out


def test_missing_middle_part_is_a_mismatch_with_its_gap(tmp_path):
    data = inner_grade_zip()
    a, _, c = split(data, 3)
    za = write_zip(tmp_path / "Zip 03.zip", {"GPU_DATA_V2.zip.part_aa": a})
    zb = write_zip(tmp_path / "Zip 04.zip", {"GPU_DATA_V2.zip.part_ac": c})
    m = manifest(tmp_path / "m.json", {"GPU_DATA_V2_2026-12-16.zip": data})
    out = tmp_path / "out"
    assert pi.main([str(out), str(za), str(zb), "--manifest", str(m)]) == 3
    rep = read_report(out)
    (row,) = rep["inner"]
    assert (row["status"], row["entry"], row["expected_sha256"]) == ("MISMATCH", "GPU_DATA_V2_2026-12-16.zip", sha(data))
    assert row["part_gaps"] == ["ab"] and row["crc"] != "OK" and not rep["pass"]
    assert rep["manifest_zips_not_received"] == []          # it arrived, damaged: not "not received"


def test_part_gaps_include_the_first_part_and_cross_the_letter_boundary():
    assert pi.part_gaps(["aa", "ac"]) == ["ab"]
    assert pi.part_gaps(["ab", "ac"]) == ["aa"]              # the first part is missing
    gaps = pi.part_gaps(["aa", "az", "bb"])
    assert len(gaps) == 25 and gaps[0] == "ab" and gaps[-1] == "ba"
    assert pi.part_gaps([]) == []


def test_manifest_inside_a_zip_is_used_and_missing_zips_are_named(tmp_path):
    data = inner_grade_zip()
    man = {"external": [{"file": "MAP_GRADE_2026-12-15.zip", "sha256": sha(data), "bytes": len(data)},
                        {"file": "GPU_DATA_V2.zip", "sha256": "77" * 32, "bytes": 155353651},
                        {"file": "notes.md", "sha256": "00" * 32, "bytes": 3}]}
    z1 = write_zip(tmp_path / "Zip 01.zip", {"MANIFEST_SHA256.json": json.dumps(man).encode(), "maps/MAP_GRADE.zip": data})
    rep = pi.intake(tmp_path / "out", [z1])
    assert rep["manifest_entries"] == 3
    assert (rep["inner"][0]["status"], rep["inner"][0]["entry"]) == ("MATCH", "MAP_GRADE_2026-12-15.zip")
    assert rep["manifest_zips_not_received"] == ["GPU_DATA_V2.zip"]


def test_arrays_are_listed_from_headers_only_two_zip_levels_down(tmp_path):
    nested = zip_bytes({"deep/pose.npy": npy_bytes(np.zeros((2, 2), np.float16))})
    model = zip_bytes({"weights.npz": npz_bytes(w=np.zeros((3, 4), np.float32), idx=np.arange(5)),
                       "odd.npy": object_npy_bytes(), "nested.zip": nested})
    z1 = write_zip(tmp_path / "Zip 02.zip", {"train/WEIGHTNET_GRADE.zip": model, "rows.npy": npy_bytes(np.ones(7))})
    rep = pi.intake(tmp_path / "out", [z1])
    arrays = {a["file"]: a["arrays"] for a in rep["training_files"]["arrays"]}
    assert arrays["Zip 02.zip:rows.npy"][""] == {"shape": [7], "dtype": "float64", "object_array": False}
    w = arrays["WEIGHTNET_GRADE.zip:weights.npz"]
    assert (w["w"]["shape"], w["w"]["dtype"], w["idx"]["shape"]) == ([3, 4], "float32", [5])
    assert arrays["WEIGHTNET_GRADE.zip:odd.npy"][""]["object_array"] is True
    assert arrays["WEIGHTNET_GRADE.zip:nested.zip:deep/pose.npy"][""]["dtype"] == "float16"
    assert len(arrays) == 4                                  # the inner zip is listed once, after rejoining
    assert rep["training_files"]["errors"] == []


def test_checkpoints_are_sized_and_never_unpickled(tmp_path):
    torch_like = zip_bytes({"ckpt/data.pkl": bomb_pickle(), "ckpt/data/0": bytes(400), "ckpt/data/1": bytes(24),
                            "ckpt/version": b"3\n"}, zipfile.ZIP_STORED)
    best = zip_bytes({"best8/enmd.safetensors": safetensors_bytes({"enc.w": ("F32", (10, 20)), "enc.b": ("F16", (5,))}),
                      "best8/encd.pt": torch_like, "best8/old.pkl": bomb_pickle()})
    z1 = write_zip(tmp_path / "Zip 05.zip", {"KAGGLE_BEST8.zip": best})
    rep = pi.intake(tmp_path / "out", [z1])
    t = rep["training_files"]
    (st,) = t["safetensors"]
    assert (st["tensors"], st["params"], st["params_by_dtype"]) == (2, 205, {"F32": 200, "F16": 5})
    pk = {p["file"].rsplit("/", 1)[-1]: p for p in t["pickles"]}
    assert (pk["encd.pt"]["format"], pk["encd.pt"]["storages"], pk["encd.pt"]["storage_bytes"]) == ("torch zip", 2, 424)
    assert pk["old.pkl"]["format"] == "pickle stream"
    assert t["errors"] == [] and "edon_no_such_module_v910" not in sys.modules


def test_key_named_members_are_never_read_or_named(tmp_path):
    keyzip = zip_bytes({"k.txt": SECRET, "k.npz": npz_bytes(k=np.zeros(1))})
    z1 = write_zip(tmp_path / "Zip 01.zip", {"secrets/Meshy_API.txt": SECRET, ".env": b"MESHY=" + SECRET,
                                             "backup/meshy_api_backup.zip": keyzip, "README.md": b"pack\n"})
    out = tmp_path / "out"
    rep = pi.intake(out, [z1])
    assert rep["outer"][0]["key_named_skipped"] == 3
    assert rep["outer"][0]["members"] == [{"name": "README.md", "bytes": 5}]
    assert rep["inner"] == [] and rep["training_files"]["arrays"] == []
    for f in out.rglob("*"):
        if f.is_file():
            raw = f.read_bytes()
            assert SECRET not in raw and b"meshy_api" not in raw.lower() and b".env" not in raw


def test_damaged_members_are_all_named_and_not_rejoined(tmp_path):
    data = inner_grade_zip()
    a, b = split(data, 2)
    outer = zip_bytes({"maps/REAL_GRADE.zip.part_aa": a, "maps/REAL_GRADE.zip.part_ab": b,
                       "maps/REPORT.md": b"report " * 40,
                       "maps/MOM_GRADE.zip": damaged(zip_bytes({"mom.md": b"mom " * 40}, zipfile.ZIP_STORED), "mom.md")},
                      zipfile.ZIP_STORED)
    z1 = tmp_path / "Zip 07.zip"
    z1.write_bytes(damaged(damaged(outer, "maps/REAL_GRADE.zip.part_aa"), "maps/REPORT.md"))
    out = tmp_path / "out"
    assert pi.main([str(out), str(z1)]) == 3
    rep = read_report(out)
    assert rep["outer"][0]["crc"] == "BAD"
    assert rep["outer"][0]["bad_members"] == ["maps/REAL_GRADE.zip.part_aa", "maps/REPORT.md"]
    rows = {r["file"]: r for r in rep["inner"]}
    assert (rows["REAL_GRADE.zip"]["status"], rows["REAL_GRADE.zip"]["crc"]) == ("UNREADABLE", "SOURCE BAD")
    assert not (out / "rejoined" / "REAL_GRADE.zip").exists()
    assert (rows["MOM_GRADE.zip"]["crc"], rows["MOM_GRADE.zip"]["bad_members"]) == ("BAD", ["mom.md"])
    assert rep["summary"]["inner_not_whole"] == 2 and not rep["pass"]


def test_a_truncated_upload_is_reported_not_crashed(tmp_path):
    full = zip_bytes({"VEHICLES_GRADE.zip": inner_grade_zip()})
    z1 = tmp_path / "Zip 09.zip"
    z1.write_bytes(full[: len(full) // 2])
    out = tmp_path / "out"
    assert pi.main([str(out), str(z1)]) == 3
    rep = read_report(out)
    assert rep["outer"][0]["crc"] == "NOT A ZIP" and rep["inner"] == [] and not rep["pass"]


def test_refusals(tmp_path, capsys):
    data = inner_grade_zip()
    z1 = write_zip(tmp_path / "Zip 06.zip", {"A_GRADE.zip": data})
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "x").write_text("x")
    assert pi.main([str(busy), str(z1)]) == 3
    assert pi.main([str(tmp_path / "o1"), str(tmp_path / "Zip 99.zip")]) == 3
    twin = tmp_path / "copy of Zip 06.zip"
    twin.write_bytes(z1.read_bytes())
    assert pi.main([str(tmp_path / "o2"), str(z1), str(twin)]) == 3
    z2 = write_zip(tmp_path / "Zip 07.zip", {"A_GRADE.zip.part_aa": data[:50]})
    assert pi.main([str(tmp_path / "o3"), str(z1), str(z2)]) == 3
    assert not (tmp_path / "o3").exists()                    # refused before anything was written
    z3 = write_zip(tmp_path / "Zip 08.zip", {"x/A_GRADE.zip": data, "note.txt": b"n"})
    assert pi.main([str(tmp_path / "o4"), str(z1), str(z3)]) == 3
    z4 = write_zip(tmp_path / "Zip 09.zip", {"bad name.zip": data})
    assert pi.main([str(tmp_path / "o5"), str(z4)]) == 3
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert pi.main([str(tmp_path / "o6"), str(z1), "--manifest", str(bad)]) == 3
    assert pi.main([]) == 2 and pi.main([str(tmp_path / "o7")]) == 2
    assert pi.main([str(tmp_path / "o8"), str(z1), "--manifest"]) == 2
    out = capsys.readouterr().out
    for msg in ("not empty", "is missing", "same bytes", "both whole and split", "arrived whole 2 times",
                "inner file name", "does not parse"):
        assert msg in out, msg


def test_runs_isolated_from_an_empty_folder(tmp_path):
    z1 = write_zip(tmp_path / "Zip 10.zip", {"maps/MOM_GRADE.zip": inner_grade_zip()})
    work = tmp_path / "empty"
    work.mkdir()
    r = subprocess.run([sys.executable, "-I", str(HERE.parent / "pack_intake.py"), str(tmp_path / "out"), str(z1)],
                       cwd=work, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "INTAKE PASS" in r.stdout and "NOT IN MANIFEST" in r.stdout
