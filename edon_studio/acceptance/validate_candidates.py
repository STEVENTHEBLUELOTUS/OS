"""Run the independent validators on candidate files and write one JSON report.

Usage (from edon_studio/, after `cd tools/node && npm install`):
    python3 acceptance/validate_candidates.py build/acceptance/validators.json FILE [FILE ...]

GLB/GLTF files go through the Khronos glTF validator (tools/node/validate.mjs).
FBX files go through the three.js FBXLoader probe (tools/node/fbx_probe.mjs).
A file passes only if Khronos reports zero errors and zero warnings for GLB/GLTF, and the
FBX probe returns a result without an error. Exit code 1 if anything fails.
"""

import json
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NODE_DIR = os.path.normpath(os.path.join(HERE, "..", "tools", "node"))
GLTF_RE = re.compile(r"^(?P<name>.+?) errors (?P<e>\d+) warnings (?P<w>\d+)\s*$", re.M)


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=900)


def check_gltf(path):
    proc = _run(["node", os.path.join(NODE_DIR, "validate.mjs"), path])
    m = GLTF_RE.search(proc.stdout)
    rec = {"path": path, "validator": "khronos-gltf", "exit_code": proc.returncode,
           "errors": None, "warnings": None, "messages": [line.strip() for line in proc.stdout.splitlines()
                                                        if line.strip().startswith(("E ", "W "))]}
    if m:
        rec["errors"] = int(m.group("e"))
        rec["warnings"] = int(m.group("w"))
    rec["passed"] = proc.returncode == 0 and rec["errors"] == 0 and rec["warnings"] == 0
    if not m:
        rec["detail"] = (proc.stderr or proc.stdout).strip()[-400:]
    return rec


def check_fbx(path):
    proc = _run(["node", os.path.join(NODE_DIR, "fbx_probe.mjs"), path])
    rec = {"path": path, "validator": "threejs-fbxloader", "exit_code": proc.returncode}
    try:
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        result = data.get(os.path.basename(path))
        if not isinstance(result, dict) or not result:
            result = {"error": "missing or empty file-specific FBX result"}
    except (ValueError, IndexError, AttributeError, TypeError):
        result = {"error": (proc.stderr or proc.stdout).strip()[-400:] or "no output"}
    rec["result"] = result
    rec["passed"] = proc.returncode == 0 and "error" not in result
    return rec


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    out, files = argv[0], argv[1:]
    report = {"schema": "edon.acceptance.validators.1", "files": [], "all_passed": True}
    for f in files:
        ext = os.path.splitext(f)[1].lower()
        try:
            if ext in (".glb", ".gltf"):
                rec = check_gltf(f)
            elif ext == ".fbx":
                rec = check_fbx(f)
            else:
                rec = {"path": f, "validator": None, "passed": False, "detail": "no validator for " + ext}
        except (OSError, subprocess.TimeoutExpired) as exc:
            rec = {"path": f, "passed": False, "detail": str(exc), "status": "BLOCKED_OR_TIMEOUT"}
        if os.path.isfile(f):
            with open(f, "rb") as fh:
                rec["sha256"] = hashlib.file_digest(fh, "sha256").hexdigest()
        else:
            rec["passed"] = False
        rec["command"] = ["node", os.path.join(NODE_DIR, "validate.mjs" if ext in (".glb", ".gltf") else "fbx_probe.mjs"), f] if ext in (".glb", ".gltf", ".fbx") else None
        report["files"].append(rec)
        report["all_passed"] = report["all_passed"] and rec["passed"]
        print("%s %s" % ("PASS" if rec["passed"] else "FAIL", os.path.basename(f)))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
