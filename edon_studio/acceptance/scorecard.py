"""Render scorecard for one character build: the standard tile set, labelled, with the file's measured header.

usage: python3 -I acceptance/scorecard.py CHARACTER.glb OUT.jpg [--size 360] [--clips Walk_Loop,Dance_Loop,Punch_Cross]
       [--note "text"]

Runs acceptance/blender_scorecard.py (bind front / quarter / side, face close-up, clips at mid-range), then lays the
tiles out in one row with labels and a header measured from the GLB itself: name, SHA-256 prefix, triangles,
vertices, joints, clips. It is evidence for Steven's visual grade (Tier 2), not an automated pass.
"""
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent


def measure(path):
    b = Path(path).read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    g = json.loads(b[20:20 + n])
    prims = [p for m in g.get("meshes", []) for p in m["primitives"]]
    return {"sha256": hashlib.sha256(b).hexdigest(),
            "triangles": sum(g["accessors"][p["indices"]]["count"] // 3 for p in prims if "indices" in p),
            "vertices": sum(g["accessors"][p["attributes"]["POSITION"]]["count"] for p in prims),
            "joints": len(g["skins"][0]["joints"]) if g.get("skins") else 0,
            "clips": len(g.get("animations", []))}


def compose(tile_dir, manifest, header, out, size):
    tiles = manifest["tiles"]
    H, L = 30, 18
    sheet = Image.new("RGB", (size * max(1, len(tiles)), size + H + L), "white")
    d = ImageDraw.Draw(sheet)
    d.text((6, 8), header, fill=(0, 0, 0))
    for i, t in enumerate(tiles):
        im = Image.open(Path(tile_dir) / t["file"]).convert("RGB").resize((size, size))
        sheet.paste(im, (i * size, H + L))
        d.text((i * size + 6, H + 2), t["label"], fill=(40, 40, 40))
    sheet.save(out, quality=88)
    return sheet.size


def main(argv):
    src, out = argv[0], argv[1]
    opts = argv[2:]
    size = int(opts[opts.index("--size") + 1]) if "--size" in opts else 360
    note = opts[opts.index("--note") + 1] if "--note" in opts else ""
    extra = ["--size", str(size)] + (["--clips", opts[opts.index("--clips") + 1]] if "--clips" in opts else [])
    m = measure(src)
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run(["blender", "-b", "--factory-startup", "--python", str(HERE / "blender_scorecard.py"), "--",
                            src, td] + extra, capture_output=True, text=True, timeout=3600)
        man = Path(td) / "manifest.json"
        if r.returncode or not man.exists():
            print(r.stdout[-2000:], r.stderr[-2000:])
            return 1
        manifest = json.loads(man.read_text())
        header = (f"{Path(src).name}  sha256 {m['sha256'][:12]}  {m['triangles']:,} tris  {m['vertices']:,} verts  "
                  f"{m['joints']} joints  {m['clips']} clips" + (f"  |  {note}" if note else "") +
                  (f"  |  missing clips: {', '.join(manifest['missing_clips'])}" if manifest["missing_clips"] else ""))
        dims = compose(td, manifest, header, out, size)
    print(json.dumps({"out": out, "size": dims, **m, "missing_clips": manifest["missing_clips"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
