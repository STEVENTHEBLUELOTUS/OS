#!/usr/bin/env python3
"""What a build of the island is made of, so another machine can make it again and prove that it did (V9.14, loop 4).

  python3 map_maker/island_manifest.py write OUT MANIFEST.json --terrain TER [--input NAME=PATH]... [--omit NAME=REASON]...
  python3 map_maker/island_manifest.py check OUT MANIFEST.json [--terrain TER] [--input NAME=PATH]...

OUT is a folder island_world.py build made. write lists every file of its project and of the terrain folder with size and
SHA-256, the inputs (a folder is one hash over its files' names and hashes), the commit and the tools' versions; no path of
this machine goes in. check reads the same files here and names each one that is missing, extra or different, and each
thing on the list it was not given to look at.
Not compared, because two good builds differ in them: Godot's import cache (.godot), the random ids it writes (*.uid, and the
uid line of an *.import, whose other lines count) and PROVENANCE.json (it holds the paths it was built from).
Exit codes: 0 all of it is the same, 2 usage, 3 something differs, 4 nothing differs but not everything was looked at."""
import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
FORMAT = "edon-island-manifest/1"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def measured(p: Path) -> list:
    """[bytes, SHA-256] of a file; of an import's settings without the id Godot makes up for them anew in every project."""
    if p.suffix != ".import":
        return [p.stat().st_size, sha256(p)]
    b = re.sub(rb'(?m)^uid="uid://[^"]*"\r?\n', b"", p.read_bytes())
    return [len(b), hashlib.sha256(b).hexdigest()]


def compared(rel: Path) -> bool:
    return ".godot" not in rel.parts and rel.suffix != ".uid" and rel.name != "PROVENANCE.json" and "__pycache__" not in rel.parts


def listing(folder: Path) -> dict:
    """{path in the folder: [bytes, SHA-256]} of every file that two good builds have in common."""
    folder = Path(folder)
    names = sorted(p.relative_to(folder) for p in folder.rglob("*") if p.is_file())
    names = [n for n in names if compared(n)]
    with ThreadPoolExecutor(4) as ex:
        return {n.as_posix(): m for n, m in zip(names, ex.map(lambda n: measured(folder / n), names))}


def thing(p: Path) -> dict:
    """An input: a file by its hash, a folder by one hash over its files' names and hashes."""
    p = Path(p)
    if p.is_file():
        return {"bytes": p.stat().st_size, "sha256": sha256(p)}
    if not p.is_dir():
        raise ValueError(f"no such input: {p.name}")
    files = listing(p)
    return {"files": len(files), "bytes": sum(b for b, _ in files.values()),
            "sha256": hashlib.sha256("".join(f"{h}  {n}\n" for n, (_, h) in files.items()).encode()).hexdigest()}


def commit() -> dict:
    def git(*a):
        r = subprocess.run(["git", "-C", str(HERE), *a], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    return {"commit": git("rev-parse", "HEAD"), "map_maker_changed_since": bool(git("status", "--porcelain", "--", str(HERE)))}


def versions(godot: str = "") -> dict:
    got = {"python": platform.python_version()}
    for m in ("numpy", "scipy", "PIL"):
        try:
            got[m] = __import__(m).__version__
        except ImportError:
            got[m] = None
    if godot and Path(godot).is_file():
        got["godot"] = subprocess.run([godot, "--version"], capture_output=True, text=True).stdout.strip()
        got["godot_sha256"] = sha256(Path(godot))
    return got


def pairs(items) -> dict:
    out = {}
    for s in items or ():
        name, eq, value = s.partition("=")
        if not eq or not name or not value:
            raise ValueError(f"expected NAME=VALUE, got {s!r}")
        out[name] = value
    return out


def write(out: Path, terrain=None, inputs=None, omit=None, godot: str = "") -> dict:
    return {"format": FORMAT, "code": commit(), "tools": versions(godot), "inputs": {n: thing(Path(p)) for n, p in (inputs or {}).items()},
            "not_in_the_repository": dict(omit or {}), "project": listing(Path(out) / "project"),
            **({"terrain": listing(Path(terrain))} if terrain else {})}


def check(man: dict, out: Path, terrain=None, inputs=None) -> tuple:
    """(every difference, as [where, file, what]; what is on the list but was not given)."""
    if man.get("format") != FORMAT:
        raise ValueError("not a manifest of the island")
    bad = []
    for where, folder in (("project", Path(out) / "project"), ("terrain", terrain)):
        if folder is None or where not in man:
            continue
        have, want = listing(Path(folder)), man[where]
        bad += [[where, n, "missing" if n not in have else "extra" if n not in want else "different"]
                for n in sorted(set(have) | set(want)) if have.get(n) != want.get(n)]
    for n, p in (inputs or {}).items():
        want = man["inputs"].get(n)
        if want is None or thing(Path(p)) != want:
            bad.append(["input", n, "not in the manifest" if want is None else "different"])
    return bad, (["terrain"] if terrain is None and "terrain" in man else []) + [f"input {n}" for n in man["inputs"] if n not in (inputs or {})]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("write", "check"):
        p = sub.add_parser(n)
        p.add_argument("out", type=Path)
        p.add_argument("manifest", type=Path)
        p.add_argument("--terrain", type=Path)
        p.add_argument("--input", action="append", metavar="NAME=PATH")
        if n == "write":
            p.add_argument("--omit", action="append", metavar="NAME=REASON")
            p.add_argument("--godot", default=os.environ.get("EDON_GODOT", ""))
    a = ap.parse_args(argv)
    try:
        if not (a.out / "project").is_dir():
            raise ValueError(f"{a.out}: no project folder in it")
        if a.cmd == "write":
            m = write(a.out, a.terrain, pairs(a.input), pairs(a.omit), a.godot)
            a.manifest.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
            print("ISLAND_MANIFEST", json.dumps({k: len(m.get(k, {})) for k in ("inputs", "project", "terrain")}), m["code"]["commit"])
            return 0
        man = json.loads(a.manifest.read_text())
        bad, unseen = check(man, a.out, a.terrain, pairs(a.input))
        for b in bad:
            print(" ", *b)
        for u in unseen:
            print("  not looked at:", u)
        n = len(man["project"]) + (len(man.get("terrain", {})) if a.terrain else 0) + len(man["inputs"]) - sum(u != "terrain" for u in unseen)
        print(f"ISLAND_MANIFEST {'DIFFERENT' if bad else 'NOT ALL LOOKED AT' if unseen else 'SAME'}: {n} looked at, {len(bad)} differ")
        return 3 if bad else 4 if unseen else 0
    except (ValueError, OSError) as e:
        print("ISLAND_MANIFEST", e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
