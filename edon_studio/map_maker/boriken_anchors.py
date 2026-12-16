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

    python3 -I edon_studio/map_maker/boriken_anchors.py ISLAND_JSON SCAN_DIR OUT.json [--tile-scale 0.25]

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


def anchors(island_path, scan_dir, tile_scale=0.25):
    island_path, scan_dir = Path(island_path), Path(scan_dir)
    island = json.loads(island_path.read_text(encoding="utf-8"))
    worst, ncities = check_projection(island)
    k = tile_scale / SCAN_SCALE                      # scan units -> game units at the tile scale
    tiles, inputs = {}, {island_path.name: _sha(island_path)}
    emb = embed_info(island)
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
        ax, az = project(lon, lat)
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
        tiles[name]["island_buildings_over"] = [i for i, b in enumerate(island.get("buildings", []))
                                                if _inside(foot, b[0], b[2])]     # indices into the island's list
        fl = tiles[name]["floor_y"]
        over = {k: [(key, o) for key in keys for o in island.get(key, []) if _inside(foot, o[0], o[2])]
                for k, keys in KINDS.items()}
        tiles[name]["island_instances_over"] = {k: len(v) for k, v in over.items()}
        tiles[name]["island_instances_hidden"] = {k: sum(1 for key, o in v if fl is None or DRAWN_TOP[key](o) > fl)
                                                  for k, v in over.items()}
        # the inset is hidden whenever its ground plane overlaps the footprint (not only when its anchor is inside:
        # Santurce's footprint covers the inset's east side while the anchor lies outside it)
        tiles[name]["hides_round11_embed"] = bool(emb) and _overlap(foot, emb["rect"]) > 0
    names = list(tiles)
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ta, tb = tiles[a], tiles[b]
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
    return {"format": "edon-boriken-anchors/1", "tile_scale": tile_scale, "island_scale": ISLAND_SCALE,
            "projection": {"lon0": LON0, "lat0": LAT0, "m_per_deg": [M_PER_DEG_LON, M_PER_DEG_LAT],
                           "cities_checked": ncities, "worst_difference": worst},
            "inputs_sha256": inputs, "round11_embed": emb, "tiles": tiles, "exclusive_pairs": pairs,
            "attribution": "(c) OpenStreetMap contributors (ODbL); USGS 3DEP/NAIP public domain; no Google data"}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] != "--tile-scale")]
    if len(pos) != 3 or any(x.startswith("--") and x != "--tile-scale" for x in a):
        print(__doc__)
        return 2
    try:
        ts = float(a[a.index("--tile-scale") + 1]) if "--tile-scale" in a else 0.25
    except (IndexError, ValueError):
        print(__doc__)
        return 2
    if not 0 < ts <= 1:
        print("--tile-scale takes a hybrid scale in (0, 1]")
        return 2
    try:
        rep = anchors(pos[0], pos[1], ts)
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
    for q in rep["exclusive_pairs"]:
        print(f"ANCHORS exclusive {q['tiles'][0]}/{q['tiles'][1]}: overlap {q['overlap_area']} at {ts}, anchors "
              f"{q['anchor_distance']} apart, no overlap at scale <= {q['largest_scale_without_overlap']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
