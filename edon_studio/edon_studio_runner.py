#!/usr/bin/env python3
"""Edon 3-D Labs & Studio — short-command runner (v9.1.1, stdlib only, Pydroid-safe).

One entry point for the four routine jobs, so every shell command stays short:

    ./run_edon.sh test                                   # pytest + JSON/Markdown summary
    ./run_edon.sh audit --scan ~/Downloads               # measure models, check the budget
    ./run_edon.sh convert model.3mf --target-height 1.75 # 3MF -> OBJ / GLB / FBX
    ./run_edon.sh package --scan ~/Downloads --out build # workspace + release zip + MANIFEST

All measurement goes through the tested v9.1 code (edon_3d_studio_packager.discover_models,
edon_mesh_convert.convert_3mf). Nothing here types in a count: a model whose triangles cannot be
measured offline (binary FBX today) is reported as unmeasured and the budget is NOT certified.

Fixes over the draft runner pasted on 2026-12-07 (each reproduced in tests/test_runner.py):
  * GLB header: struct.unpack("<4I", data[:16]) read the b"glTF" magic as the version and the
    JSON chunk length as the chunk type, so the JSON branch never ran and every GLB measured
    0 triangles. Measurement now uses the packager's probe_glb (12-byte header, then chunk).
  * Meshy bundles (.fbx/.obj that are really ZIPs) were listed but never unwrapped or measured.
  * `package` passed --input / --source-units / --source-up, which the v9.1 packager does not
    accept (argparse exit 2). 3MF unit and axis come from the file itself; the runner now calls
    build_pack() directly with the packager's real options.
  * The audit's within_budget was True even when most models were unmeasured. It now reports
    `certified` only when every non-3MF model has a measured count.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import edon_3d_studio_packager as pk  # noqa: E402
import edon_mesh_convert as conv  # noqa: E402

RUNNER_VERSION = "9.1.1"


# ---------------------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _fmt(n) -> str:
    return "?" if n is None else f"{n:,}"


# ---------------------------------------------------------------------------- audit
def audit(scan_dirs: list[str], budget: int = pk.STUDIO_TRI_CEILING, convert_3mf: bool = True) -> dict:
    """Measure every model under scan_dirs. 3MF files are parsed (counts are exact)."""
    assets, zip_count, errors = pk.discover_models(scan_dirs)
    for a in assets:
        if a["format"] != "3MF" or not convert_3mf:
            continue
        try:
            mesh = conv.parse_3mf(pk.read_asset_bytes(a), a["label"])
            a.update(vertices=mesh.vertex_count, triangles=mesh.triangle_count, joints=0,
                     animations=0, measured=True, unit=mesh.unit, up_axis=mesh.up_axis)
        except conv.Mesh3MFError as exc:
            errors.append({"path": a["disk_path"], "error": f"Mesh3MFError: {exc}"})
    measured = [a for a in assets if a.get("triangles") is not None]
    unmeasured = [a for a in assets if a.get("triangles") is None]
    total = sum(a["triangles"] for a in measured)
    return {
        "runner": RUNNER_VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scan_dirs": [str(Path(d).expanduser()) for d in scan_dirs],
        "zip_archives_scanned": zip_count,
        "models_found": len(assets),
        "budget": {
            "ceiling": budget,
            "measured_triangles": total,
            "headroom": budget - total,
            "over_ceiling": total > budget,
            "measured_models": len(measured),
            "unmeasured_models": len(unmeasured),
            "certified": bool(assets) and not unmeasured and total <= budget,
        },
        "unmeasured": [{"label": a["label"], "format": a["format"]} for a in unmeasured],
        "models": [{k: v for k, v in a.items() if k != "disk_path"} for a in assets],
        "scan_errors": errors,
    }


def audit_markdown(rep: dict) -> str:
    b = rep["budget"]
    lines = [f"# Edon audit ({rep['generated_utc']})", "",
             f"- Scanned: {', '.join(rep['scan_dirs'])}",
             f"- Zip archives: {rep['zip_archives_scanned']}, models: {rep['models_found']}",
             f"- Measured triangles: **{b['measured_triangles']:,} / {b['ceiling']:,}** "
             f"(headroom {b['headroom']:,})",
             f"- Unmeasured models: {b['unmeasured_models']} — budget certified: **{b['certified']}**",
             "", "| # | Model | Format | Vertices | Triangles | Joints | Anims |",
             "|---:|---|---|---:|---:|---:|---:|"]
    for i, m in enumerate(rep["models"], 1):
        lines.append(f"| {i} | {m['label']} | {m['format']} | {_fmt(m.get('vertices'))} | "
                     f"{_fmt(m.get('triangles'))} | {_fmt(m.get('joints'))} | {_fmt(m.get('animations'))} |")
    if rep["scan_errors"]:
        lines += ["", "## Scan errors", ""] + [f"- `{e['path']}`: {e['error']}" for e in rep["scan_errors"]]
    return "\n".join(lines) + "\n"


def cmd_audit(a: argparse.Namespace) -> int:
    dirs = a.scan or ([a.input_dir] if a.input_dir else None)
    if not dirs:
        print("audit: give --scan DIR (repeatable)", file=sys.stderr)
        return 2
    missing = [d for d in dirs if not Path(d).expanduser().is_dir()]
    if missing:
        print(f"audit: not a folder: {', '.join(missing)}", file=sys.stderr)
        return 1
    rep = audit([str(Path(d).expanduser()) for d in dirs], a.budget)
    out = Path(a.out)
    _write_json(out, rep)
    out.with_suffix(".md").write_text(audit_markdown(rep), encoding="utf-8")
    b = rep["budget"]
    print(f"Audited {rep['models_found']} models in {rep['zip_archives_scanned']} zips -> {out}")
    print(f"Measured triangles {b['measured_triangles']:,} / {b['ceiling']:,}; "
          f"unmeasured {b['unmeasured_models']}; certified {b['certified']}")
    if rep["scan_errors"]:
        print(f"{len(rep['scan_errors'])} scan error(s); see the report")
    return 3 if b["over_ceiling"] else 0


# ---------------------------------------------------------------------------- test
def parse_junit(xml_path: Path) -> dict:
    root = ET.parse(xml_path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    tot = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "time_s": 0.0}
    cases = []
    for s in suites:
        for k in ("tests", "failures", "errors", "skipped"):
            tot[k] += int(s.get(k, 0))
        tot["time_s"] += float(s.get("time", 0.0))
        for c in s.iter("testcase"):
            status = "passed"
            for child in c:
                if child.tag in ("failure", "error"):
                    status = "failed" if child.tag == "failure" else "error"
                elif child.tag == "skipped":
                    status = "skipped"
            cases.append({"name": f"{c.get('classname')}::{c.get('name')}", "status": status})
    tot["passed"] = tot["tests"] - tot["failures"] - tot["errors"] - tot["skipped"]
    tot["time_s"] = round(tot["time_s"], 3)
    return {"totals": tot, "cases": cases}


def cmd_test(a: argparse.Namespace) -> int:
    tests = Path(a.tests_dir)
    if not tests.is_absolute() and not tests.exists():
        tests = HERE / tests
    rdir = Path(a.report_dir)
    rdir.mkdir(parents=True, exist_ok=True)
    junit = rdir / "junit.xml"
    cmd = [sys.executable, "-m", "pytest", str(tests), f"--junitxml={junit}", "-p", "no:cacheprovider"]
    if a.quiet:
        cmd.append("-q")
    proc = subprocess.run(cmd, cwd=str(HERE), text=True, capture_output=True)
    (rdir / "pytest_output.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    print(proc.stdout[-4000:], end="")
    if not junit.exists():
        print(proc.stderr[-2000:], file=sys.stderr)
        return proc.returncode or 1
    res = parse_junit(junit)
    res.update(command=" ".join(cmd[1:]), exit_code=proc.returncode,
               generated_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    _write_json(rdir / "test_summary.json", res)
    t = res["totals"]
    md = [f"# Edon test summary ({res['generated_utc']})", "",
          f"**{t['passed']} passed, {t['failures']} failed, {t['errors']} errors, "
          f"{t['skipped']} skipped** in {t['time_s']} s (exit {proc.returncode})", "",
          "| Test | Status |", "|---|---|"]
    md += [f"| `{c['name']}` | {c['status']} |" for c in res["cases"]]
    (rdir / "test_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Summary -> {rdir / 'test_summary.json'}")
    return proc.returncode


# ---------------------------------------------------------------------------- convert
def cmd_convert(a: argparse.Namespace) -> int:
    src = Path(a.input).expanduser()
    if not src.is_file():
        print(f"convert: no such file: {src}", file=sys.stderr)
        return 1
    name = "".join(ch if ch.isalnum() or ch in "_.-" else "_" for ch in src.stem)
    try:
        res = conv.convert_3mf(src.read_bytes(), name, a.target_height)
    except conv.Mesh3MFError as exc:
        print(f"convert: {exc}", file=sys.stderr)
        return 1
    out = Path(a.out) / name
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.obj").write_text(res["obj"], encoding="utf-8")
    (out / f"{name}.fbx").write_text(res["fbx"], encoding="utf-8")
    (out / f"{name}.glb").write_bytes(res["glb"])
    rep = dict(res["report"], source=str(src))
    _write_json(out / "report.json", rep)
    sx, sy, sz = rep["size_m"]
    print(f"{src.name}: {rep['vertices']:,} v / {rep['triangles']:,} tris, "
          f"{sx} x {sy} x {sz} m (Y-up) -> {out}")
    return 0


# ---------------------------------------------------------------------------- package
def write_manifest(root: Path, out_file: Path) -> list[dict]:
    entries = [{"rel_path": p.relative_to(root).as_posix(), "size": p.stat().st_size, "sha256": sha256_file(p)}
               for p in sorted(root.rglob("*")) if p.is_file() and p != out_file]
    _write_json(out_file, entries)
    return entries


def cmd_package(a: argparse.Namespace) -> int:
    dirs = a.scan or ([a.input_dir] if a.input_dir else None)
    if not dirs:
        print("package: give --scan DIR (repeatable)", file=sys.stderr)
        return 2
    dirs = [str(Path(d).expanduser()) for d in dirs]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res = pk.build_pack(dirs, str(out), include_originals=a.include_originals,
                        target_height_m=a.target_height, timestamp=a.timestamp)
    ws = Path(res["workspace"])
    entries = write_manifest(ws, ws / "MANIFEST.json")
    zip_path = Path(res["zip"])
    release = {"runner": RUNNER_VERSION, "packager": pk.VERSION, "zip": zip_path.name,
               "zip_sha256": sha256_file(zip_path), "zip_bytes": zip_path.stat().st_size,
               "workspace_files": len(entries), "budget": res["manifest"]["budget"],
               "models_found": len(res["assets"]), "originals_packed": res["originals_packed"]}
    _write_json(out / "RELEASE.json", release)
    pk.print_summary(res)
    print(f"Workspace manifest: {ws / 'MANIFEST.json'} ({len(entries)} files)")
    print(f"Release record: {out / 'RELEASE.json'}")
    return 0


# ---------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="edon_studio_runner", description="Edon 3-D Labs & Studio runner")
    p.add_argument("--version", action="version", version=f"%(prog)s {RUNNER_VERSION} (packager {pk.VERSION})")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("test", help="run pytest; write JSON + Markdown summary")
    s.add_argument("--tests-dir", default="tests")
    s.add_argument("--report-dir", default="build/test_report")
    s.add_argument("-q", "--quiet", action="store_true")
    s.set_defaults(func=cmd_test)

    s = sub.add_parser("audit", help="measure models (zips, Meshy bundles, GLB, 3MF) and check the budget")
    s.add_argument("--scan", action="append", help="folder to scan (repeatable)")
    s.add_argument("--input-dir", help="alias for a single --scan")
    s.add_argument("--out", default="build/audit_report.json")
    s.add_argument("--budget", type=int, default=pk.STUDIO_TRI_CEILING)
    s.set_defaults(func=cmd_audit)

    s = sub.add_parser("convert", help="convert one .3mf to .obj / .glb / .fbx (metres, Y-up)")
    s.add_argument("input")
    s.add_argument("--out", default="build/converted")
    s.add_argument("--target-height", type=float, default=None, help="scale to this height in metres")
    s.set_defaults(func=cmd_convert)

    s = sub.add_parser("package", help="build workspace, manifests, HUD and release zip")
    s.add_argument("--scan", action="append", help="folder to scan (repeatable)")
    s.add_argument("--input-dir", help="alias for a single --scan")
    s.add_argument("--out", default="build")
    s.add_argument("--include-originals", action="store_true")
    s.add_argument("--target-height", type=float, default=None)
    s.add_argument("--timestamp", default=None, help=argparse.SUPPRESS)
    s.set_defaults(func=cmd_package)
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())
