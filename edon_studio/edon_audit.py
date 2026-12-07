#!/usr/bin/env python3
"""edon_audit.py - measurement, de-duplication and budget certification for 3-D assets (stdlib only).

Rules this module enforces (each one comes from a defect found in the first evidence audit):
  1. A file that cannot be measured has triangles = None and an `error`. It is never 0.
  2. Budget totals count each distinct model ONCE (SHA-256 of the model bytes), because the same
     file appears in many archive versions. The raw with-duplicates number is reported separately
     and never used for the budget.
  3. `certified` is True only when every distinct model was measured, no file failed to read,
     AND the total fits the ceiling.
  4. Key / secret files and key-named archives are never opened, hashed or listed.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import struct
import zipfile
import zlib
from datetime import datetime, timezone

import edon_fbx_reader as fbxr
import edon_mesh_convert as conv

AUDIT_SCHEMA = "edon.audit.evidence.v2"
SUPPORTED_3D_EXTS = (".glb", ".gltf", ".fbx", ".obj", ".3mf")
# The studio triangle ceiling is 200,000,000 (raised from 20,000,000 by Steven on 2026-12-07).
# One place to change it; override per run with the EDON_TRI_CEILING environment variable or --ceiling.
STUDIO_TRI_CEILING = int(os.environ.get("EDON_TRI_CEILING", "200000000"))
MAX_ENTRY_BYTES = 800 * 1024 * 1024
WORKSPACE_NAME = "Edon_3D_Labs_Studio_Workspace"
OUTPUT_PREFIX = "Edon_3D_Labs_Studio_Pack_"

UNMEASURED = {"vertices": None, "triangles": None, "joints": None, "animations": None, "measured": False}

# ----------------------------------------------------------------------------- sensitive names
_SENSITIVE_TOKENS = {"env", "apikey", "secret", "secrets", "credential", "credentials", "password",
                     "passwords", "passwd", "token", "tokens", "idrsa", "privatekey"}
_SENSITIVE_EXTS = (".pem", ".key", ".p12", ".pfx", ".keystore", ".jks", ".env")


def is_sensitive_name(path: str) -> bool:
    """True for key/secret-looking file or archive names. Word-based, so 'secretary' is fine."""
    base = os.path.basename(path.replace("\\", "/")).lower()
    if not base:
        return False
    if base.startswith(".env") or base.endswith(_SENSITIVE_EXTS):
        return True
    squashed = re.sub(r"[^a-z0-9]+", "", base)
    if any(k in squashed for k in ("apikey", "privatekey", "idrsa", "ided25519", "idecdsa")):
        return True
    tokens = set(re.split(r"[^a-z0-9]+", base))
    return bool(tokens & _SENSITIVE_TOKENS)


# ----------------------------------------------------------------------------- probes
def sniff_format(name: str, head: bytes) -> str:
    """Format from content first, extension second. 'BUNDLE' = a ZIP posing as a model file."""
    low = name.lower()
    if head[:4] == b"glTF":
        return "GLB"
    if head[:18] == b"Kaydara FBX Binary":
        return "FBX"
    if head[:4] == b"PK\x03\x04":
        return "3MF" if low.endswith(".3mf") else "BUNDLE"
    ext = os.path.splitext(low)[1].lstrip(".").upper()
    return ext or "UNKNOWN"


def _count_gltf_json(j: dict) -> dict:
    acc = j.get("accessors", [])
    verts = tris = 0
    for m in j.get("meshes", []):
        for p in m.get("primitives", []):
            pos = p.get("attributes", {}).get("POSITION")
            if pos is not None:
                verts += acc[pos]["count"]
            if "indices" in p:
                n = acc[p["indices"]]["count"]
            elif pos is not None:
                n = acc[pos]["count"]
            else:
                n = 0
            mode = p.get("mode", 4)
            if mode == 4:
                tris += n // 3
            elif mode in (5, 6):
                tris += max(0, n - 2)
    skins = j.get("skins", [])
    return {"vertices": verts, "triangles": tris,
            "joints": max((len(s.get("joints", [])) for s in skins), default=0),
            "animations": len(j.get("animations", [])), "measured": True}


def probe_glb(raw: bytes) -> dict:
    """Counts from a GLB's JSON chunk. Raises ValueError when the header or chunk is invalid."""
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError("not a GLB (bad magic or too short)")
    total = struct.unpack_from("<I", raw, 8)[0]
    clen, ctype = struct.unpack_from("<I4s", raw, 12)
    if ctype != b"JSON":
        raise ValueError("first GLB chunk is not JSON")
    if 20 + clen > len(raw):
        raise ValueError("GLB JSON chunk is truncated")
    if total > len(raw):
        raise ValueError("GLB is shorter than its header says (truncated download?)")
    return _count_gltf_json(json.loads(raw[20:20 + clen]))


def probe_gltf(raw: bytes) -> dict:
    return _count_gltf_json(json.loads(raw.decode("utf-8")))


def probe_obj(raw: bytes) -> dict:
    verts = tris = 0
    for line in raw.split(b"\n"):
        if line.startswith(b"v "):
            verts += 1
        elif line.startswith(b"f "):
            n = len(line.split()) - 1
            if n >= 3:
                tris += n - 2
    if verts == 0:
        raise ValueError("OBJ has no vertices")
    return {"vertices": verts, "triangles": tris, "joints": 0, "animations": 0, "measured": True}


def probe_3mf(raw: bytes) -> dict:
    m = conv.parse_3mf(raw, "audit")
    return {"vertices": m.vertex_count, "triangles": m.triangle_count, "joints": 0, "animations": 0,
            "measured": True}


def probe_fbx(raw: bytes) -> dict:
    m = fbxr.measure_fbx(raw)
    return {"vertices": m["vertices"], "triangles": m["triangles"], "joints": m["bone_names_unique"],
            "animations": m["animation_stacks"], "measured": True,
            "triangles_instanced": m["triangles_instanced"], "bone_nodes": m["bones"],
            "fbx_version": m["fbx_version"], "fbx_encoding": m["fbx_encoding"]}


_PROBES = {"GLB": probe_glb, "GLTF": probe_gltf, "OBJ": probe_obj, "3MF": probe_3mf, "FBX": probe_fbx}


def measure_model(fmt: str, raw: bytes) -> dict:
    """Measure one model. Returns measured fields, or UNMEASURED fields plus `error`. Never raises."""
    probe = _PROBES.get(fmt)
    if probe is None:
        return dict(UNMEASURED, error=f"no measurer for format {fmt}")
    try:
        return probe(raw)
    except (fbxr.FBXError, conv.Mesh3MFError, ValueError, KeyError, IndexError, struct.error,
            UnicodeDecodeError, zipfile.BadZipFile) as exc:
        return dict(UNMEASURED, error=f"{type(exc).__name__}: {exc}")


# ----------------------------------------------------------------------------- discovery
def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def make_asset(**kw) -> dict:
    base = {"label": "", "archive": "", "inner_path": "", "nested_path": "", "source_type": "",
            "disk_path": "", "format": "", "on_device": True, "sha256": None, "model_sha256": None,
            "bytes": None, "error": None}
    base.update(UNMEASURED)
    base.update(kw)
    return base


def _record(label, archive, inner_path, nested_path, source_type, disk_path, name, raw, outer_sha):
    fmt = sniff_format(name, raw[:32])
    a = make_asset(label=label, archive=archive, inner_path=inner_path, nested_path=nested_path,
                   source_type=source_type, disk_path=disk_path, format=fmt, bytes=len(raw),
                   sha256=outer_sha, model_sha256=sha256_hex(raw))
    a.update(measure_model(fmt, raw))
    return a


def _entries_of_model_bytes(raw: bytes, name: str):
    """Yield (name, bytes) for a model file; a Meshy ZIP bundle yields the model files inside it."""
    if raw[:4] == b"PK\x03\x04" and not name.lower().endswith(".3mf"):
        zf = zipfile.ZipFile(io.BytesIO(raw))
        for info in zf.infolist():
            if (info.is_dir() or not info.filename.lower().endswith(SUPPORTED_3D_EXTS)
                    or info.file_size > MAX_ENTRY_BYTES):
                continue
            yield info.filename, zf.read(info), True
    else:
        yield name, raw, False


def _scan_zip(full_path: str, assets: list, skipped: list) -> None:
    fname = os.path.basename(full_path)
    stem = os.path.splitext(fname)[0]
    with zipfile.ZipFile(full_path) as zf:
        for info in zf.infolist():
            # Only model-extension entries are read, and those are judged by content, not by name:
            # "token_coin.glb" is a model. Key-looking names are filtered for archives and other files.
            if info.is_dir() or not info.filename.lower().endswith(SUPPORTED_3D_EXTS):
                continue
            if info.file_size > MAX_ENTRY_BYTES:
                assets.append(make_asset(label=f"{stem} -> {os.path.basename(info.filename)}", archive=fname,
                                         inner_path=info.filename, source_type="zip", disk_path=full_path,
                                         format=os.path.splitext(info.filename)[1].lstrip(".").upper(),
                                         bytes=info.file_size, error="entry larger than the audit size limit"))
                continue
            try:
                raw = zf.read(info)
                outer = sha256_hex(raw)
                found = list(_entries_of_model_bytes(raw, info.filename))
            except (zipfile.BadZipFile, zlib.error, RuntimeError, OSError, NotImplementedError) as exc:
                assets.append(make_asset(label=f"{stem} -> {os.path.basename(info.filename)}", archive=fname,
                                         inner_path=info.filename, source_type="zip", disk_path=full_path,
                                         format=os.path.splitext(info.filename)[1].lstrip(".").upper(),
                                         bytes=info.file_size, error=f"{type(exc).__name__}: {exc}"))
                continue
            for inner_name, inner_raw, nested in found:
                if nested:
                    assets.append(_record(f"{stem} -> {os.path.basename(inner_name)}", fname, info.filename,
                                          inner_name, "zip_nested", full_path, inner_name, inner_raw, outer))
                else:
                    assets.append(_record(f"{stem} -> {os.path.basename(info.filename)}", fname, info.filename,
                                          "", "zip", full_path, info.filename, raw, outer))


def scan_dirs(search_dirs, skipped=None, errors=None):
    """Walk folders; open every .zip (and Meshy bundles inside) and every model file.

    Returns (assets, zip_count, errors). `skipped` (list) receives one {"kind": ...} per key/secret
    file or archive that was left unopened; names are never recorded."""
    skipped = [] if skipped is None else skipped
    errors = [] if errors is None else errors
    assets, seen, visited = [], set(), set()
    zip_count = 0
    for folder in search_dirs:
        if not os.path.isdir(folder):
            continue
        real = os.path.realpath(folder)
        if real in visited:
            continue
        visited.add(real)
        for root, dirs, files in os.walk(real):
            dirs[:] = [d for d in dirs if d != WORKSPACE_NAME and not d.startswith(".")]
            for fname in sorted(files):
                full = os.path.realpath(os.path.join(root, fname))
                if full in seen:
                    continue
                seen.add(full)
                low = fname.lower()
                is_zip = low.endswith(".zip") and not fname.startswith(OUTPUT_PREFIX)
                is_model = low.endswith(SUPPORTED_3D_EXTS)
                if not (is_zip or is_model):
                    if is_sensitive_name(fname):
                        skipped.append({"kind": "file"})
                    continue
                if is_zip and is_sensitive_name(fname):
                    skipped.append({"kind": "archive"})
                    continue
                try:
                    if is_zip:
                        zip_count += 1
                        _scan_zip(full, assets, skipped)
                    else:
                        size = os.path.getsize(full)
                        if size > MAX_ENTRY_BYTES:
                            assets.append(make_asset(label=os.path.splitext(fname)[0], archive="(standalone file)",
                                                     inner_path=fname, source_type="file", disk_path=full,
                                                     format=os.path.splitext(fname)[1].lstrip(".").upper(),
                                                     bytes=size, error="file larger than the audit size limit"))
                            continue
                        with open(full, "rb") as fh:
                            raw = fh.read()
                        outer = sha256_hex(raw)
                        for inner_name, inner_raw, nested in _entries_of_model_bytes(raw, fname):
                            label = os.path.splitext(fname)[0] if not nested else \
                                f"{os.path.splitext(fname)[0]} -> {os.path.basename(inner_name)}"
                            assets.append(_record(label, "(standalone file)", fname, inner_name if nested else "",
                                                  "file_nested" if nested else "file", full, inner_name,
                                                  inner_raw, outer))
                except (zipfile.BadZipFile, OSError, ValueError, KeyError, struct.error) as exc:
                    errors.append({"path": full, "error": f"{type(exc).__name__}: {exc}"})
    for i, a in enumerate(assets):
        a["id"] = i
    return assets, zip_count, errors


# ----------------------------------------------------------------------------- budget
def _key(a: dict):
    return a.get("model_sha256") or a.get("sha256") or ("id", a.get("id"), a.get("label"))


def unique_assets(assets: list) -> list:
    seen, out = set(), []
    for a in assets:
        k = _key(a)
        if k not in seen:
            seen.add(k)
            out.append(a)
    return out


def budget_from_assets(assets: list, ceiling: int = STUDIO_TRI_CEILING, scan_errors: int = 0) -> dict:
    """Budget over distinct models. `scan_errors` = files/archives that could not be read: their
    models are missing from `assets`, so the total is unknown and nothing is certified."""
    uniq = unique_assets(assets)
    measured = [a for a in uniq if a.get("triangles") is not None]
    unmeasured = [a for a in uniq if a.get("triangles") is None]
    total = sum(a["triangles"] for a in measured)
    raw_total = sum(a["triangles"] or 0 for a in assets)
    counts = {}
    for a in assets:
        counts[_key(a)] = counts.get(_key(a), 0) + 1
    dup_files = len(assets) - len(uniq)
    dup_tris = raw_total - total
    certified = bool(uniq) and not unmeasured and not scan_errors and total <= ceiling
    if not uniq:
        note = "NOT certified: no models were found, so there is nothing to certify."
    elif scan_errors:
        note = (f"NOT certified: {scan_errors} file(s) or archive(s) could not be read, so their models are "
                f"missing and the true total is unknown (it is at least {total:,}).")
    elif unmeasured:
        note = (f"NOT certified: {len(unmeasured)} distinct model(s) could not be measured, so the true "
                f"total is unknown (it is at least {total:,}).")
    elif total > ceiling:
        note = "NOT certified: measured total is over the ceiling."
    else:
        note = "Certified: every distinct model was measured and the total fits the ceiling."
    return {"ceiling": ceiling, "measured_total": total, "headroom": ceiling - total,
            "over_ceiling": total > ceiling, "unique_models": len(uniq), "unique_measured": len(measured),
            "unmeasured_assets": len(unmeasured), "duplicate_files": dup_files,
            "duplicate_triangles": dup_tris, "raw_total_with_duplicates": raw_total,
            "scan_errors": scan_errors, "certified": certified, "certification_note": note}


# ----------------------------------------------------------------------------- report
def _slim(a: dict, seen_in: int) -> dict:
    keys = ("format", "bytes", "vertices", "triangles", "joints", "animations", "measured", "error",
            "sha256", "model_sha256", "triangles_instanced", "bone_nodes", "fbx_version")
    row = {k: a.get(k) for k in keys if k in a}
    row.update({"first_seen_archive": a["archive"], "first_seen_path": a["inner_path"],
                "nested_path": a.get("nested_path") or None, "seen_in_n_places": seen_in})
    return row


def build_audit_report(assets: list, zip_count: int, errors: list, skipped: list,
                       ceiling: int = STUDIO_TRI_CEILING, now: str | None = None) -> dict:
    uniq = unique_assets(assets)
    places = {}
    for a in assets:
        places[_key(a)] = places.get(_key(a), 0) + 1
    by_fmt = {}
    for a in uniq:
        f = by_fmt.setdefault(a["format"], {"unique": 0, "measured": 0, "unmeasured": 0, "triangles": 0})
        f["unique"] += 1
        if a.get("triangles") is None:
            f["unmeasured"] += 1
        else:
            f["measured"] += 1
            f["triangles"] += a["triangles"]
    skinned = [a for a in uniq if (a.get("joints") or 0) > 0]
    return {
        "schema_version": AUDIT_SCHEMA,
        "generated_at_utc": now or datetime.now(timezone.utc).isoformat(),
        "method": {"dedupe": "SHA-256 of the model bytes (Meshy bundles: of the inner model)",
                   "unmeasured": "triangles=null with an error; never 0",
                   "certified": "true only if every distinct model is measured and total <= ceiling",
                   "fbx": "edon_fbx_reader (offline); triangles = unique geometry, "
                          "triangles_instanced = per model use (viewer count)"},
        "zip_archives_scanned": zip_count,
        "model_entries_seen": len(assets),
        "budget": budget_from_assets(assets, ceiling, scan_errors=len(errors)),
        "by_format": by_fmt,
        "rig_candidates": {"distinct_models_with_a_skin": len(skinned),
                           "distinct_models_with_exactly_65_joints": sum(1 for a in skinned if a["joints"] == 65)},
        "skipped_key_or_secret_items": len(skipped),
        "scan_errors": errors,
        "unmeasured_models": [_slim(a, places[_key(a)]) for a in uniq if a.get("triangles") is None],
        "models": [_slim(a, places[_key(a)]) for a in uniq],
    }


# ----------------------------------------------------------------------------- legacy report
def reaudit_legacy_report(report: dict, fresh: dict | None = None, ceiling: int = STUDIO_TRI_CEILING) -> dict:
    """Recompute the numbers of a v1 audit_report.json ({archives:[{models}], standalone_models}).

    `fresh` maps sha256 -> measured dict (triangles, vertices, ...) from a newer measurement, and
    only files with a non-None triangle count are used. Everything else keeps its legacy value or,
    for FBX/unparsed rows whose legacy count is 0, becomes unmeasured (None)."""
    fresh = fresh or {}
    rows = []
    for arch in report.get("archives", []):
        for m in arch.get("models", []):
            rows.append(dict(m, archive=m.get("archive") or arch.get("archive_name")))
    rows += [dict(m) for m in report.get("standalone_models", [])]
    assets = []
    for i, m in enumerate(rows):
        tri, verts = m.get("triangles"), m.get("vertices")
        legacy_unmeasured = (m.get("format") == "FBX") or (m.get("parsed") is False) or tri is None
        sha = m.get("sha256")
        used_fresh = False
        if sha in fresh and fresh[sha].get("triangles") is not None:
            tri, verts = fresh[sha]["triangles"], fresh[sha].get("vertices")
            legacy_unmeasured, used_fresh = False, True
        if legacy_unmeasured and not used_fresh:
            tri = verts = None
        assets.append(make_asset(
            label=m.get("filename", ""), archive=m.get("archive", ""), inner_path=m.get("inner_path", ""),
            format=m.get("format", ""), bytes=m.get("size_bytes"), sha256=sha, model_sha256=sha,
            triangles=tri, vertices=verts, joints=m.get("joints"), animations=m.get("animations"),
            measured=tri is not None, error=None if tri is not None else "no triangle count in source report",
            id=i, measured_by="fresh" if used_fresh else "legacy"))
    return build_audit_report(assets, report.get("summary", {}).get("zip_archives_audited", 0), [], [], ceiling)


def dump(report: dict, path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
