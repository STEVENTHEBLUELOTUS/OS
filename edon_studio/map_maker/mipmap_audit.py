"""Mipmap audit for a Godot project's texture imports (Sigma's rule: "verify mipmaps on every texture import
(default-false trap)": Godot imports a texture without mipmaps unless its .import says mipmaps/generate=true).

    python3 -I edon_studio/map_maker/mipmap_audit.py PROJECT [--skip DIR ...] [--json REPORT.json]
    python3 -I edon_studio/map_maker/mipmap_audit.py PROJECT --fix-copy OUT [--skip DIR ...] [--json REPORT.json]

The audit reads every *.import with importer="texture" under PROJECT (not .godot/, nor a folder given with --skip,
such as renders/ when the project keeps its own screenshots there) and lists those that do not generate mipmaps.
Exit 0 when every texture import does, 3 otherwise; skipped imports are counted in the report.

--fix-copy writes a copy of PROJECT to OUT (a new or empty folder; .godot/, the import cache, is left out so Godot
imports afresh) in which those imports say mipmaps/generate=true. Nothing else changes: every other file is copied
byte for byte, and in each fixed import only that one line differs (checked by undoing it). The original project is
not touched (mastered systems protected: the fix is a versioned candidate; roll back by using the original).
Exit 0 when the copy was written (the report lists every changed file with its SHA-256 before and after), 3 when it
was refused.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

GEN_TRUE = "mipmaps/generate=true"
GEN_LINE = re.compile(r"^mipmaps/generate=(true|false)$", re.M)


class AuditRefused(ValueError):
    pass


def texture_imports(project: Path, skip=()):
    for p in sorted(Path(project).rglob("*.import")):
        rel = p.relative_to(project)
        if rel.parts and (rel.parts[0] == ".godot" or any(rel.parts[:len(Path(s).parts)] == Path(s).parts for s in skip)):
            continue
        text = p.read_text(encoding="utf-8")
        if re.search(r'^importer="texture"$', text, re.M):
            yield rel, text


def audit(project: Path, skip=()) -> dict:
    project = Path(project)
    if not project.is_dir():
        raise AuditRefused(f"{project} is not a folder")
    rows = []
    skipped = sum(1 for _ in texture_imports(project)) - sum(1 for _ in texture_imports(project, skip))
    for rel, text in texture_imports(project, skip):
        m = GEN_LINE.search(text)
        rows.append({"import": str(rel), "mipmaps": m.group(1) if m else "missing"})
    bad = [r for r in rows if r["mipmaps"] != "true"]
    return {"format": "edon-mipmap-audit/1", "project": str(project), "texture_imports": len(rows),
            "with_mipmaps": len(rows) - len(bad), "without_mipmaps": [r["import"] for r in bad],
            "skipped": {"folders": list(skip), "texture_imports": skipped}, "pass": bool(rows) and not bad}


def fix_text(text: str) -> str:
    """The import with mipmaps/generate=true; refuse if anything else would change."""
    m = GEN_LINE.search(text)
    if m:
        out = text[:m.start()] + GEN_TRUE + text[m.end():]
        back = out[:m.start()] + m.group(0) + out[m.start() + len(GEN_TRUE):]
    else:
        if "\n[params]\n" not in text:
            raise AuditRefused("an import without a [params] section")
        out = text.replace("\n[params]\n", "\n[params]\n\n" + GEN_TRUE + "\n", 1)
        back = out.replace("\n[params]\n\n" + GEN_TRUE + "\n", "\n[params]\n", 1)
    if back != text:
        raise AuditRefused("the mipmap fix would change more than its line")
    return out


def fix_copy(project: Path, out: Path, skip=()) -> dict:
    project, out = Path(project), Path(out)
    rep = audit(project, skip)
    if out.exists() and any(out.iterdir()):
        raise AuditRefused(f"{out} exists and is not empty")
    if out.resolve().is_relative_to(project.resolve()):
        raise AuditRefused("the copy must be outside the project")
    fix = set(rep["without_mipmaps"])
    changed = []
    out.mkdir(parents=True, exist_ok=True)
    for p in sorted(project.rglob("*")):
        rel = p.relative_to(project)
        if rel.parts[0] == ".godot" or p.is_dir():
            continue
        if p.is_symlink():
            raise AuditRefused(f"{rel} is a link")
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if str(rel) in fix:
            before = p.read_bytes()
            after = fix_text(before.decode("utf-8")).encode("utf-8")
            dest.write_bytes(after)
            changed.append({"import": str(rel), "sha256_before": hashlib.sha256(before).hexdigest(),
                            "sha256_after": hashlib.sha256(after).hexdigest()})
        else:
            shutil.copyfile(p, dest)
    after = audit(out, skip)
    if not after["pass"]:
        raise AuditRefused(f"the copy still has imports without mipmaps: {after['without_mipmaps'][:5]}")
    return {**rep, "fixed_copy": str(out), "changed": changed, "copy_audit_pass": after["pass"]}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    opts, skip = {}, []
    while "--skip" in a:
        i = a.index("--skip")
        if i + 1 >= len(a):
            print(__doc__)
            return 2
        skip.append(a[i + 1].rstrip("/"))
        del a[i:i + 2]
    for k in ("--fix-copy", "--json"):
        if k in a:
            i = a.index(k)
            if i + 1 >= len(a):
                print(__doc__)
                return 2
            opts[k] = a[i + 1]
            del a[i:i + 2]
    if len(a) != 1 or a[0].startswith("--"):
        print(__doc__)
        return 2
    try:
        rep = fix_copy(Path(a[0]), Path(opts["--fix-copy"]), skip) if "--fix-copy" in opts else audit(Path(a[0]), skip)
    except AuditRefused as e:
        print(f"MIPMAP AUDIT REFUSED: {e}")
        return 3
    if "--json" in opts:
        Path(opts["--json"]).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(f"MIPMAP AUDIT {'PASS' if rep['pass'] else 'FAIL'}: {rep['with_mipmaps']} of {rep['texture_imports']} texture "
          f"imports generate mipmaps" + (f" ({rep['skipped']['texture_imports']} skipped in {', '.join(skip)})" if skip else "")
          + (f"; without: {', '.join(rep['without_mipmaps'][:6])}"
                                         + (" ..." if len(rep["without_mipmaps"]) > 6 else "") if rep["without_mipmaps"] else ""))
    if "--fix-copy" in opts:
        print(f"MIPMAP FIX COPY {opts['--fix-copy']}: {len(rep['changed'])} imports set to mipmaps/generate=true, "
              f"every other byte copied; copy audit {'PASS' if rep['copy_audit_pass'] else 'FAIL'}")
        return 0
    return 0 if rep["pass"] else 3


if __name__ == "__main__":
    sys.exit(main())
