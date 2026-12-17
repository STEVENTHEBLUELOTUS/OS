"""V9.10.1 training ledger (training_ledger.py): Sigma's real data v2 loaded safely and checked against its report:
shapes, rows, non-finite values, ids against the tables they index, object arrays refused, the row total.

Every file here is built by the test; none of Sigma's files are used.
"""
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import training_ledger as tl  # noqa: E402


def save(path: Path, **arrays) -> dict:
    np.savez_compressed(path, **arrays)
    return {"shapes": {k: list(np.asarray(v).shape) for k, v in arrays.items()}, "note": "fixture"}


def dataset_dir(tmp_path: Path, **overrides) -> tuple:
    """Two datasets shaped like Sigma's (clip ids indexing names; top-4 joints and weights), and their report."""
    d = tmp_path / "data_v2"
    d.mkdir()
    rng = np.random.default_rng(3)          # array contents only: the ledger checks bytes and ranges, not quality
    enmd = dict(x=rng.random((60, 6), dtype=np.float32), y=rng.random((60, 6), dtype=np.float32),
                clip_id=np.repeat(np.arange(6, dtype=np.int32), 10), names=np.array([f"clip{i}" for i in range(6)]))
    w = rng.random((40, 4)).astype(np.float32)
    wn = dict(x=rng.random((40, 12), dtype=np.float32), y_joints=rng.integers(-1, 65, (40, 4)).astype(np.int16),
              y_weights=w / w.sum(1, keepdims=True), source_id=rng.integers(0, 3, 40).astype(np.int32),
              sources=np.array(["a", "b", "c"]), joint_names=np.array([f"j{i}" for i in range(65)]))
    enmd.update(overrides.get("enmd_full", {}))
    wn.update(overrides.get("weightnet", {}))
    report = {"enmd_full": save(d / "enmd_full.npz", **enmd), "weightnet": save(d / "weightnet.npz", **wn)}
    for name, shapes in overrides.get("report_shapes", {}).items():
        report[name]["shapes"].update(shapes)
    rp = tmp_path / "REAL_DATA_V2_REPORT.json"
    rp.write_text(json.dumps(report))
    return d, rp


def test_matching_datasets_pass_and_rows_add_up(tmp_path, capsys):
    d, rp = dataset_dir(tmp_path)
    out = tmp_path / "LEDGER.json"
    assert tl.main([str(d), "--report", str(rp), "--expect-rows", "100", "--out", str(out)]) == 0
    led = json.loads(out.read_text())
    assert (led["rows_total"], led["pass"]) == (100, True)
    e = led["datasets"]["enmd_full"]
    assert (e["rows"], e["shape_mismatches"], e["non_finite"]) == (60, [], {})
    assert e["ids"]["clip_id"] == {"table": "names", "groups": 6, "min": 0, "max": 5, "out_of_range": 0,
                                   "unmapped_minus_1": 0, "largest_group_share": 0.166667}
    wn = led["datasets"]["weightnet"]
    assert wn["ids"]["y_joints"]["out_of_range"] == 0 and wn["weight_row_sum"]["max_abs_dev"] < 1e-5
    assert "LEDGER PASS: 2 datasets, 100 rows" in capsys.readouterr().out


def test_a_shape_that_differs_from_the_report_fails(tmp_path):
    d, rp = dataset_dir(tmp_path, report_shapes={"enmd_full": {"x": [61, 6]}})
    led = tl.ledger(d, rp)
    assert led["datasets"]["enmd_full"]["shape_mismatches"] == [{"array": "x", "report": [61, 6], "file": [60, 6]}]
    assert not led["pass"]


def test_non_finite_values_and_out_of_range_ids_fail(tmp_path):
    x = np.ones((60, 6), np.float32)
    x[3, 2], x[7, 0] = np.nan, np.inf
    cid = np.repeat(np.arange(6, dtype=np.int32), 10)
    cid[-1] = 6                                          # one past the 6 names
    d, rp = dataset_dir(tmp_path, enmd_full={"x": x, "clip_id": cid})
    led = tl.ledger(d, rp)
    e = led["datasets"]["enmd_full"]
    assert e["non_finite"] == {"x": 2} and e["ids"]["clip_id"]["out_of_range"] == 1 and not led["pass"]


def test_rows_that_disagree_within_a_dataset_fail(tmp_path):
    d, rp = dataset_dir(tmp_path, enmd_full={"y": np.ones((59, 6), np.float32)},
                        report_shapes={"enmd_full": {"y": [59, 6]}})
    led = tl.ledger(d, rp)
    assert led["datasets"]["enmd_full"]["row_mismatches"] == [{"array": "y", "rows": 59}] and not led["pass"]


def test_object_arrays_are_refused_never_unpickled(tmp_path):
    d, rp = dataset_dir(tmp_path)
    bomb = b"cedon_ledger_no_such_module\nboom\n(tR."     # imports a module that does not exist if unpickled
    head = io.BytesIO()
    np.lib.format.write_array_header_1_0(head, {"descr": "|O", "fortran_order": False, "shape": (1,)})
    with zipfile.ZipFile(d / "weightnet.npz", "a") as z:
        z.writestr("evil.npy", head.getvalue() + bomb)
    led = tl.ledger(d, rp)
    assert "allow_pickle" in led["datasets"]["weightnet"]["error"] and not led["pass"]
    assert "edon_ledger_no_such_module" not in sys.modules


def test_a_missing_dataset_and_a_wrong_total_fail(tmp_path):
    d, rp = dataset_dir(tmp_path)
    (d / "weightnet.npz").unlink()
    led = tl.ledger(d, rp, expect_rows=100)
    assert led["datasets"]["weightnet"]["error"] == "missing" and led["rows_total"] == 60
    assert led["expect_rows"] == {"expected": 100, "measured": 60, "ok": False} and not led["pass"]
    assert tl.main([]) == 2 and tl.main([str(d)]) == 2


def test_runs_isolated_from_an_empty_folder(tmp_path):
    d, rp = dataset_dir(tmp_path)
    work = tmp_path / "empty"
    work.mkdir()
    r = subprocess.run([sys.executable, "-I", str(HERE.parent / "training_ledger.py"), str(d), "--report", str(rp)],
                       cwd=work, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "LEDGER PASS" in r.stdout
