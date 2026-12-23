"""Where Sigma's four scan tiles sit on Sigma's Boriken island, and what a streaming swap must hide (V9.10 map maker).

Sigma's round 5 (VC/SA graphics 5, 2026-12-16) laid the four OSM/NAIP scan tiles side by side at 0.25 hybrid scale;
Sigma's round 2 island (Boriken real, 2026-12-15) is the whole island at 0.06 hybrid scale. The next step in Sigma's
handoff is "place scaled scan tiles at Boriken-map city anchors + streaming swap". This module computes, from the
two packages' own data:

- each tile's anchor on the island: the centre of its lon/lat box through the island's own projection
  (build_boriken_real.py: P(lon, lat) = ((lon + 66.45) * 105800 * 0.06, -(lat - 18.22) * 110600 * 0.06)); the
  projection is checked against the island's 77 cities (their stored position against P(their lon/lat));
- the island ground height under the anchor, read from the island's own terrain mesh (bilinear on its 230 x 96 grid);
- the tile's footprint (its ground and its water/grass surround, as round 5 builds them) at the tile scale;
- the island instances whose centre is inside that footprint, by kind (buildings, trees, rocks, lamps), and of those
  the ones whose box reaches above the floor (worked out from the island data the way round 2 draws each kind): the
  swap hides those while the tile is shown (the rest are under the tile already), and the streamer's own count in
  Godot must equal them; and whether the round-11 Viejo San Juan inset's ground plane overlaps the footprint (then the
  swap hides the whole inset);
- the island terrain under the footprint (lowest and highest vertex) and the floor the swap lowers island meshes to
  under the footprint (the anchor ground less 0.5; the tile node sits at the anchor ground plus 0.5);
- pairs of tiles whose footprints overlap at the tile scale: they cannot be shown together (the streamer shows the
  nearer one), with the largest tile scale at which each pair would not overlap;
- swap radii with hysteresis: show within r_show of the anchor, build ahead within r_load, free beyond r_unload.

V9.10.1 (Steven 12-16, "Base plates: trim them to the buildings"): with --plate trim (the CLI default) each tile gets
a trimmed plate (plate_trim.py: the ground within --dilate scan units of a building, holes filled) in place of round
5's ground quad and slab, and the footprint above becomes that plate: instances, terrain and the inset are counted
over the plate's give-way grid (the cells within half a cell's diagonal of the plate), exclusive pairs are the tiles
whose plates overlap, and the skirt depth under the plate's edge is worked out from the island terrain and sea.
--plate rect writes V9.10's anchors byte for byte (format /1); the Python anchors() default is rect too.
V9.10.2 (Steven 12-19, VSJ kept 48 of 240 trees): --street DIR (a world.gd --street-dump folder) makes each plate
hold every road segment, tree, car and lamp round 5 builds as well (plate_trim.load_street); run_world.sh passes it.
Without --street the anchors are V9.10.1's.
V9.10.2 road strips (Steven 12-19: "clip them at the island's coast (and at water generally)"): with --street the
plate grows for an item only if none of that growth lies over the island's water (island_water.py: drawn sea, outside
the coast rings, lake discs, river ribbons). --water-clip past-quad (the CLI default with --street) tests the samples
of each item's outline that are off the V9.10.1 plate and outside the NAIP photo quad (inside it the plate shows the
city's own photo, not the green past-quad ground); all tests every sample off the V9.10.1 plate; off grows for every
item (the V9.10.2 plates of 759382a). An item left out is not cut: Godot drops it whole, and the anchors list exactly
which items Godot will drop (plate.street.water_clip.dropped) so the stream test can tell them from a loss. The
Python anchors() default is off.
V9.11.1 (Steven 12-23, one seamless island): --offset NAME=DX,DZ (repeatable) moves a tile by DX east, DZ south from its
projected place. The tiles are drawn 4.2 times larger than the island around them, so Santurce's plate overlapped Old San
Juan's (an exclusive pair: only one shown, and swapping them moved the ground under a person there) and lay 39% over the
sea; --offset santurce=60,180 puts it wholly on land, 56 units clear of Old San Juan. The projected place stays on record
(anchor_projected, offset). Without --offset nothing changes.
V9.13 (island loop 3): --strip-reach R (scan units, with --street): the plate does not grow for a street item that reaches
farther than R past the V9.10.1 plate (a road's long tail out of the city): the island's own roads run there now. Left
off and listed as the water clip's items are. The Python anchors() default is None: no limit.

    python3 -I edon_studio/map_maker/boriken_anchors.py ISLAND_JSON SCAN_DIR OUT.json [--tile-scale 0.25]
                [--plate trim|rect] [--dilate 3.0] [--street DUMP_DIR [--water-clip past-quad|all|off] [--strip-reach R]]
                [--offset NAME=DX,DZ ...]

ISLAND_JSON: round 2's godot_project/data/boriken_real.json. SCAN_DIR: round 5's godot_project/data (the four
*_scan.json). Exit 0 written, 2 usage, 3 refused (the projection does not reproduce the island's cities, a scan file
is missing, or its counts or ground size disagree with Sigma's builder constants below).
Data: (c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP (public domain). No Google data.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))     # -I leaves the tool's own folder off sys.path
import numpy as np  # noqa: E402
import island_water as iw  # noqa: E402
import plate_trim as pt  # noqa: E402

# The island projection (build_boriken_real.py, Sigma, 2026-12-15): metres x 0.06, origin 66.45 W 18.22 N.
LON0, LAT0 = -66.45, 18.22
M_PER_DEG_LON, M_PER_DEG_LAT = 105800.0, 110600.0
ISLAND_SCALE = 0.06
# The terrain grid (same file): 230 x 96 vertices over this lon/lat box.
TERRAIN_NX, TERRAIN_NZ = 230, 96
LONW, LONE, LATN, LATS = -67.32, -65.52, 18.54, 17.86
# The scan tiles (build_scan.py for VSJ, build_tiles.py for the other three; Sigma, 2026-12-16): lon/lat box, the
# label and ground size round 5 passes to scan_tile() (at 0.1 hybrid scale), and the Boriken city it belongs to.
TILES = {
    "vsj": {"bbox": (-66.122, 18.460, -66.108, 18.472), "label": "VIEJO SAN JUAN", "ground": (148.1, 132.7),
            "city": "San Juan"},
    "santurce": {"bbox": (-66.076, 18.441, -66.064, 18.451), "label": "SANTURCE", "ground": (127.0, 110.6),
                 "city": "San Juan"},
    "ponce": {"bbox": (-66.622, 18.007, -66.610, 18.017), "label": "PONCE", "ground": (127.0, 110.6),
              "city": "Ponce"},
    "mayaguez": {"bbox": (-67.148, 18.197, -67.136, 18.207), "label": "MAYAGUEZ", "ground": (127.0, 110.6),
                 "city": "Mayagüez"},
}
SCAN_SCALE = 0.1                     # the scan JSONs' units: metres x 0.1, origin the tile centre
ROUND5_TILE_SCALE = 2.5              # round 5's TILE_SCALE: 0.1 x 2.5 = 0.25 hybrid
SURROUND = (62.0, 58.0)              # round 5's water/grass slab: ground + (62, 58) x TILE_SCALE
PROJECTION_TOL = 0.11                # the island stores positions rounded to 0.1
LOAD_MARGIN, UNLOAD_MARGIN = 400.0, 200.0
TILE_LIFT, FLOOR_DROP = 0.5, 0.5       # tile node at ground + 0.5; island meshes lowered to ground - 0.5
FEATHER = 100.0                      # island meshes ramp back up over 100 units (two terrain cells) outside
EMBED_PLANE = 1150.0                 # round 2 draws the round-11 inset's ground as 1150 x its scale
# How round 2 (boriken.gd) draws each instance kind from its data row: the centre is (row[0], row[2]); the top of
# its box is below. Used to say which instances a tile must hide (those reaching above the tile's floor).
DRAWN_TOP = {
    "buildings": lambda o: o[1] + 0.5 * o[4],             # unit box scaled (sx, sy, sz) at (x, y, z)
    "trees": lambda o: o[1] + o[3] + 1.15 * o[3],         # unit sphere scaled (r, 1.15 r, r) at y + r
    "extra_trees": lambda o: o[1] + o[3] + 1.25 * o[3],   # unit sphere scaled (r, 1.25 r, r) at y + r
    "rocks": lambda o: o[1] + 0.8 * o[3],                 # cylinder 2 high scaled (r, 0.8 r, r) at y
    "lamps": lambda o: o[1] + 17.0,                       # cylinder 17 high at y + 8.5
}
KINDS = {"buildings": ("buildings",), "trees": ("trees", "extra_trees"), "rocks": ("rocks",), "lamps": ("lamps",)}
WATER_Y = 3.5                        # round 2's sea plane (boriken.gd: water.position = Vector3(0, 3.5, 0))
SKIRT_BELOW = 0.5                    # a trimmed plate's skirt reaches this far below the ground or sea under its edge
WATER_CLIP = ("past-quad", "all", "off")
CLIP_STEP = 0.25                     # scan units between the samples along an item's hull edges (rivers are 4+ wide)
PAIR_SAMPLE = 1.0                    # world units between the samples that measure two plates' overlap


class AnchorRefused(ValueError):
    pass


def project(lon, lat):
    return ((lon - LON0) * M_PER_DEG_LON * ISLAND_SCALE, -(lat - LAT0) * M_PER_DEG_LAT * ISLAND_SCALE)


def check_projection(island):
    """Largest difference between a city's stored island position and P(its lon/lat); refuse over the tolerance."""
    worst = 0.0
    for c in island.get("cities", []):
        x, z = project(*c["lonlat"])
        worst = max(worst, abs(x - c["pos"][0]), abs(z - c["pos"][1]))
    if not island.get("cities"):
        raise AnchorRefused("the island has no cities to check the projection against")
    if worst > PROJECTION_TOL:
        raise AnchorRefused(f"the projection does not reproduce the island's cities (worst {worst:.2f} units)")
    return round(worst, 3), len(island["cities"])


def terrain_height(island, x, z):
    """Bilinear height of the island's terrain grid at island (x, z); None outside the grid."""
    v = island["terrain"]["verts"]
    x0, _ = project(LONW, LATN)
    x1, _ = project(LONE, LATN)
    _, z0 = project(LONW, LATN)
    _, z1 = project(LONW, LATS)
    fi = (x - x0) / (x1 - x0) * (TERRAIN_NX - 1)
    fj = (z - z0) / (z1 - z0) * (TERRAIN_NZ - 1)
    if not (0 <= fi <= TERRAIN_NX - 1 and 0 <= fj <= TERRAIN_NZ - 1):
        return None
    i, j = min(int(fi), TERRAIN_NX - 2), min(int(fj), TERRAIN_NZ - 2)
    tx, tz = fi - i, fj - j

    def y(a, b):
        return float(v[b * TERRAIN_NX + a][1])
    return ((y(i, j) * (1 - tx) + y(i + 1, j) * tx) * (1 - tz) + (y(i, j + 1) * (1 - tx) + y(i + 1, j + 1) * tx) * tz)


def _rect(cx, cz, w, d):
    return (cx - w / 2, cz - d / 2, cx + w / 2, cz + d / 2)


def _inside(f, x, z):
    return f[0] <= x <= f[2] and f[1] <= z <= f[3]


def embed_info(island):
    """The round-11 inset as round 2 draws it: ground plane 1150 x scale square at the anchor, base_y - 1."""
    emb = island.get("tile")
    if not emb:
        return None
    size = EMBED_PLANE * float(emb.get("scale", 0.5))
    ax, az = float(emb["anchor"][0]), float(emb["anchor"][1])
    return {"anchor": [ax, az], "plane_size": round(size, 3), "base_y": float(emb.get("base_y", 20)),
            "rect": [round(x, 3) for x in _rect(ax, az, size, size)], "prisms": len(emb.get("prisms", [])),
            "colour_groups": len({json.dumps(p["color"]) for p in emb.get("prisms", [])})}


def _overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    d = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, d)


def _sha(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _terrain_min_around(island, x, z):
    """Lowest of the four terrain vertices around island (x, z) (the triangles there lie between their vertices'
    heights); None outside the grid."""
    v = island["terrain"]["verts"]
    x0, _ = project(LONW, LATN)
    x1, _ = project(LONE, LATN)
    _, z0 = project(LONW, LATN)
    _, z1 = project(LONW, LATS)
    fi = (x - x0) / (x1 - x0) * (TERRAIN_NX - 1)
    fj = (z - z0) / (z1 - z0) * (TERRAIN_NZ - 1)
    if not (0 <= fi <= TERRAIN_NX - 1 and 0 <= fj <= TERRAIN_NZ - 1):
        return None
    i, j = min(int(fi), TERRAIN_NX - 2), min(int(fj), TERRAIN_NZ - 2)
    return min(float(v[b * TERRAIN_NX + a][1]) for a in (i, i + 1) for b in (j, j + 1))


def _f32(x):
    return float(np.float32(x))          # Godot keeps positions as 32-bit floats: test what Godot will test


def item_samples(xz: np.ndarray, step: float = CLIP_STEP) -> np.ndarray:
    """An item's vertices and points along its x-z hull's edges at most `step` apart (scan units)."""
    h = np.asarray(pt.hull(xz), np.float64).reshape(-1, 2)
    out = [np.asarray(xz, np.float64).reshape(-1, 2)]
    for a in range(len(h) if len(h) > 2 else len(h) - 1):
        p, q = h[a], h[(a + 1) % len(h)]
        n = max(1, int(math.ceil(math.hypot(*(q - p)) / step)))
        out.append(p[None, :] + (q - p)[None, :] * (np.arange(1, n)[:, None] / n))
    return np.concatenate(out)


def water_clip_items(base, street: dict, water, to_world, ground, mode: str, step: float = CLIP_STEP) -> dict:
    """Which street items the plate must not grow for (Steven 12-19, the road strips): an item needs growth when a
    vertex of it is off `base` (the V9.10.1 plate); it is clipped when one of its samples (item_samples) that is off
    base, and in mode past-quad also outside the NAIP quad (|x| > gw/2 or |z| > gh/2), lies over the island's water.
    Returns {kind: {"grow": bool per item, "clip": bool per item, "bits": island_water reasons per item}}."""
    if mode not in ("past-quad", "all"):
        raise ValueError(f"water clip mode {mode}")
    gw, gh = float(ground[0]), float(ground[1])
    out = {}
    for kind in pt.STREET_KINDS:
        arr = street["xz"].get(kind, np.zeros((0, 1, 2)))
        n, per = arr.shape[0], arr.shape[1]
        on = base.inside(arr[..., 0].ravel(), arr[..., 1].ravel()).reshape(n, per) if n else np.zeros((0, per), bool)
        grow = ~on.all(1)
        bits = np.zeros(n, np.uint8)
        for i in np.flatnonzero(grow):
            s = item_samples(arr[i], step)
            off = ~base.inside(s[:, 0], s[:, 1])
            if mode == "past-quad":
                off &= (np.abs(s[:, 0]) > gw / 2) | (np.abs(s[:, 1]) > gh / 2)
            if off.any():
                wx, wz = to_world(s[off, 0], s[off, 1])
                bits[i] = np.bitwise_or.reduce(water.mask(wx, wz))
        out[kind] = {"grow": grow, "clip": bits > 0, "bits": bits}
    return out


FAR = 16                              # beside island_water's reasons: the item reaches too far past the plate


def far_items(base, street: dict, reach: float) -> dict:
    """{kind: bool per item}: the street items with a vertex farther than `reach` scan units from the plate `base`."""
    from scipy.spatial import cKDTree
    seg = base.segments()
    n = np.maximum(np.ceil(np.hypot(*(seg[:, 1] - seg[:, 0]).T) / CLIP_STEP).astype(int), 1)
    i = np.repeat(np.arange(len(seg)), n)
    u = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)) / np.repeat(n, n)
    edge = cKDTree(seg[i, 0] + (seg[i, 1] - seg[i, 0]) * u[:, None])
    out = {}
    for kind in pt.STREET_KINDS:
        arr = street["xz"].get(kind, np.zeros((0, 1, 2)))
        p = arr.reshape(-1, 2)
        far = np.zeros(len(p), bool)
        if len(p):
            d, _ = edge.query(p)
            m = np.flatnonzero(d > reach)
            far[m] = ~base.inside(p[m, 0], p[m, 1])
        out[kind] = far.reshape(arr.shape[0], arr.shape[1]).any(1) if len(p) else np.zeros(0, bool)
    return out


def trimmed_plate(island, name, scan, t, a, k, dilate, street=None, water=None, clip_mode="off", reach=None):
    """The plate fields for tile `name` (a: its anchors entry so far, k: scan units -> world units; street: the tile's
    street life from plate_trim.load_street, V9.10.2, or None for V9.10.1's plate; water: island_water.IslandWater for
    clip_mode past-quad / all, the road-strip clip)."""
    ax, az = a["anchor"]

    def to_world(x, z):
        return ax + np.asarray(x) * k, az + np.asarray(z) * k

    def to_scan(x, z):
        return (np.asarray(x) - ax) / k, (np.asarray(z) - az) / k
    clip = None
    if street is not None and clip_mode != "off":
        if water is None:
            raise AnchorRefused(f"{name}: the water clip needs the island's water")
        clip = water_clip_items(pt.Plate(scan, t["ground"], dilate), street, water, to_world, t["ground"], clip_mode)
    if street is not None and reach is not None:
        base = pt.Plate(scan, t["ground"], dilate)
        far = far_items(base, street, float(reach))
        if clip is None:
            clip = {}
            for kind in pt.STREET_KINDS:
                arr = street["xz"].get(kind, np.zeros((0, 1, 2)))
                on = base.inside(arr[..., 0].ravel(), arr[..., 1].ravel()).reshape(arr.shape[0], arr.shape[1]) if len(arr) else np.zeros((0, 1), bool)
                clip[kind] = {"grow": ~on.all(1), "clip": np.zeros(len(arr), bool), "bits": np.zeros(len(arr), np.uint8)}
        for kind, c in clip.items():
            c["bits"] = c["bits"] | (far[kind] * np.uint8(FAR))
            c["clip"] = c["clip"] | far[kind]
    if clip is not None:
        grown = pt.street_subset(street, {kind: ~c["clip"] for kind, c in clip.items()})
    pl = pt.Plate(scan, t["ground"], dilate, street=grown if clip is not None else street)
    give = pt.dist_grid(pl, to_world, to_scan)
    seg = pl.segments()
    wx, wz = to_world(seg[:, :, 0].ravel(), seg[:, :, 1].ravel())
    fl, oy, ns = a["floor_y"], a["tile_origin_y"], a["node_scale"]
    lows = []
    for x, z in zip(wx, wz):
        tm = _terrain_min_around(island, x, z)
        g = fl if tm is None else min(fl, tm)
        lows.append(max(g - SKIRT_BELOW, WATER_Y - SKIRT_BELOW))
    bottom = min(lows)
    st = pl.stats()
    bx = np.array([q[0] for b in scan["buildings"] for q in b["poly"]], float)
    bz = np.array([q[1] for b in scan["buildings"] for q in b["poly"]], float)
    rp = np.array([q for r in scan["roads"] for q in r["pts"]], float).reshape(-1, 2)
    plate = {"dilate": pl.dilate, "ground": list(pl.ground), "n": [pl.nx_naip, pl.nz_naip], "m": [pl.mx, pl.mz],
             "nx": len(pl.xs), "nz": len(pl.zs), "cell": [pl.cx, pl.cz],
             "f": [float(v) for v in pl.f.ravel()], "outside_naip_material": "grass",
             "skirt_bottom_world": round(bottom, 3), "skirt_bottom_local": round((bottom - oy) / ns, 4),
             "triangles_fan": st["triangles_fan"], "cells_with_plate": st["cells_with_plate"],
             "full_cells": st["full_cells"], "pieces": st["pieces"], "holes_filled_samples": st["holes_filled_samples"],
             "area_scan": round(st["area"], 4), "area_in_naip_scan": round(st["area_in_naip"], 4),
             "boundary_length_scan": round(st["boundary_length"], 4),
             "area_world": round(st["area"] * k * k, 1),
             "share_of_round5_slab": round(st["area"] / ((t["ground"][0] + SURROUND[0]) * (t["ground"][1] + SURROUND[1])), 4),
             "share_of_naip_quad": round(st["area_in_naip"] / (t["ground"][0] * t["ground"][1]), 4),
             "building_vertices_outside": int((~pl.inside(bx, bz)).sum()) if len(bx) else 0,
             "road_points": len(rp), "road_points_inside": int(pl.inside(rp[:, 0], rp[:, 1]).sum()) if len(rp) else 0,
             "give_way": give}
    if street is not None:
        plate["street"] = {**pl.street, "dump_sha256": street["sha256"], "scan_tile_sha256": street["scan_tile_sha256"],
                           "godot": street["godot"]}
    if clip is not None:
        # what Godot's trim_to_plate() will drop: the items not wholly on this plate, tested as there (32-bit / scale)
        dropped, kept, anyway, reasons = {}, {}, {}, {}
        for kind in pt.STREET_KINDS:
            arr = street["xz"].get(kind, np.zeros((0, 1, 2)))
            n, per = arr.shape[0], arr.shape[1]
            on = pl.inside(arr[..., 0].ravel(), arr[..., 1].ravel()).reshape(n, per).all(1) if n else np.zeros(0, bool)
            c = clip[kind]["clip"]
            if (~on & ~c).any():
                raise AnchorRefused(f"{name}: {int((~on & ~c).sum())} {kind} the plate grew for are off it")
            dropped[kind] = [int(i) for i in np.flatnonzero(~on)]
            kept[kind] = int(on.sum())
            anyway[kind] = int((on & c).sum())
            b = clip[kind]["bits"]
            reasons[kind] = {iw.NAMES[r]: int(((b & r) > 0).sum()) for r in iw.NAMES}
            if reach is not None:
                reasons[kind]["far"] = int(((b & FAR) > 0).sum())
        plate["street"]["grown_for"] = dict(pl.street["items"])
        plate["street"]["items"] = dict(street["items"])               # what round 5 builds: Godot's "built"
        plate["street"]["water_clip"] = {
            "mode": clip_mode, "sample_step_scan": CLIP_STEP, "water_y": water.water_y if water is not None else WATER_Y,
            **({"strip_reach": float(reach)} if reach is not None else {}),
            "needs_growth": {kind: int(c["grow"].sum()) for kind, c in clip.items()},
            "clipped": {kind: int(c["clip"].sum()) for kind, c in clip.items()},
            "clipped_but_on_the_plate": anyway, "reasons": reasons, "kept": kept,
            "dropped_count": {kind: len(v) for kind, v in dropped.items()}, "dropped": dropped}
    bbox = [round(float(wx.min()), 2), round(float(wz.min()), 2), round(float(wx.max()), 2), round(float(wz.max()), 2)]
    return pl, plate, bbox, to_scan


def _zero_cells(grid, xs, zs) -> np.ndarray:
    """Which world points fall in a give-way cell of distance 0 (within half a cell's diagonal of the plate), read at
    32-bit positions as Godot holds them."""
    x = np.asarray(xs, np.float64).astype(np.float32).astype(np.float64)
    z = np.asarray(zs, np.float64).astype(np.float32).astype(np.float64)
    return pt.grid_lookup(grid, x, z) == 0.0 if len(x) else np.zeros(0, bool)


def anchors(island_path, scan_dir, tile_scale=0.25, plate="rect", dilate=pt.DILATE, street_dir=None, water_clip="off",
            offsets=None, strip_reach=None):
    offsets = offsets or {}
    if set(offsets) - set(TILES):
        raise AnchorRefused(f"--offset for unknown tile(s) {', '.join(sorted(set(offsets) - set(TILES)))}; the tiles are "
                            f"{', '.join(TILES)}")
    if plate not in ("rect", "trim"):
        raise AnchorRefused(f"plate must be rect or trim, not {plate}")
    if street_dir is not None and plate != "trim":
        raise AnchorRefused("--street needs --plate trim")
    if water_clip not in WATER_CLIP:
        raise AnchorRefused(f"--water-clip takes {' / '.join(WATER_CLIP)}, not {water_clip}")
    if water_clip != "off" and street_dir is None:
        raise AnchorRefused("--water-clip needs --street")
    if strip_reach is not None and street_dir is None:
        raise AnchorRefused("--strip-reach needs --street")
    island_path, scan_dir = Path(island_path), Path(scan_dir)
    island = json.loads(island_path.read_text(encoding="utf-8"))
    worst, ncities = check_projection(island)
    k = tile_scale / SCAN_SCALE                      # scan units -> game units at the tile scale
    tiles, inputs = {}, {island_path.name: _sha(island_path)}
    emb = embed_info(island)
    plates = {}
    water = None
    if water_clip != "off":
        try:
            water = iw.IslandWater(island, TERRAIN_NX, TERRAIN_NZ, WATER_Y)
        except iw.IslandRefused as e:
            raise AnchorRefused(f"the island's water: {e}")
    for name, t in TILES.items():
        p = scan_dir / f"{name}_scan.json"
        if not p.is_file():
            raise AnchorRefused(f"{p} is missing")
        inputs[p.name] = _sha(p)
        scan = json.loads(p.read_text(encoding="utf-8"))
        lon1, lat1, lon2, lat2 = t["bbox"]
        gw0 = round((lon2 - lon1) * M_PER_DEG_LON * SCAN_SCALE, 1)
        gh0 = round((lat2 - lat1) * M_PER_DEG_LAT * SCAN_SCALE, 1)
        if (gw0, gh0) != t["ground"]:
            raise AnchorRefused(f"{name}: ground {gw0} x {gh0} from the box, round 5 passes {t['ground']}")
        if "ground" in scan and [round(x, 1) for x in scan["ground"]] != [gw0, gh0]:
            raise AnchorRefused(f"{name}: the scan file's ground {scan['ground']} is not {gw0} x {gh0}")
        xs = [q[0] for b in scan["buildings"] for q in b["poly"]]
        zs = [q[1] for b in scan["buildings"] for q in b["poly"]]
        lon, lat = (lon1 + lon2) / 2, (lat1 + lat2) / 2
        px, pz = project(lon, lat)
        ox, oz = offsets.get(name, (0.0, 0.0))
        ax, az = px + ox, pz + oz
        gy = terrain_height(island, ax, az)
        sw, sd = (gw0 + SURROUND[0]) * k, (gh0 + SURROUND[1]) * k      # round 5's ground + surround slab
        foot = [round(x, 2) for x in _rect(ax, az, sw, sd)]        # the rect written out is the one used everywhere
        r_show = 0.5 * math.hypot(sw, sd)
        under = [float(v[1]) for v in island["terrain"]["verts"] if _inside(foot, v[0], v[2])]
        tiles[name] = {
            "label": t["label"], "city": t["city"], "lonlat_box": list(t["bbox"]), "lonlat_centre": [lon, lat],
            "anchor": [round(ax, 2), round(az, 2)], "ground_y": None if gy is None else round(gy, 2),
            "scan_buildings": len(scan["buildings"]), "scan_roads": len(scan["roads"]),
            "scan_extent": [round(min(xs), 2), round(min(zs), 2), round(max(xs), 2), round(max(zs), 2)],
            "ground_scan_units": [gw0, gh0], "tile_scale": tile_scale,
            "node_scale": round(tile_scale / (SCAN_SCALE * ROUND5_TILE_SCALE), 6),   # round 5 builds at 0.25
            "footprint_tile": foot, "footprint_size": [round(sw, 2), round(sd, 2)],
            "tile_origin_y": None if gy is None else round(gy + TILE_LIFT, 2),
            "floor_y": None if gy is None else round(gy - FLOOR_DROP, 2), "feather": FEATHER,
            "terrain_under_footprint": {"vertices": len(under), "min_y": min(under, default=None),
                                        "max_y": max(under, default=None)},
            "footprint_island_metres": [round((lon2 - lon1) * M_PER_DEG_LON, 1), round((lat2 - lat1) * M_PER_DEG_LAT, 1)],
            "footprint_at_island_scale": [round((lon2 - lon1) * M_PER_DEG_LON * ISLAND_SCALE, 2),
                                          round((lat2 - lat1) * M_PER_DEG_LAT * ISLAND_SCALE, 2)],
            "r_show": round(r_show, 1), "r_load": round(r_show + LOAD_MARGIN, 1),
            "r_unload": round(r_show + LOAD_MARGIN + UNLOAD_MARGIN, 1),
        }
        if ox or oz:
            tiles[name]["offset"] = [float(ox), float(oz)]
            tiles[name]["anchor_projected"] = [round(px, 2), round(pz, 2)]
        if plate == "trim":
            street = None
            if street_dir is not None:
                try:
                    street = pt.load_street(street_dir, name, ROUND5_TILE_SCALE)
                except pt.StreetDumpRefused as e:
                    raise AnchorRefused(str(e))
            pl, pd, bbox, to_scan = trimmed_plate(island, name, scan, t, tiles[name], k, dilate, street, water, water_clip,
                                                  strip_reach)
            plates[name] = (pl, to_scan)
            grid = pd["give_way"]
            tiles[name]["round5_slab_rect"] = foot
            tiles[name]["footprint_tile"] = bbox
            tiles[name]["footprint_size"] = [round(bbox[2] - bbox[0], 2), round(bbox[3] - bbox[1], 2)]
            tiles[name]["plate"] = pd

            def over_tile(rows, grid=grid):
                return _zero_cells(grid, [r[0] for r in rows], [r[2] for r in rows])
            tv = island["terrain"]["verts"]
            under = [float(v[1]) for v, ok in zip(tv, over_tile(tv)) if ok]
            tiles[name]["terrain_under_footprint"] = {"vertices": len(under), "min_y": min(under, default=None),
                                                      "max_y": max(under, default=None)}
        else:
            def over_tile(rows, foot=foot):
                return [_inside(foot, r[0], r[2]) for r in rows]
        ib = island.get("buildings", [])
        tiles[name]["island_buildings_over"] = [i for i, ok in enumerate(over_tile(ib)) if ok]   # indices into the list
        fl = tiles[name]["floor_y"]
        over = {k: [(key, o) for key in keys for o, ok in zip(island.get(key, []), over_tile(island.get(key, []))) if ok]
                for k, keys in KINDS.items()}
        tiles[name]["island_instances_over"] = {k: len(v) for k, v in over.items()}
        tiles[name]["island_instances_hidden"] = {k: sum(1 for key, o in v if fl is None or DRAWN_TOP[key](o) > fl)
                                                  for k, v in over.items()}
        # the inset is hidden whenever its ground plane overlaps the footprint (not only when its anchor is inside:
        # Santurce's footprint covers the inset's east side while the anchor lies outside it)
        if plate == "trim":
            tiles[name]["hides_round11_embed"] = bool(emb) and pt.grid_rect_min(tiles[name]["plate"]["give_way"],
                                                                               *emb["rect"]) == 0.0
        else:
            tiles[name]["hides_round11_embed"] = bool(emb) and _overlap(foot, emb["rect"]) > 0
    names = list(tiles)
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ta, tb = tiles[a], tiles[b]
            if plate == "trim":
                area = plate_overlap(plates[a], plates[b], ta["footprint_tile"], tb["footprint_tile"])
                if area <= 0:
                    continue
                pairs.append({"tiles": [a, b], "overlap_area": round(area, 1),
                              "anchor_distance": round(math.dist(ta["anchor"], tb["anchor"]), 1),
                              "largest_scale_without_overlap": None, "measured": "plates, %g-unit samples" % PAIR_SAMPLE})
                continue
            area = _overlap(ta["footprint_tile"], tb["footprint_tile"])
            if area <= 0:
                continue
            # largest tile scale with no overlap: footprints scale with the tile scale around fixed anchors
            dx = abs(ta["anchor"][0] - tb["anchor"][0])
            dz = abs(ta["anchor"][1] - tb["anchor"][1])
            hx = (ta["footprint_size"][0] + tb["footprint_size"][0]) / 2
            hz = (ta["footprint_size"][1] + tb["footprint_size"][1]) / 2
            fit = tile_scale * max(dx / hx, dz / hz)
            pairs.append({"tiles": [a, b], "overlap_area": round(area, 1), "anchor_distance": round(math.hypot(dx, dz), 1),
                          "largest_scale_without_overlap": round(fit, 4)})
    return {"format": "edon-boriken-anchors/2" if plate == "trim" else "edon-boriken-anchors/1",
            **({"plate_mode": {"mode": "trim", "dilate": dilate, "cell_target": pt.CELL, "give_way_cell": pt.DIST_CELL,
                               "water_y": WATER_Y, "skirt_below": SKIRT_BELOW,
                               **({"water_clip": water_clip} if water_clip != "off" else {})},
                "island_terrain_vertices": len(island["terrain"]["verts"])} if plate == "trim" else {}),
            "tile_scale": tile_scale, "island_scale": ISLAND_SCALE,
            "projection": {"lon0": LON0, "lat0": LAT0, "m_per_deg": [M_PER_DEG_LON, M_PER_DEG_LAT],
                           "cities_checked": ncities, "worst_difference": worst},
            "inputs_sha256": inputs, "round11_embed": emb, "tiles": tiles, "exclusive_pairs": pairs,
            "attribution": "(c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP public domain; no Google data"}


def plate_overlap(pa, pb, fa, fb) -> float:
    """World area inside both plates, from samples PAIR_SAMPLE apart over their bounding boxes' intersection."""
    x0, z0, x1, z1 = max(fa[0], fb[0]), max(fa[1], fb[1]), min(fa[2], fb[2]), min(fa[3], fb[3])
    if x0 >= x1 or z0 >= z1:
        return 0.0
    gx, gz = np.meshgrid(np.arange(x0 + PAIR_SAMPLE / 2, x1, PAIR_SAMPLE), np.arange(z0 + PAIR_SAMPLE / 2, z1, PAIR_SAMPLE))
    px, pz = gx.ravel(), gz.ravel()
    both = pa[0].inside(*pa[1](px, pz))
    keep = np.flatnonzero(both)
    both[keep] = pb[0].inside(*pb[1](px[keep], pz[keep]))
    return float(both.sum()) * PAIR_SAMPLE * PAIR_SAMPLE


OPTS = ("--tile-scale", "--plate", "--dilate", "--street", "--water-clip", "--strip-reach", "--offset")


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in OPTS)]
    if len(pos) != 3 or any(x.startswith("--") and x not in OPTS for x in a):
        print(__doc__)
        return 2
    try:
        ts = float(a[a.index("--tile-scale") + 1]) if "--tile-scale" in a else 0.25
        mode = a[a.index("--plate") + 1] if "--plate" in a else "trim"
        dil = float(a[a.index("--dilate") + 1]) if "--dilate" in a else pt.DILATE
        street_dir = a[a.index("--street") + 1] if "--street" in a else None
        clip = a[a.index("--water-clip") + 1] if "--water-clip" in a else ("past-quad" if street_dir else "off")
        reach = float(a[a.index("--strip-reach") + 1]) if "--strip-reach" in a else None
        offsets = {}
        for i, x in enumerate(a):
            if x == "--offset":
                n, _, v = a[i + 1].partition("=")
                dx, dz = v.split(",")
                offsets[n] = (float(dx), float(dz))
    except (IndexError, ValueError):
        print(__doc__)
        return 2
    if not 0 < ts <= 1:
        print("--tile-scale takes a hybrid scale in (0, 1]")
        return 2
    if mode not in ("trim", "rect") or not 0 < dil <= 20:
        print("--plate takes trim or rect; --dilate takes scan units in (0, 20]")
        return 2
    if clip not in WATER_CLIP:
        print(f"--water-clip takes {' / '.join(WATER_CLIP)}")
        return 2
    try:
        rep = anchors(pos[0], pos[1], ts, mode, dil, street_dir, clip, offsets, reach)
    except AnchorRefused as e:
        print(f"ANCHORS REFUSED: {e}")
        return 3
    Path(pos[2]).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    p = rep["projection"]
    print(f"ANCHORS projection reproduces {p['cities_checked']} island cities (worst {p['worst_difference']} units)")
    for n, t in rep["tiles"].items():
        print(f"ANCHORS {n}: anchor {t['anchor']} ground {t['ground_y']}, {t['scan_buildings']} buildings, "
              f"footprint {t['footprint_size']} at {ts}, island instances over it {t['island_instances_over']}, "
              f"above its floor (hidden) {t['island_instances_hidden']}"
              + (" and the round-11 inset" if t["hides_round11_embed"] else "") + f", terrain under it "
              f"{t['terrain_under_footprint']['min_y']}..{t['terrain_under_footprint']['max_y']}, show within {t['r_show']}")
        if "plate" in t:
            q = t["plate"]
            print(f"ANCHORS {n} plate: within {q['dilate']} scan units of a building, {q['area_world']} sq units "
                  f"({q['share_of_round5_slab'] * 100:.1f}% of round 5's slab, {q['share_of_naip_quad'] * 100:.1f}% of the "
                  f"NAIP quad), {q['pieces']} piece(s), {q['holes_filled_samples']} hole samples filled, building "
                  f"vertices outside {q['building_vertices_outside']}, road points inside {q['road_points_inside']} of "
                  f"{q['road_points']}, skirt to {q['skirt_bottom_world']} (local {q['skirt_bottom_local']})")
            if "street" in q:
                st = q["street"]
                print(f"ANCHORS {n} street: {st.get('grown_for', st['items'])} held whole ({st['points']} vertices; "
                      f"{st['points_missed_by_the_field']} missed by the {st['margin']}-unit field, {st['corners_raised']} "
                      f"corners raised, {st['points_off_plate']} off the plate)")
                if "water_clip" in st:
                    w = st["water_clip"]
                    print(f"ANCHORS {n} water clip ({w['mode']}): of {st['items']} built, Godot keeps {w['kept']} and "
                          f"drops {w['dropped_count']} (over water past the plate: {w['clipped']}, of those on the plate "
                          f"anyway {w['clipped_but_on_the_plate']}; why {w['reasons']})")
    for q in rep["exclusive_pairs"]:
        print(f"ANCHORS exclusive {q['tiles'][0]}/{q['tiles'][1]}: overlap {q['overlap_area']} at {ts}, anchors "
              f"{q['anchor_distance']} apart, no overlap at scale <= {q['largest_scale_without_overlap']}")
    if rep.get("plate_mode") and not rep["exclusive_pairs"]:
        print("ANCHORS no two plates overlap: every tile may be shown with every other")
    return 0


if __name__ == "__main__":
    sys.exit(main())
