"""Ledger of Sigma's real training data v2 (V9.10.1): every dataset loaded safely and checked against its report.

    python3 -I edon_studio/training_ledger.py DATA_DIR --report REAL_DATA_V2_REPORT.json [--expect-rows N] [--out F]

For every dataset the report lists (DATA_DIR/<name>.npz, e.g. pack_intake's rejoined/ folder): loaded with
allow_pickle=False (an object array is refused, never unpickled); every array's shape compared with the report; rows =
len(x), and every per-row array (y, y_*, *_id) must have as many; float arrays checked for NaN/Inf; id and label arrays
checked against the table they index (clip_id < len(names), y_joints < len(joint_names) with -1 = unmapped, ...), with
the group count and the largest group's share (what a group split has to work with); top-4 weight rows summed; label
balance for the classifiers. Writes F (default DATA_DIR/LEDGER.json). Exit 0 when every dataset is there, every shape
matches the report, nothing is non-finite, every id is in range and (with --expect-rows) the rows add up; 3 otherwise;
2 usage.
"""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import numpy as np

# dataset -> {id array: (table array, -1 allowed)}: what each id indexes in Sigma's export_real_data_v2.py
LINKS = {
    "enmd_full": {"clip_id": ("names", False)},
    "enmd_bodies76": {"body_id": ("bodies", False), "clip_id": ("clips", False)},
    "weightnet": {"source_id": ("sources", False), "y_joints": ("joint_names", True)},
    "garment_verts": {"y": ("garments", False)},
    "map_elements": {"y_tag": ("tags", False)},
}
CLASSIFIERS = {"anim_screener_v2": "y", "map_elements": "y_collision"}   # 0/1 labels


def per_row(name: str) -> bool:
    return name in ("x", "y") or name.startswith("y_") or name.endswith("_id")


def id_stats(a: np.ndarray, table_len: int, minus1: bool) -> dict:
    v = a.reshape(-1).astype(np.int64)
    ok = v[v >= 0] if minus1 else v
    groups, counts = np.unique(ok, return_counts=True)
    return {"table": None, "groups": int(len(groups)), "min": int(v.min()), "max": int(v.max()),
            "out_of_range": int(((v < (-1 if minus1 else 0)) | (v >= table_len)).sum()),
            "unmapped_minus_1": int((v == -1).sum()) if minus1 else 0,
            "largest_group_share": round(float(counts.max() / counts.sum()), 6) if len(counts) else None}


def float_stats(a: np.ndarray) -> dict:
    f = a[np.isfinite(a)].astype(np.float64)
    return {"min": float(f.min()), "max": float(f.max()), "mean": float(f.mean()), "std": float(f.std())} if f.size else {}


def check_dataset(path: Path, name: str, shapes: dict) -> dict:
    if not path.is_file():
        return {"error": "missing"}
    try:
        with np.load(path, allow_pickle=False) as z:
            arrays = {k: z[k] for k in z.files}
    except (ValueError, OSError, zipfile.BadZipFile, EOFError) as e:
        return {"error": f"{type(e).__name__}: {e}"[:300]}
    d = {"file": path.name, "bytes": path.stat().st_size, "arrays": {k: [list(v.shape), str(v.dtype)] for k, v in arrays.items()}}
    d["shape_mismatches"] = [{"array": k, "report": shapes.get(k), "file": list(arrays[k].shape) if k in arrays else None}
                             for k in sorted(set(shapes) | set(arrays))
                             if k not in arrays or list(arrays[k].shape) != shapes.get(k)]
    rows = int(arrays["x"].shape[0]) if "x" in arrays and arrays["x"].ndim else None
    d["rows"] = rows
    d["row_mismatches"] = [{"array": k, "rows": int(v.shape[0])} for k, v in arrays.items()
                           if per_row(k) and k != "x" and (not v.ndim or v.shape[0] != rows)]
    d["non_finite"] = {k: int((~np.isfinite(v)).sum()) for k, v in arrays.items()
                       if v.dtype.kind == "f" and not np.isfinite(v).all()}
    d["float_stats"] = {k: float_stats(v) for k, v in arrays.items() if v.dtype.kind == "f" and per_row(k) and k != "x"}
    d["ids"] = {}
    for k, (table, minus1) in LINKS.get(name, {}).items():
        if k in arrays and table in arrays:
            d["ids"][k] = {**id_stats(arrays[k], len(arrays[table]), minus1), "table": table}
    if "y_weights" in arrays:
        s = arrays["y_weights"].astype(np.float64).sum(1)
        d["weight_row_sum"] = {"min": float(s.min()), "max": float(s.max()), "max_abs_dev": float(np.abs(s - 1).max())}
    if name in CLASSIFIERS and CLASSIFIERS[name] in arrays:
        y = arrays[CLASSIFIERS[name]].reshape(-1)
        d["label_balance"] = {"positive": int((y > 0.5).sum()), "negative": int((y <= 0.5).sum()),
                              "other_values": int((~np.isin(y, (0.0, 1.0))).sum())}
    if name == "map_elements" and "y_tag" in arrays:
        c = np.bincount(arrays["y_tag"].astype(np.int64), minlength=len(arrays.get("tags", [])))
        d["tag_rows"] = {"tags_with_rows": int((c > 0).sum()), "tags_under_10_rows": int(((c > 0) & (c < 10)).sum()),
                         "largest_tag_share": round(float(c.max() / c.sum()), 6)}
    if name == "chaos_control_v2" and {"x", "param_keys", "axes"} <= set(arrays):
        d["x_columns"] = {"columns": int(arrays["x"].shape[1]), "dials": len(arrays["param_keys"]),
                          "axis_one_hot": len(arrays["axes"]), "other": int(arrays["x"].shape[1]) - len(arrays["param_keys"])
                          - len(arrays["axes"])}
    return d


def dataset_ok(d: dict) -> bool:
    return ("error" not in d and not d["shape_mismatches"] and not d["row_mismatches"] and not d["non_finite"]
            and all(v["out_of_range"] == 0 for v in d["ids"].values()))


def ledger(data_dir: Path, report_path: Path, expect_rows: int | None = None) -> dict:
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    datasets = {name: check_dataset(Path(data_dir) / f"{name}.npz", name, spec.get("shapes", {}))
                for name, spec in report.items()}
    total = sum(d.get("rows") or 0 for d in datasets.values())
    led = {"format": "edon-training-ledger/1", "data_dir": str(data_dir), "report": str(report_path),
           "datasets": datasets, "rows_total": total}
    ok = all(dataset_ok(d) for d in datasets.values())
    if expect_rows is not None:
        led["expect_rows"] = {"expected": expect_rows, "measured": total, "ok": total == expect_rows}
        ok = ok and total == expect_rows
    led["pass"] = ok
    return led


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    opts = {}
    for flag in ("--report", "--expect-rows", "--out"):
        if flag in a:
            i = a.index(flag)
            if i + 1 >= len(a):
                print(__doc__)
                return 2
            opts[flag] = a[i + 1]
            del a[i:i + 2]
    if len(a) != 1 or "--report" not in opts or any(x.startswith("--") for x in a):
        print(__doc__)
        return 2
    try:
        expect = int(opts["--expect-rows"]) if "--expect-rows" in opts else None
    except ValueError:
        print(__doc__)
        return 2
    led = ledger(Path(a[0]), Path(opts["--report"]), expect)
    out = Path(opts.get("--out", Path(a[0]) / "LEDGER.json"))
    out.write_text(json.dumps(led, indent=1), encoding="utf-8")
    for name, d in led["datasets"].items():
        if "error" in d:
            print(f"LEDGER {name}: {d['error']}")
            continue
        ids = ", ".join(f"{k} {v['groups']} groups (largest {v['largest_group_share']:.1%})" for k, v in d["ids"].items())
        flags = [f"{len(d['shape_mismatches'])} shape mismatch(es)"] if d["shape_mismatches"] else []
        flags += [f"{len(d['row_mismatches'])} row mismatch(es)"] if d["row_mismatches"] else []
        flags += [f"non-finite {d['non_finite']}"] if d["non_finite"] else []
        flags += [f"{k} out of range {v['out_of_range']}" for k, v in d["ids"].items() if v["out_of_range"]]
        print(f"LEDGER {name}: {d['rows']:,} rows, shapes {'match' if not d['shape_mismatches'] else 'DIFFER'}"
              + (f", {ids}" if ids else "") + (f"; {'; '.join(flags)}" if flags else ""))
    e = led.get("expect_rows")
    print(f"LEDGER {'PASS' if led['pass'] else 'FAIL'}: {len(led['datasets'])} datasets, {led['rows_total']:,} rows"
          + (f" (expected {e['expected']:,}: {'equal' if e['ok'] else 'DIFFERENT'})" if e else ""))
    return 0 if led["pass"] else 3


if __name__ == "__main__":
    sys.exit(main())
