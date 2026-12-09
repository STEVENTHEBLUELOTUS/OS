"""Build the salsa teacher with Sigma's ORIGINAL teacher-v2 builder, changing only which clips are held out.

usage: python3 -I build_teacher_split.py TREE GLB CLIPS_RESULTS.json OUT.npz EVIDENCE.json HOLDOUT_CLIP [...]
       python3 -I build_teacher_split.py TREE GLB CLIPS_RESULTS.json OUT.npz EVIDENCE.json --videos VID [VID ...]
           [--exclude CLIP [CLIP ...]]
TREE holds probes/build_mocap_teacher_v2.py (+ build_mocap_teacher.py) and suite/ (read-only). With --videos,
every clip of those source videos (Salsa_<video>_P<n>) is held out. --exclude keeps clips out of every teacher
(neither trained on nor held out). Every other setting is the builder's own. The builder's HOLDOUT list is
replaced, and for --exclude its one inclusion line is extended in memory (the change must match exactly once);
nothing in TREE is written.
"""
import importlib.util
import json
import sys
from pathlib import Path


def video_of(clip):
    """Source video id of a clip named Salsa_<video>_P<n> (video ids may contain underscores)."""
    return clip[len("Salsa_"):clip.rindex("_P")]


def holdout_for_videos(clip_names, videos):
    want = set(videos)
    return sorted(c for c in clip_names if c.startswith("Salsa_") and video_of(c) in want)


def main(argv):
    tree, glb, results, out, evidence = argv[:5]
    rest = argv[5:]
    exclude = []
    if "--exclude" in rest:
        i = rest.index("--exclude")
        rest, exclude = rest[:i], rest[i + 1:]
    if rest and rest[0] == "--videos":
        names = list(json.load(open(results)))
        holdout = holdout_for_videos(names, rest[1:])
    else:
        holdout = rest
    if not holdout:
        raise SystemExit("no held-out clips given")
    if set(holdout) & set(exclude):
        raise SystemExit("a clip cannot be both held out and excluded")
    path = Path(tree) / "probes" / "build_mocap_teacher_v2.py"
    spec = importlib.util.spec_from_file_location("bmt2", path)
    B = importlib.util.module_from_spec(spec)
    if exclude:
        src = path.read_text()
        old = "    included = [c for c in usable if not per_clip[c].get('excluded')]"
        if src.count(old) != 1:
            raise SystemExit("builder inclusion line not found exactly once; refusing to patch")
        src = src.replace(old, old[:-1] + " and c not in EXCLUDE]")
        B.__file__ = str(path)
        B.EXCLUDE = set(exclude)
        exec(compile(src, str(path), "exec"), B.__dict__)
    else:
        spec.loader.exec_module(B)
    B.HOLDOUT = list(holdout)
    print("held out:", ", ".join(holdout), "| excluded:", ", ".join(exclude) or "none", flush=True)
    sys.argv = [spec.origin, "--glb", glb, "--clips-results", results, "--out", out, "--evidence", evidence]
    return B.main()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
