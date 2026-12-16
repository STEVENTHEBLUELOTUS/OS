#!/usr/bin/env python3
"""Edon 3-D Labs & Studio — short-command runner (v9.1.2, stdlib only, Pydroid-safe).

    ./run_edon.sh test                                   # pytest + JSON/Markdown summary
    ./run_edon.sh audit --scan DIR [--scan DIR] [--strict] [--ceiling N]
    ./run_edon.sh reaudit OLD_audit_report.json [--fresh audit_v2.json]
    ./run_edon.sh fbx FILE.fbx [...]                     # offline binary/ASCII FBX counts
    ./run_edon.sh fixture [--out FILE.glb]               # 65-joint UAL65 test rig
    ./run_edon.sh convert model.3mf --target-height 1.75 # 3MF -> OBJ / GLB / FBX
    ./run_edon.sh package --scan DIR --out build         # workspace + release zip + MANIFEST
    ./run_edon.sh textures IN.glb OUT.glb --max-texture 256 [--nearest] [--no-pillow] [--gutter auto|off]

Measurement goes through edon_audit (GLB, glTF, OBJ, 3MF, and FBX via edon_fbx_reader). Totals
are de-duplicated by SHA-256; a model that cannot be measured has triangles=None, never 0; the
budget is certified only when every distinct model is measured and the total fits the ceiling.

History: v9.1.1 (Claude Code) replaced a draft runner whose GLB header parse read the b"glTF"
magic as the version (every GLB measured 0) and whose `package` passed flags the packager does
not accept. v9.1.1-evidence (Ezra) added edon_audit, the FBX reader, reaudit and the fixture.
v9.1.2 merges both: Ezra's commands plus the test summaries, MANIFEST/RELEASE and safe names.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import edon_3d_studio_packager as pk  # noqa: E402
import edon_audit as au  # noqa: E402
import edon_fbx_reader as fbxr  # noqa: E402
import edon_fixtures as fx  # noqa: E402
import edon_mesh_convert as conv  # noqa: E402
import edon_textures as tex  # noqa: E402

RUNNER_VERSION = "9.1.2"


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
def audit(scan_dirs: list[str], ceiling: int = au.STUDIO_TRI_CEILING) -> dict:
    """Measure every model under scan_dirs (key/secret files are never opened)."""
    skipped: list = []
    assets, zips, errors = au.scan_dirs(scan_dirs, skipped, [])
    rep = au.build_audit_report(assets, zips, errors, skipped, ceiling=ceiling)
    rep["runner"] = RUNNER_VERSION
    rep["scan_dirs"] = list(scan_dirs)
    return rep


def audit_markdown(rep: dict) -> str:
    b = rep["budget"]
    lines = [f"# Edon audit ({rep['generated_at_utc']})", "",
             f"- Scanned: {', '.join(rep.get('scan_dirs', []))}",
             f"- Zip archives: {rep['zip_archives_scanned']}; model entries: {rep['model_entries_seen']}; "
             f"distinct (SHA-256): {b['unique_models']}",
             f"- Measured triangles (distinct): **{b['measured_total']:,} / {b['ceiling']:,}**",
             f"- Unmeasured distinct models: {b['unmeasured_assets']}; duplicates removed: {b['duplicate_files']}",
             f"- Key/secret items skipped unopened: {rep['skipped_key_or_secret_items']}",
             f"- **{b['certification_note']}**", "",
             "| # | First seen in | Path | Format | Vertices | Triangles | Joints | Anims | Copies |",
             "|---:|---|---|---|---:|---:|---:|---:|---:|"]
    for i, m in enumerate(rep["models"], 1):
        path = m.get("nested_path") or m["first_seen_path"]
        lines.append(f"| {i} | {m['first_seen_archive']} | {path} | {m['format']} | {_fmt(m.get('vertices'))} | "
                     f"{_fmt(m.get('triangles'))} | {_fmt(m.get('joints'))} | {_fmt(m.get('animations'))} | "
                     f"{m['seen_in_n_places']} |")
    if rep["scan_errors"]:
        lines += ["", "## Scan errors", ""] + [f"- `{e['path']}`: {e['error']}" for e in rep["scan_errors"]]
    return "\n".join(lines) + "\n"


def _scan_args(a) -> list[str] | None:
    dirs = a.scan or ([a.input_dir] if getattr(a, "input_dir", None) else None)
    return [str(Path(d).expanduser()) for d in dirs] if dirs else None


def cmd_audit(a: argparse.Namespace) -> int:
    dirs = _scan_args(a)
    if not dirs:
        print("audit: give --scan DIR (repeatable)", file=sys.stderr)
        return 2
    missing = [d for d in dirs if not Path(d).is_dir()]
    if missing:
        print(f"audit: not a folder: {', '.join(missing)}", file=sys.stderr)
        return 1
    rep = audit(dirs, a.ceiling)
    out = Path(a.out)
    _write_json(out, rep)
    out.with_suffix(".md").write_text(audit_markdown(rep), encoding="utf-8")
    b = rep["budget"]
    print(f"{rep['model_entries_seen']} model entries ({b['unique_models']} distinct) in "
          f"{rep['zip_archives_scanned']} zips | measured {b['measured_total']:,} / {b['ceiling']:,} tris | "
          f"unmeasured {b['unmeasured_assets']} | skipped key files {rep['skipped_key_or_secret_items']} | "
          f"certified {b['certified']} -> {out}")
    print(b["certification_note"])
    if rep["scan_errors"]:
        print(f"{len(rep['scan_errors'])} scan error(s); see the report")
    return 3 if (b["over_ceiling"] or (a.strict and not b["certified"])) else 0


def cmd_reaudit(a: argparse.Namespace) -> int:
    legacy = json.loads(Path(a.legacy).read_text(encoding="utf-8"))
    fresh: dict = {}
    if a.fresh:
        for m in json.loads(Path(a.fresh).read_text(encoding="utf-8"))["models"]:
            if m.get("triangles") is not None:
                for k in (m.get("sha256"), m.get("model_sha256")):
                    if k:
                        fresh.setdefault(k, {"triangles": m["triangles"], "vertices": m.get("vertices")})
    rep = au.reaudit_legacy_report(legacy, fresh, ceiling=a.ceiling)
    _write_json(Path(a.out), rep)
    b = rep["budget"]
    print(f"{b['unique_models']} distinct models | measured {b['measured_total']:,} | unmeasured "
          f"{b['unmeasured_assets']} | duplicates removed {b['duplicate_files']} -> {a.out}")
    print(b["certification_note"])
    return 0


# ---------------------------------------------------------------------------- fbx / fixture
def cmd_fbx(a: argparse.Namespace) -> int:
    rc = 0
    for f in a.files:
        try:
            print(f, json.dumps(fbxr.measure_fbx(Path(f).read_bytes())))
        except (fbxr.FBXError, OSError) as exc:
            print(f, json.dumps({"measured": False, "error": str(exc)}))
            rc = 2
    return rc


def cmd_fixture(a: argparse.Namespace) -> int:
    data = fx.ual65_skinned_fixture_glb()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    print(f"{out}: {len(data):,} bytes, 65-joint UAL65 skin, no animation")
    return 0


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
    dirs = _scan_args(a)
    if not dirs:
        print("package: give --scan DIR (repeatable)", file=sys.stderr)
        return 2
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


def cmd_textures(a: argparse.Namespace) -> int:
    """Cap embedded textures (PS2 look). Exit 3 when an over-cap image could not be resized."""
    return tex.run(a.input, a.output, a.max_texture, a.nearest, a.no_pillow, a.report, a.gutter)


# ---------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="edon_studio_runner", description="Edon 3-D Labs & Studio runner")
    p.add_argument("--version", action="version", version=f"%(prog)s {RUNNER_VERSION} (packager {pk.VERSION})")
    sub = p.add_subparsers(dest="command", required=True)
    ceiling_help = f"triangle ceiling (default {au.STUDIO_TRI_CEILING:,}; env EDON_TRI_CEILING)"

    s = sub.add_parser("test", help="run pytest; write JSON + Markdown summary")
    s.add_argument("--tests-dir", default="tests")
    s.add_argument("--report-dir", default="build/test_report")
    s.add_argument("-q", "--quiet", action="store_true")
    s.set_defaults(func=cmd_test)

    s = sub.add_parser("audit", help="measure models, de-duplicate, check the budget")
    s.add_argument("--scan", action="append", help="folder to scan (repeatable)")
    s.add_argument("--input-dir", help="alias for a single --scan")
    s.add_argument("--out", default="build/audit_report_v2.json")
    s.add_argument("--ceiling", "--budget", dest="ceiling", type=int, default=au.STUDIO_TRI_CEILING, help=ceiling_help)
    s.add_argument("--strict", action="store_true", help="exit 3 unless the budget is certified")
    s.set_defaults(func=cmd_audit)

    s = sub.add_parser("reaudit", help="recompute an old v1 audit_report.json (dedupe, FBX=unmeasured)")
    s.add_argument("legacy")
    s.add_argument("--fresh", default=None, help="a v2 audit whose measurements override the old rows")
    s.add_argument("--out", default="build/audit_report_v2_from_legacy.json")
    s.add_argument("--ceiling", type=int, default=au.STUDIO_TRI_CEILING, help=ceiling_help)
    s.set_defaults(func=cmd_reaudit)

    s = sub.add_parser("fbx", help="measure FBX files offline (binary, ASCII, Meshy ZIP bundles)")
    s.add_argument("files", nargs="+")
    s.set_defaults(func=cmd_fbx)

    s = sub.add_parser("fixture", help="write the 65-joint UAL65 skinned test fixture GLB")
    s.add_argument("--out", default="build/edon_ual65_skinned_fixture.glb")
    s.set_defaults(func=cmd_fixture)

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

    s = sub.add_parser("textures", help="cap GLB textures (box filter, PNG out); JPEG needs Pillow")
    s.add_argument("input")
    s.add_argument("output")
    s.add_argument("--max-texture", type=int, required=True, help="longer side in pixels (256 or 512)")
    s.add_argument("--nearest", action="store_true", help="also set samplers to NEAREST (9728/9984)")
    s.add_argument("--no-pillow", action="store_true", help="stdlib only; JPEG is reported, not resized")
    s.add_argument("--report", default=None, help="JSON report (default OUTPUT.textures.json)")
    s.add_argument("--gutter", choices=tex.GUTTER_MODES, default="auto",
                   help="auto (default, V9.9): fill the UV gutter from the islands before the filter; off: V9.5")
    s.set_defaults(func=cmd_textures)
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())
