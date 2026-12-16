"""Ship a tool together with every module it imports, and show that it starts on a clean machine (V9.7).

Sigma, 2026-12-14: white_tris.py from the V9.6 council zip stopped with "No module named 'edon_textures'". That zip
carried only the files that were new or changed in V9.6, and white_tris.py also imports edon_textures, edon_fit_rig
and edon_gltf_fix, which are older (finger_donor.py from the same zip stops the same way on edon_fit_rig). A kit is
the import closure of its tools, read from the source (imports inside functions included), packed with each file's
SHA-256 in KIT.json, and checked by starting every tool in an empty directory with `python3 -I`.

  python3 -I edon_studio/edon_kit.py closure TOOL.py [TOOL.py ...]     local files, outside packages, gaps
  python3 -I edon_studio/edon_kit.py pack OUT.zip TOOL.py [...] [--add FILE ...]
  python3 -I edon_studio/edon_kit.py check KIT.zip [--selftest]        hashes, closure, every tool starts alone
  python3 -I edon_studio/edon_kit.py doctor                            inside an extracted kit: Python, numpy,
                                                                       scipy, Pillow, and every module imports
Exit codes: 0 OK, 2 usage, 3 a check failed (or the closure has a gap).

V9.8: an --add file that imports Blender's modules (bpy, bmesh, mathutils) is a Blender script
(acceptance/blender_heat_weights.py): it runs inside Blender (blender -b --python FILE -- ...), so KIT.json lists it
under "blender_scripts", its Blender modules are not outside packages of the kit, and doctor does not import it
(its code runs on import). Its own local imports still go into the kit and are still checked.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import platform
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

KIT_VERSION = "9.10"
HERE = Path(__file__).resolve().parent            # edon_studio/
REPO = HERE.parent
SEARCH = ("", "acceptance", "tests", "fight_lab", "sport_lab")   # under edon_studio/, after the importer's own dir
STDLIB = frozenset(sys.stdlib_module_names) | {"__future__"}
# Outside packages known by name, so a machine without them still classifies them (Blender's run inside Blender only).
KNOWN_EXTERNAL = frozenset({"numpy", "scipy", "PIL", "pytest", "trimesh", "bpy", "bmesh", "mathutils", "bpy_extras"})
BLENDER_MODULES = frozenset({"bpy", "bmesh", "mathutils", "bpy_extras"})   # Blender's Python has these (and numpy)
ZIP_TIME = (2026, 12, 14, 0, 0, 0)               # fixed, so the same files always give the same zip bytes
_LAZY = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.Try) + \
    ((ast.TryStar,) if hasattr(ast, "TryStar") else ())


class KitError(Exception):
    pass


# ---------------------------------------------------------------- closure
def imports_of(path) -> dict:
    """{top-level module name: "top" | "lazy"} for every absolute import in the file. "lazy": inside a function or
    a try block, so that path alone needs it (Pillow for JPEG, scipy for the nearest-surface search)."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    out = {}

    def add(name, lazy):
        if out.get(name) != "top":
            out[name] = "lazy" if lazy else "top"

    def visit(node, lazy):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, ast.Import):
                for a in ch.names:
                    add(a.name.split(".")[0], lazy)
            elif isinstance(ch, ast.ImportFrom):
                if ch.level:
                    raise KitError(f"{path}: relative imports are not supported by the kit")
                if ch.module:
                    add(ch.module.split(".")[0], lazy)
            visit(ch, lazy or isinstance(ch, _LAZY))
    visit(tree, False)
    return out


def _rel(p: Path, root: Path) -> str:
    try:
        return Path(p).resolve().relative_to(root).as_posix()
    except ValueError:
        raise KitError(f"{p} is outside {root}") from None


def _resolve(name: str, importer: Path, root: Path) -> list:
    studio = root / "edon_studio"
    dirs = [importer.parent] + [studio / d if d else studio for d in SEARCH]
    hits = []
    for d in dirs:
        for c in (d / f"{name}.py", d / name / "__init__.py"):
            if c.is_file() and c.resolve() not in hits:
                hits.append(c.resolve())
    return hits


def _installed(name: str) -> bool:
    if name in KNOWN_EXTERNAL:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def closure(entries, root=REPO, declared=None) -> dict:
    """Files (paths under root), outside packages and gaps for the given scripts.

    A name that is neither a file under root (the importer's directory, then edon_studio/ and its tool folders),
    nor the standard library, nor an outside package is a gap ("missing"). With `declared` (a kit's KIT.json), only the
    packages it declares count as outside packages, so a module dropped from a kit is reported, not excused."""
    root = Path(root).resolve()
    todo = [Path(e).resolve() for e in entries]
    for e in todo:
        if not e.is_file():
            raise KitError(f"no such file: {e}")
    files, external, ambiguous, missing, seen = [], {}, {}, {}, set()
    while todo:
        f = todo.pop(0)
        if f in seen:
            continue
        seen.add(f)
        files.append(f)
        for name, how in sorted(imports_of(f).items()):
            hits = _resolve(name, f, root)
            if len(hits) > 1:
                ambiguous[name] = sorted(_rel(h, root) for h in hits)
            if hits:
                for h in hits:
                    todo.extend(sorted(h.parent.rglob("*.py")) if h.name == "__init__.py" else [h])
            elif name in STDLIB:
                continue
            elif (name in declared) if declared is not None else _installed(name):
                external[name] = "top" if "top" in (external.get(name), how) else how
            else:
                missing.setdefault(_rel(f, root), []).append(name)
    return {"files": sorted(_rel(f, root) for f in files), "external": dict(sorted(external.items())),
            "ambiguous": ambiguous, "missing": missing}


# ---------------------------------------------------------------- pack
def _write(z, name: str, data: bytes):
    zi = zipfile.ZipInfo(name, ZIP_TIME)
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o644 << 16
    z.writestr(zi, data)


def is_blender_script(path) -> bool:
    return bool(set(imports_of(path)) & BLENDER_MODULES)


def pack(out_zip, entries, add=()) -> dict:
    """Zip the closure of `entries` (plus edon_kit.py itself, for `doctor` and `check` on the other machine) with
    KIT.json. `add`: extra files under the repo (a .py file brings its own closure; a Blender script's Blender
    modules are left to Blender)."""
    entries = [Path(e).resolve() for e in entries]
    add = [Path(a).resolve() for a in add]
    blender = [a for a in add if a.suffix == ".py" and is_blender_script(a)]
    c = closure(entries + [a for a in add if a.suffix == ".py" and a not in blender] + [Path(__file__).resolve()])
    if c["missing"]:
        raise KitError(f"cannot pack, local modules not found: {c['missing']}")
    files_b = set()
    if blender:
        cb = closure(blender)
        if cb["missing"]:
            raise KitError(f"cannot pack, local modules not found: {cb['missing']}")
        files_b = set(cb["files"])
    paths = sorted(set(c["files"]) | files_b | {_rel(a, REPO) for a in add})
    files = []
    for p in paths:
        b = (REPO / p).read_bytes()
        files.append({"path": p, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()})
    man = {"kit": KIT_VERSION, "entries": [_rel(e, REPO) for e in entries], "external": c["external"],
           "files": files, "packed_with_python": ".".join(platform.python_version_tuple()[:2]),
           "blender_scripts": [_rel(b, REPO) for b in blender],
           "doctor": "python3 -I edon_studio/edon_kit.py doctor",
           "check": "python3 -I edon_studio/edon_kit.py check THIS.zip --selftest"}
    with zipfile.ZipFile(out_zip, "w") as z:
        for f in files:
            _write(z, f["path"], (REPO / f["path"]).read_bytes())
        _write(z, "KIT.json", (json.dumps(man, indent=1, sort_keys=True) + "\n").encode())
    return man


# ---------------------------------------------------------------- extract and check
def _check_name(name: str):
    parts = name.split("/")
    if (not name or name.startswith("/") or "\\" in name or ":" in parts[0]
            or any(p == ".." for p in parts) or any(p == "" for p in parts[:-1])):
        raise KitError(f"unsafe member path: {name!r}")


def safe_extract(zip_path, dest) -> Path:
    """Extract into dest, refusing absolute paths, '..', drive letters, backslashes and symlinks."""
    dest = Path(dest).resolve()
    with zipfile.ZipFile(zip_path) as z:
        infos = z.infolist()
        for i in infos:
            _check_name(i.filename)
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise KitError(f"unsafe member path (symlink): {i.filename!r}")
        for i in infos:
            t = (dest / i.filename).resolve()
            if t != dest and dest not in t.parents:
                raise KitError(f"unsafe member path: {i.filename!r}")
            if i.is_dir():
                t.mkdir(parents=True, exist_ok=True)
                continue
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_bytes(z.read(i))
    return dest


def _import_error(stderr: str):
    for line in reversed(stderr.strip().splitlines()):
        if "ModuleNotFoundError" in line or "ImportError" in line:
            return line.strip()
    return None


def check(zip_path, selftest=False, python=None) -> dict:
    """Extract into an empty directory, compare every file with KIT.json, look for gaps in the closure, then start
    every tool with `python -I` from another empty directory (no arguments: each prints its usage and exits 0 or 2;
    a missing module shows as an ImportError). --selftest also runs edon_studio/kit_selftest.py."""
    python = python or sys.executable
    with tempfile.TemporaryDirectory() as td:
        dest = Path(td) / "kit"
        dest.mkdir()
        safe_extract(zip_path, dest)
        mp = dest / "KIT.json"
        if not mp.is_file():
            raise KitError("KIT.json is missing")
        man = json.loads(mp.read_text())
        listed = {f["path"]: f for f in man.get("files", [])}
        rep = {"kit": man.get("kit"), "files": len(listed), "hash_mismatch": [], "not_in_zip": [], "unlisted": [],
               "missing": {}, "entries": [], "selftest": None}
        for p, f in sorted(listed.items()):
            q = dest / p
            if not q.is_file():
                rep["not_in_zip"].append(p)
                continue
            b = q.read_bytes()
            if len(b) != f["bytes"] or hashlib.sha256(b).hexdigest() != f["sha256"]:
                rep["hash_mismatch"].append(p)
        for q in sorted(dest.rglob("*")):
            r = q.relative_to(dest).as_posix()
            if q.is_file() and r != "KIT.json" and r not in listed:
                rep["unlisted"].append(r)
        blender = set(man.get("blender_scripts", []))
        py = [dest / p for p in listed if p.endswith(".py") and (dest / p).is_file() and p not in blender]
        if py:
            rep["missing"] = closure(py, root=dest, declared=set(man.get("external", {})))["missing"]
        bpy_files = [dest / p for p in sorted(blender) if (dest / p).is_file()]
        if bpy_files:
            rep["missing"].update(closure(bpy_files, root=dest, declared=set(man.get("external", {})) |
                                          BLENDER_MODULES | {"numpy"})["missing"])
        with tempfile.TemporaryDirectory() as work:
            for e in man.get("entries", []):
                r = subprocess.run([python, "-I", str(dest / e)], cwd=work, capture_output=True, text=True,
                                   timeout=300)
                ok = r.returncode in (0, 2) and "Traceback" not in r.stderr
                tail = r.stderr.strip().splitlines()[-1:] if r.stderr.strip() else []
                rep["entries"].append({"entry": e, "ok": ok, "exit": r.returncode,
                                       "error": None if ok else (_import_error(r.stderr) or " ".join(tail))})
            st = dest / "edon_studio" / "kit_selftest.py"
            if selftest and st.is_file():
                r = subprocess.run([python, "-I", str(st)], cwd=work, capture_output=True, text=True, timeout=1800)
                rep["selftest"] = {"ok": r.returncode == 0, "exit": r.returncode,
                                   "output": r.stdout.strip().splitlines()[-12:],
                                   "error": _import_error(r.stderr) or r.stderr.strip().splitlines()[-1:]}
        rep["ok"] = (not (rep["hash_mismatch"] or rep["not_in_zip"] or rep["unlisted"] or rep["missing"])
                     and all(e["ok"] for e in rep["entries"])
                     and (rep["selftest"] is None or rep["selftest"]["ok"]))
        return rep


# ---------------------------------------------------------------- doctor
_PROBE = r"""
import importlib, json, sys
root, mods = sys.argv[1], sys.argv[2:]
sys.path[:0] = [root + "/edon_studio", root + "/edon_studio/acceptance", root + "/edon_studio/tests"]
out = {}
for m in mods:
    try:
        importlib.import_module(m)
        out[m] = None
    except BaseException as e:  # report every failure, keep going
        out[m] = f"{type(e).__name__}: {e}"
print(json.dumps(out))
"""


def _version(name: str):
    try:
        m = __import__(name)
    except Exception:
        return None
    return str(getattr(m, "__version__", "present"))


def doctor(root=None) -> int:
    root = Path(root or HERE.parent).resolve()
    mp = root / "KIT.json"
    man = json.loads(mp.read_text()) if mp.is_file() else None
    print(f"python {platform.python_version()} ({sys.executable}) on {platform.system()} {platform.machine()}")
    ext = man["external"] if man else {"numpy": "top", "scipy": "lazy", "PIL": "lazy"}
    bad = []
    for name, how in sorted(ext.items()):
        v = _version(name)
        if v is None:
            note = "needed" if how == "top" else "needed by some steps only"
            print(f"  {name}: MISSING ({note})")
            if how == "top":
                bad.append(name)
        else:
            print(f"  {name} {v}")
    if man is None:
        print("not inside an extracted kit (no KIT.json next to edon_studio/): modules not checked")
        print("DOCTOR OK" if not bad else f"DOCTOR FAIL: missing {', '.join(bad)}")
        return 0 if not bad else 3
    blender = set(man.get("blender_scripts", []))
    mods = sorted({Path(f["path"]).stem for f in man["files"] if f["path"].endswith(".py") and f["path"] not in blender}
                  - {"kit_selftest"})
    for b in sorted(blender):
        print(f"  {b}: Blender script, not imported here (blender -b --factory-startup --python {b} -- ...)")
    r = subprocess.run([sys.executable, "-I", "-c", _PROBE, str(root), *mods], capture_output=True, text=True,
                       timeout=300)
    try:
        res = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        res = {m: (r.stderr.strip().splitlines() or ["no output"])[-1] for m in mods}
    for m, err in sorted(res.items()):
        if err:
            print(f"  import {m}: {err}")
            bad.append(m)
    print(f"  {sum(1 for e in res.values() if e is None)} of {len(mods)} kit modules import")
    print(f"DOCTOR OK: kit {man.get('kit')}, {len(man['files'])} files" if not bad
          else f"DOCTOR FAIL: {', '.join(bad)}")
    return 0 if not bad else 3


# ---------------------------------------------------------------- command line
def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] not in ("closure", "pack", "check", "doctor"):
        print(__doc__)
        return 2
    cmd, rest = a[0], a[1:]
    try:
        if cmd == "doctor":
            return doctor()
        if not rest:
            print(__doc__)
            return 2
        if cmd == "closure":
            c = closure(rest)
            print(json.dumps(c, indent=1))
            return 3 if c["missing"] else 0
        if cmd == "pack":
            k = rest.index("--add") if "--add" in rest else len(rest)
            man = pack(Path(rest[0]), rest[1:k], [x for x in rest[k + 1:] if x != "--add"])   # --add A --add B
            ext = ", ".join(f"{n} ({h})" for n, h in man["external"].items()) or "none"
            print(f"KIT {rest[0]}: {len(man['files'])} files; tools {', '.join(man['entries'])}; outside packages: {ext}")
            return 0
        rep = check(Path(rest[0]), selftest="--selftest" in rest)
        print(json.dumps(rep, indent=1))
        bad = [e["entry"] for e in rep["entries"] if not e["ok"]]
        print(("KIT CHECK PASS" if rep["ok"] else "KIT CHECK FAIL") +
              f": {rep['files']} files, {len(rep['hash_mismatch'])} changed, gaps {rep['missing'] or 'none'}, "
              f"tools failing to start: {bad or 'none'}" +
              ("" if rep["selftest"] is None else f", selftest {'PASS' if rep['selftest']['ok'] else 'FAIL'}"))
        return 0 if rep["ok"] else 3
    except KitError as e:
        print(f"KIT ERROR: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
