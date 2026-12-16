"""Intake of Sigma's council pack (V9.10): what arrived, whether it is whole, and what its training files hold.

    python3 -I edon_studio/pack_intake.py OUT_DIR ZIP [ZIP ...] [--manifest MANIFEST_SHA256.json ...]

For every outer zip: bytes, SHA-256, a CRC check of every member (every damaged member is named, not only the first)
and its members. Inner files split into NAME.part_aa, .part_ab, ... (Sigma's REJOIN notes: "cat NAME.part_* > NAME;
sha256 whole file in MANIFEST_SHA256.json") are rejoined in part order, across all the outer zips given (a split file
may straddle two of them), into OUT_DIR/rejoined/NAME; whole inner .zip files are copied there too. Each one is then
matched against the manifests: MATCH (an entry has its SHA-256 and size), MISMATCH (an entry has its name, dates
aside, but other bytes: a part is missing or damaged), NOT IN MANIFEST, or UNREADABLE (one of its parts failed the
CRC check in its outer zip, so nothing is rejoined). A MANIFEST_SHA256.json inside an outer zip is used too, and
every .zip a manifest lists that did not arrive is named. Members named like key files (*Meshy_API*, .env, the v1
audit reports) are never read, extracted or named in the report; they are only counted.

Training files in the outer zips and in the rejoined zips (and in zips inside those, two levels down) are listed
without loading any data: .npz/.npy from their .npy headers (names, shapes, dtypes; object arrays are flagged, never
unpickled), .safetensors from their JSON header (tensors, parameters per dtype), and pickle-based checkpoints
(.pt/.pth/.ckpt/.pkl) by size, plus the storage bytes of a zip-format torch file. Nothing is ever unpickled.
Writes OUT_DIR/INTAKE.json. Exit 0 when every CRC is good, every inner file is whole and nothing is a MISMATCH;
3 otherwise or when refused; 2 usage.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

import numpy as np

KEY_NAMES = ("meshy_api", ".env", "audit_report.json", "audit_summary.md")
PART = re.compile(r"^(?P<base>.+)\.part_(?P<part>[a-z]{2})$")
DATE = re.compile(r"_\d{4}-\d{2}-\d{2}")
NAME_OK = re.compile(r"[\w.+-]+")
PICKLE_EXT = (".pt", ".pth", ".ckpt", ".pkl", ".pickle")
MAX_DEPTH = 2                       # zips inside a rejoined zip are listed, and zips inside those
MAX_ST_HEADER = 100 << 20           # a safetensors JSON header larger than this is not read
READ_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, ValueError, KeyError, TypeError, OSError,
               NotImplementedError, RuntimeError, struct.error)


class IntakeRefused(ValueError):
    pass


def is_key_name(name: str) -> bool:
    low = name.lower().replace("\\", "/").rsplit("/", 1)[-1]
    return any(k in low for k in KEY_NAMES)


def manifest_entries(obj) -> list:
    """Every {"file", "sha256"[, "bytes"]} entry anywhere in a manifest."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("file"), str) and isinstance(o.get("sha256"), str):
                out.append({"file": o["file"].rsplit("/", 1)[-1], "sha256": o["sha256"].lower(), "bytes": o.get("bytes")})
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return out


def match(entries: list, name: str, sha: str, size: int) -> dict:
    for e in entries:
        if e["sha256"] == sha and e["bytes"] in (None, size):
            return {"status": "MATCH", "entry": e["file"]}
    key = DATE.sub("", name)
    for e in entries:
        if DATE.sub("", e["file"]) == key:
            return {"status": "MISMATCH", "entry": e["file"], "expected_sha256": e["sha256"], "expected_bytes": e["bytes"]}
    return {"status": "NOT IN MANIFEST", "entry": None}


def part_gaps(letters: list) -> list:
    """Missing parts before the last one present (aa..az, ba..; a missing last part shows only in the bytes)."""
    have = {(ord(a) - 97) * 26 + ord(b) - 97 for a, b in letters}
    return [chr(97 + k // 26) + chr(97 + k % 26) for k in range(max(have) + 1) if k not in have] if have else []


def npy_header(f) -> dict:
    version = np.lib.format.read_magic(f)
    if version == (1, 0):
        shape, fortran, dtype = np.lib.format.read_array_header_1_0(f)
    elif version in ((2, 0), (3, 0)):
        shape, fortran, dtype = np.lib.format.read_array_header_2_0(f)
    else:
        raise ValueError(f"npy format {version}")
    return {"shape": list(shape), "dtype": str(dtype), "object_array": bool(dtype.hasobject)}


def npz_inventory(fileobj, name: str) -> dict:
    arrays = {}
    with zipfile.ZipFile(fileobj) as z:
        for i in z.infolist():
            if i.filename.endswith(".npy"):
                with z.open(i) as f:
                    try:
                        arrays[i.filename[:-4]] = npy_header(f)
                    except ValueError as e:
                        arrays[i.filename[:-4]] = {"error": str(e)}
    return {"file": name, "arrays": arrays}


def safetensors_header(f) -> dict:
    (n,) = struct.unpack("<Q", f.read(8))
    if n > MAX_ST_HEADER:
        raise ValueError(f"safetensors header of {n:,} bytes")
    head = json.loads(f.read(n).decode("utf-8"))
    per_dtype = {}
    for k, v in head.items():
        if k != "__metadata__":
            per_dtype[v["dtype"]] = per_dtype.get(v["dtype"], 0) + math.prod(v["shape"])
    return {"tensors": sum(k != "__metadata__" for k in head), "params": sum(per_dtype.values()),
            "params_by_dtype": per_dtype}


def pickle_checkpoint(f, size: int) -> dict:
    """Size, and for a zip-format torch file its storages (data/N members). The pickle itself is never read."""
    try:
        with zipfile.ZipFile(f) as z:
            data = [i for i in z.infolist() if re.search(r"(^|/)data/\d+$", i.filename)]
            return {"bytes": size, "format": "torch zip", "storages": len(data),
                    "storage_bytes": sum(i.file_size for i in data)}
    except zipfile.BadZipFile:
        return {"bytes": size, "format": "pickle stream"}


def scan(z: zipfile.ZipFile, where: str, found: dict, levels: int) -> None:
    """Training files in an open zip into found[arrays|safetensors|pickles|errors]; zips inside, `levels` deep."""
    for i in z.infolist():
        n = i.filename
        if n.endswith("/") or is_key_name(n):
            continue
        low, tag = n.lower(), f"{where}:{n}"
        try:
            if low.endswith(".npz"):
                with z.open(i) as f:
                    found["arrays"].append(npz_inventory(f, tag))
            elif low.endswith(".npy"):
                with z.open(i) as f:
                    found["arrays"].append({"file": tag, "arrays": {"": npy_header(f)}})
            elif low.endswith(".safetensors"):
                with z.open(i) as f:
                    found["safetensors"].append({"file": tag, **safetensors_header(f)})
            elif low.endswith(PICKLE_EXT):
                with z.open(i) as f:
                    found["pickles"].append({"file": tag, **pickle_checkpoint(f, i.file_size)})
            elif low.endswith(".zip") and levels > 0:
                with z.open(i) as f, zipfile.ZipFile(f) as inner:
                    scan(inner, tag, found, levels - 1)
        except READ_ERRORS as e:
            found["errors"].append({"file": tag, "error": f"{type(e).__name__}: {e}"})


def check_members(z: zipfile.ZipFile) -> tuple:
    """(members, damaged member names, key-named count). Every member is read through its CRC; key-named ones are
    skipped and not named."""
    members, bad, keys = [], [], 0
    for i in z.infolist():
        if is_key_name(i.filename):
            keys += 1
            continue
        members.append({"name": i.filename, "bytes": i.file_size})
        if i.filename.endswith("/"):
            continue
        try:
            with z.open(i) as f:
                while f.read(1 << 20):
                    pass
        except READ_ERRORS:
            bad.append(i.filename)
    return members, bad, keys


def contents(z: zipfile.ZipFile) -> dict:
    """{extension: [files, bytes]} of a zip's members (key-named ones left out)."""
    h = {}
    for i in z.infolist():
        if not i.filename.endswith("/") and not is_key_name(i.filename):
            c = h.setdefault(Path(i.filename).suffix.lower() or "(none)", [0, 0])
            c[0] += 1
            c[1] += i.file_size
    return dict(sorted(h.items()))


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _stream(src, dst, h) -> int:
    n = 0
    for b in iter(lambda: src.read(1 << 20), b""):
        h.update(b)
        dst.write(b)
        n += len(b)
    return n


def _manifest(text: str, where: str) -> list:
    try:
        return manifest_entries(json.loads(text))
    except ValueError as e:
        raise IntakeRefused(f"manifest {where} does not parse: {e}") from None


def intake(out_dir: Path, zips: list, manifests: list = ()) -> dict:
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise IntakeRefused(f"{out_dir} exists and is not empty")
    entries = []
    for m in manifests:
        entries += _manifest(Path(m).read_text(encoding="utf-8"), str(m))
    found = {"arrays": [], "safetensors": [], "pickles": [], "errors": []}
    outer, groups, bad_src, seen = [], {}, set(), {}
    for zp in map(Path, zips):
        if not zp.is_file():
            raise IntakeRefused(f"{zp} is missing")
        sha = _sha(zp)
        if sha in seen:
            raise IntakeRefused(f"{zp.name} has the same bytes as {seen[sha]}")
        seen[sha] = zp.name
        row = {"zip": zp.name, "path": str(zp), "bytes": zp.stat().st_size, "sha256": sha}
        try:
            z = zipfile.ZipFile(zp)
        except READ_ERRORS as e:
            outer.append({**row, "crc": "NOT A ZIP", "error": str(e), "bad_members": [], "members": [],
                          "key_named_skipped": 0})
            continue
        with z:
            members, bad, keys = check_members(z)
            bad_src.update((str(zp), n) for n in bad)
            for i in z.infolist():
                n = i.filename
                if n.endswith("/") or is_key_name(n):
                    continue
                base = n.rsplit("/", 1)[-1]
                if base == "MANIFEST_SHA256.json" and n not in bad:
                    entries += _manifest(z.read(n).decode("utf-8"), f"{zp.name}:{n}")
                # a damaged part still joins its group, so the inner file shows as UNREADABLE instead of vanishing
                m = PART.match(base)
                if m and m.group("base").endswith(".zip"):
                    groups.setdefault(m.group("base"), []).append((m.group("part"), zp, n))
                elif base.endswith(".zip"):
                    groups.setdefault(base, []).append(("", zp, n))
            scan(z, zp.name, found, 0)          # inner zips are listed after rejoining, not here
        outer.append({**row, "crc": "OK" if not bad else "BAD", "bad_members": bad, "members": members,
                      "key_named_skipped": keys})
    for name, parts in groups.items():                  # refuse before anything is written
        if not NAME_OK.fullmatch(name):
            raise IntakeRefused(f"inner file name {name!r}")
        whole = [p for p in parts if p[0] == ""]
        if len(whole) > 1:
            raise IntakeRefused(f"{name} arrived whole {len(whole)} times")
        if whole and len(parts) > 1:
            raise IntakeRefused(f"{name} is both whole and split")
        if len({p[0] for p in parts}) != len(parts):
            raise IntakeRefused(f"{name}: a part appears twice")
    (out_dir / "rejoined").mkdir(parents=True, exist_ok=True)
    inner = []
    for name, parts in sorted(groups.items()):
        parts = sorted(parts, key=lambda p: p[0])
        letters = [p[0] for p in parts if p[0]]
        row = {"file": name, "parts": letters or None, "from": sorted({p[1].name for p in parts}),
               "part_gaps": part_gaps(letters)}
        if any((str(p[1]), p[2]) in bad_src for p in parts):
            row.update(bytes=None, sha256=None, status="UNREADABLE", entry=None, crc="SOURCE BAD")
            inner.append(row)
            continue
        dest = out_dir / "rejoined" / name
        h, size = hashlib.sha256(), 0
        with open(dest, "wb") as g:
            for _, zp, member in parts:
                with zipfile.ZipFile(zp) as z, z.open(member) as f:
                    size += _stream(f, g, h)
        row.update(bytes=size, sha256=h.hexdigest(), **match(entries, name, h.hexdigest(), size))
        try:
            z = zipfile.ZipFile(dest)
        except READ_ERRORS:
            row["crc"] = "NOT A ZIP"           # e.g. its last part is missing
        else:
            with z:
                _, bad, keys = check_members(z)
                row.update(crc="OK" if not bad else "BAD", bad_members=bad, key_named_skipped=keys, contents=contents(z))
                scan(z, name, found, MAX_DEPTH)
        inner.append(row)
    got_sha = {r["sha256"] for r in inner if r["sha256"]}
    got_name = {DATE.sub("", r["file"]) for r in inner}
    not_received = sorted({e["file"] for e in entries if e["file"].lower().endswith(".zip")
                           and e["sha256"] not in got_sha and DATE.sub("", e["file"]) not in got_name})
    count = lambda status: sum(r["status"] == status for r in inner)  # noqa: E731
    s = {"zips": len(outer), "crc_bad": sum(o["crc"] != "OK" for o in outer), "inner": len(inner),
         "match": count("MATCH"), "mismatch": count("MISMATCH"), "not_in_manifest": count("NOT IN MANIFEST"),
         "unreadable": count("UNREADABLE"), "inner_not_whole": sum(r["crc"] != "OK" for r in inner),
         "array_files": len(found["arrays"]), "safetensors": len(found["safetensors"]),
         "pickles": len(found["pickles"]), "read_errors": len(found["errors"]),
         "manifest_zips_not_received": len(not_received)}
    rep = {"format": "edon-pack-intake/2", "outer": outer, "inner": inner, "training_files": found,
           "manifest_entries": len(entries), "manifest_zips_not_received": not_received, "summary": s,
           "pass": s["crc_bad"] == 0 and s["mismatch"] == 0 and s["inner_not_whole"] == 0}
    (out_dir / "INTAKE.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep


def _arrays_line(n: dict) -> str:
    arr = [f"{k or '(array)'} {v.get('shape')} {v.get('dtype')}" + (" OBJECT" if v.get("object_array") else "")
           for k, v in n.get("arrays", {}).items()]
    return ", ".join(arr[:6]) + (f" +{len(arr) - 6} more" if len(arr) > 6 else "")


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    manifests = []
    while "--manifest" in a:
        i = a.index("--manifest")
        if i + 1 >= len(a):
            print(__doc__)
            return 2
        manifests.append(a[i + 1])
        del a[i:i + 2]
    if len(a) < 2 or any(x.startswith("--") for x in a):
        print(__doc__)
        return 2
    try:
        rep = intake(Path(a[0]), a[1:], manifests)
    except IntakeRefused as e:
        print(f"INTAKE REFUSED: {e}")
        return 3
    for o in rep["outer"]:
        print(f"INTAKE {o['zip']}: {o['bytes']:,} bytes, sha256 {o['sha256'][:12]}..., {len(o['members'])} members, "
              f"CRC {o['crc']}" + (f" {o['bad_members']}" if o["bad_members"] else "")
              + (f", {o['key_named_skipped']} key-named member(s) skipped" if o["key_named_skipped"] else ""))
    for r in rep["inner"]:
        parts = f"{len(r['parts'])} parts" if r["parts"] else "whole"
        size = f"{r['bytes']:,} bytes" if r["bytes"] is not None else "not rejoined"
        print(f"INTAKE   {r['status']:<15} {r['file']} ({parts} from {', '.join(r['from'])}, {size}, CRC {r['crc']})"
              + (f" = {r['entry']}" if r["entry"] else "") + (f" GAPS {r['part_gaps']}" if r["part_gaps"] else ""))
    t = rep["training_files"]
    for n in t["arrays"]:
        print(f"INTAKE   arrays {n['file']}: {_arrays_line(n)}")
    for n in t["safetensors"]:
        print(f"INTAKE   safetensors {n['file']}: {n['tensors']} tensors, {n['params']:,} parameters {n['params_by_dtype']}")
    for n in t["pickles"]:
        extra = f", {n['storages']} storages, {n['storage_bytes']:,} storage bytes" if n["format"] == "torch zip" else ""
        print(f"INTAKE   checkpoint {n['file']}: {n['bytes']:,} bytes, {n['format']}{extra} (not unpickled)")
    for n in t["errors"]:
        print(f"INTAKE   unreadable {n['file']}: {n['error']}")
    for f in rep["manifest_zips_not_received"]:
        print(f"INTAKE   not received: {f}")
    s = rep["summary"]
    print(f"INTAKE {'PASS' if rep['pass'] else 'FAIL'}: {s['zips']} zips ({s['crc_bad']} damaged), {s['inner']} inner "
          f"files: {s['match']} MATCH, {s['mismatch']} MISMATCH, {s['not_in_manifest']} not in the manifests, "
          f"{s['unreadable']} unreadable, {s['inner_not_whole']} not whole; training files: {s['array_files']} array, "
          f"{s['safetensors']} safetensors, {s['pickles']} pickle checkpoint(s), {s['read_errors']} unreadable; "
          f"{s['manifest_zips_not_received']} manifest zip(s) not received ({rep['manifest_entries']} manifest entries)")
    return 0 if rep["pass"] else 3


if __name__ == "__main__":
    sys.exit(main())
