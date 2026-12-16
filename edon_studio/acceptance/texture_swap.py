"""Put a donor GLB's textures on a target GLB that shares its UV layout (V9.9): a master's full-resolution texture
on its 4,300 game build.

V9.6 lane 2 asked for this to tell the mesh from the texture: count big3's white triangles on the 4,300 build, then
again with the master's texture on the same mesh (acceptance/white_tris.py). V9.9: the swapped build is also what
the texture cap needs to run again with gutter dilation. The delivered builds are already capped, so capping them
again filters nothing. With this tool the whole check runs on delivered files, without Blender:

  python3 -I edon_studio/acceptance/texture_swap.py MASTER.glb BUILD.glb BUILD_master_tex.glb
  python3 -I edon_studio/edon_textures.py BUILD_master_tex.glb plain.glb --max-texture 512 --nearest --gutter off
  python3 -I edon_studio/edon_textures.py BUILD_master_tex.glb dilated.glb --max-texture 512 --nearest
  python3 -I edon_studio/acceptance/white_tris.py FILE.glb --json FILE.json       (each of the four files)

Usage:
  python3 -I edon_studio/acceptance/texture_swap.py DONOR.glb TARGET.glb OUT.glb [--json REPORT.json]
                                                    [--map TARGET_IMAGE:DONOR_IMAGE ...]

Pairing: each target image takes the donor image that the same material slot samples (material index and slot,
such as baseColorTexture). A slot that only one donor image fills also pairs across a different material index.
--map pairs by image index instead (repeatable). A target image that nothing pairs is left as it is and listed.
Refused, nothing written (exit 3):
- no image pairs;
- two donor images for one target image;
- a different aspect ratio (a capped texture keeps its master's; another one is another atlas);
- image bytes outside the GLB, or a size not readable from the header.
Only the paired images' bytes and mimeType change. Every other bufferView keeps its bytes (the report re-reads the
output to check), and materials, samplers and UVs stay. Exit 0 written, 2 usage, 3 refused.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python3 -I does not add the script's folder
import edon_gltf_fix as gf  # noqa: E402
import edon_textures as tx  # noqa: E402

ASPECT_TOL = 0.01          # relative: a cap rounds the shorter side, so 2000 x 1333 -> 512 x 341 is 0.07% off


class SwapRefused(Exception):
    pass


def _slots(gltf):
    """{(material index, slot): image index} for every texture reference."""
    texs, out = gltf.get("textures", []), {}
    for mi, mat in enumerate(gltf.get("materials", [])):
        for slot, info in tx._texture_refs(mat):
            t = texs[info["index"]] if info["index"] < len(texs) else {}
            if "source" in t:
                out[(mi, slot)] = t["source"]
    return out


def _image_bytes(gltf, blob, i):
    img = gltf["images"][i]
    if "bufferView" in img:
        v = gltf["bufferViews"][img["bufferView"]]
        bufs = gltf.get("buffers", [])
        if v.get("buffer", 0) != 0 or blob is None or not bufs or "uri" in bufs[0]:
            raise SwapRefused(f"image {i}: bytes are in an external buffer")
        off = v.get("byteOffset", 0)
        return bytes(blob[off:off + v["byteLength"]])
    uri = str(img.get("uri", ""))
    head, _, b64 = uri.partition(",")
    if head.startswith("data:") and head.endswith(";base64"):
        return base64.b64decode(b64)
    raise SwapRefused(f"image {i}: bytes are not inside the GLB ({uri[:60] or 'no uri'})")


def _info(data, i, who):
    kind = tx._sniff(data)
    size = tx._image_size(data, kind)
    if not size:
        raise SwapRefused(f"{who} image {i}: size not readable from the header ({kind})")
    return kind, size


def pair_images(donor, target, mapping=None):
    """[(target image, donor image, how)] and the unpaired target images."""
    n_t, n_d = len(target.get("images", [])), len(donor.get("images", []))
    if mapping:
        pairs = []
        for t, d in mapping:
            if not (0 <= t < n_t and 0 <= d < n_d):
                raise SwapRefused(f"--map {t}:{d}: the target has {n_t} images, the donor {n_d}")
            if t in {p[0] for p in pairs}:
                raise SwapRefused(f"--map pairs target image {t} twice")
            pairs.append((t, d, "map"))
        return pairs, sorted(set(range(n_t)) - {t for t, _, _ in pairs})
    ds, ts = _slots(donor), _slots(target)
    by_slot = {}
    for (mi, slot), d in ds.items():
        by_slot.setdefault(slot, set()).add(d)
    found = {}
    for key, t in ts.items():
        d = ds.get(key)
        how = "material slot"
        if d is None and len(by_slot.get(key[1], ())) == 1:
            d, how = next(iter(by_slot[key[1]])), "slot"
        if d is None:
            continue
        found.setdefault(t, {}).setdefault(d, set()).add(how)
    pairs = []
    for t, ds_for_t in sorted(found.items()):
        if len(ds_for_t) > 1:
            raise SwapRefused(f"target image {t} pairs with donor images {sorted(ds_for_t)}: use --map")
        d, hows = next(iter(ds_for_t.items()))
        pairs.append((t, d, "material slot" if "material slot" in hows else "slot"))
    return pairs, sorted(set(range(n_t)) - {t for t, _, _ in pairs})


def swap(donor_raw: bytes, target_raw: bytes, mapping=None):
    """(new GLB bytes, report). Raises SwapRefused."""
    donor, dblob = gf.read_glb(donor_raw)
    target, tblob = gf.read_glb(target_raw)
    pairs, unpaired = pair_images(donor, target, mapping)
    if not pairs:
        raise SwapRefused("no target image pairs with a donor image (materials differ): use --map T:D")
    views = target.get("bufferViews", [])
    new_view_bytes, rows, view_owner = {}, [], {}
    for t, d, how in pairs:
        dbytes = _image_bytes(donor, dblob, d)
        tbytes = _image_bytes(target, tblob, t)
        dkind, (dw, dh) = _info(dbytes, d, "donor")
        tkind, (tw, th) = _info(tbytes, t, "target")
        if abs(dw / dh - tw / th) > ASPECT_TOL * (dw / dh):
            raise SwapRefused(f"target image {t} is {tw} x {th}, donor image {d} is {dw} x {dh}: another aspect "
                              "ratio is another atlas")
        img = target["images"][t]
        if "bufferView" in img:
            vi = img["bufferView"]
            if vi in view_owner and view_owner[vi] != d:
                raise SwapRefused(f"target images share bufferView {vi} but pair with different donor images")
            view_owner[vi] = d
            new_view_bytes[vi] = dbytes
        else:
            img["uri"] = f"data:{dkind};base64," + base64.b64encode(dbytes).decode()
        if dkind != "unknown":
            img["mimeType"] = dkind
        rows.append({"target_image": t, "donor_image": d, "paired_by": how,
                     "target": {"size": [tw, th], "mime": tkind, "bytes": len(tbytes),
                                "sha256": hashlib.sha256(tbytes).hexdigest()},
                     "donor": {"size": [dw, dh], "mime": dkind, "bytes": len(dbytes),
                               "sha256": hashlib.sha256(dbytes).hexdigest()},
                     "donor_larger": dw * dh > tw * th})
    blob = tx.relay_bin(target, tblob, new_view_bytes, 0) if new_view_bytes else tblob
    out = gf.write_glb(target, blob)
    # check: every view that is not a swapped image keeps its bytes
    old, oblob = gf.read_glb(target_raw)
    new, nblob = gf.read_glb(out)
    same = all(bytes(oblob[o.get("byteOffset", 0):o.get("byteOffset", 0) + o["byteLength"]]) ==
               bytes(nblob[n.get("byteOffset", 0):n.get("byteOffset", 0) + n["byteLength"]])
               for vi, (o, n) in enumerate(zip(old.get("bufferViews", []), new.get("bufferViews", [])))
               if vi not in new_view_bytes and o.get("buffer", 0) == 0)
    report = {"pairs": rows, "unpaired_target_images": unpaired, "views_changed": sorted(new_view_bytes),
              "other_views_byte_identical": same, "bytes_before": len(target_raw), "bytes_after": len(out)}
    if not same:                                    # never write a file whose geometry moved
        raise SwapRefused("internal check failed: a view that is not a swapped image changed")
    return out, report


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in ("--json", "--map"))]
    if len(pos) != 3:
        print(__doc__)
        return 2
    mapping = []
    for i, x in enumerate(a):
        if x == "--map":
            try:
                t, d = a[i + 1].split(":")
                mapping.append((int(t), int(d)))
            except (IndexError, ValueError):
                print("--map takes TARGET_IMAGE:DONOR_IMAGE, e.g. --map 0:0")
                return 2
    donor, target, out = (Path(p) for p in pos)
    try:
        raw, rep = swap(donor.read_bytes(), target.read_bytes(), mapping or None)
    except (SwapRefused, ValueError) as e:
        print(f"TEXTURE_SWAP REFUSED: {e}")
        return 3
    out.write_bytes(raw)
    rep.update(donor=donor.name, target=target.name, output=out.name)
    if "--json" in a:
        Path(a[a.index("--json") + 1]).write_text(json.dumps(rep, indent=1))
    for r in rep["pairs"]:
        print(f"TEXTURE_SWAP image {r['target_image']} ({r['target']['size'][0]} x {r['target']['size'][1]}) <- donor "
              f"image {r['donor_image']} ({r['donor']['size'][0]} x {r['donor']['size'][1]}), by {r['paired_by']}")
    print(f"TEXTURE_SWAP {out.name}: {len(rep['pairs'])} image(s) swapped, unpaired {rep['unpaired_target_images']}, "
          f"other views byte-identical {rep['other_views_byte_identical']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
