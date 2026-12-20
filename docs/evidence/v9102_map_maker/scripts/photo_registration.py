"""The round-2 island's photo as built vs over the USGS export's true extent (V9.10.2 evidence, section 2.2).

python3 -I photo_registration.py MAP_MAKER_DIR ISLAND_JSON NAIP_PNG DEM_TIF ANCHORS_JSON [ANCHORS_JSON ...]

A. the 3DEP export's extent from its own GeoTIFF tags (Sigma's raw file; the builder asked for lat 17.86..18.54);
B. the export extent and uv transform island_texture.py derives for the NAIP size;
C. dry land (island_water mask 0) drawn with the photo's no-data fill or a water colour, as built and re-registered,
   sampled at every texel centre of the as-built mapping;
D. Sigma's island content standing on those texels, as built and re-registered;
E. per anchors file and tile: plate past the photo quad (green) over drawn water = the island's water or dry land
   painted as water, as built and re-registered.
"""
import hashlib, json, sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import numpy as np
from PIL import Image
import island_texture as it
import island_water as iw
import plate_trim as pt

island = json.loads(Path(sys.argv[2]).read_text())
W = iw.IslandWater(island)
tex = np.asarray(Image.open(sys.argv[3]).convert("RGB")).astype(np.int32)
H_, W_ = tex.shape[:2]
dem = Path(sys.argv[4])
x0, x1, z0, z1 = W.xs[0], W.xs[-1], W.zs[0], W.zs[-1]
fill = (tex[..., 0] == it.NODATA_FILL[0]) & (tex[..., 1] == it.NODATA_FILL[1]) & (tex[..., 2] == it.NODATA_FILL[2])
waterish = ((tex[..., 2] > tex[..., 0] + 60) & (tex[..., 2] > tex[..., 1] + 30)) | fill

print("A. 3DEP export %s sha256 %s" % (dem.name, hashlib.sha256(dem.read_bytes()).hexdigest()))
print("   extent from its GeoTIFF tags (lon_w, lat_s, lon_e, lat_n): %s" % (tuple(round(c, 6) for c in it.geotiff_extent(dem)),))
print("   asked (build_boriken_real.py): %s; export_extent at its size %s: %s" % (
    it.ASKED_BOX, it.DEM_SIZE, tuple(round(c, 6) for c in it.export_extent(it.ASKED_BOX, it.DEM_SIZE))))
ext = it.export_extent(it.ASKED_BOX, it.NAIP_SIZE)
su, ou, sv, ov = it.uv_transform(it.ASKED_BOX, ext)
print("B. NAIP %s: export extent %s; uv1 scale (%.6f, %.6f) offset (%.6f, %.6f)" % (
    it.NAIP_SIZE, tuple(round(c, 6) for c in ext), su, sv, ou, ov))


def mask(x, z, step=8192):
    """island_water's mask in chunks (its lake and river tests hold a points x triangles array per call)."""
    x, z = np.asarray(x, np.float64), np.asarray(z, np.float64)
    return np.concatenate([W.mask(x[i:i + step], z[i:i + step]) for i in range(0, len(x), step)]) if len(x) else np.zeros(0, np.uint8)


def texel(x, z, fixed):
    u = (np.asarray(x, np.float64) - x0) / (x1 - x0)
    v = (np.asarray(z, np.float64) - z0) / (z1 - z0)
    if fixed:
        u, v = su * u + ou, sv * v + ov
    return np.clip((v * H_).astype(np.int64), 0, H_ - 1), np.clip((u * W_).astype(np.int64), 0, W_ - 1)


# C. every texel centre of the as-built mapping
gx = x0 + (np.arange(W_) + 0.5) / W_ * (x1 - x0)
gz = z0 + (np.arange(H_) + 0.5) / H_ * (z1 - z0)
X, Z = np.meshgrid(gx, gz)
X, Z = X.ravel(), Z.ravel()
dry = mask(X, Z) == 0
cell = (x1 - x0) / W_ * (z1 - z0) / H_
print("C. samples %d (one per texel, %.2f sq units each); dry land %d" % (X.size, cell, int(dry.sum())))
for fixed in (False, True):
    r, c = texel(X[dry], Z[dry], fixed)
    nf, nw = int(fill[r, c].sum()), int(waterish[r, c].sum())
    print("   %-13s dry land drawn with the no-data fill %7d (%.2f%%), with a water colour %7d (%.2f%%; %.0f sq units)" % (
        "re-registered" if fixed else "as built", nf, 100.0 * nf / dry.sum(), nw, 100.0 * nw / dry.sum(), nw * cell))

# D. Sigma's island content
def pts(rows, xi=0, zi=2):
    return np.array([[q[xi], q[zi]] for q in rows], np.float64)
content = {
    "lamps": pts(island["lamps"]), "buildings": pts(island["buildings"]), "trees": pts(island["trees"]),
    "extra_trees": pts(island["extra_trees"]), "rocks": pts(island["rocks"]),
    "road_points": np.array([[p[0], p[2]] for r in island["roads"] for p in r["pts"]], np.float64),
    "cities": np.array([c["pos"] for c in island["cities"]], np.float64),
    "landmarks": np.array([[l["pos"][0], l["pos"][2]] for l in island["landmarks"]], np.float64),
}
print("D. Sigma's island content on dry land drawn with a water colour (no-data fill in brackets)")
for k, p in content.items():
    d = mask(p[:, 0], p[:, 1]) == 0
    out = []
    for fixed in (False, True):
        r, c = texel(p[d, 0], p[d, 1], fixed)
        out.append("%d (%d)" % (int(waterish[r, c].sum()), int(fill[r, c].sum())))
    print("   %-12s %6d, %6d on dry land: as built %s, re-registered %s" % (k, len(p), int(d.sum()), out[0], out[1]))

# E. plates past the photo quad over drawn water
print("E. plate past the photo quad (green) over drawn water, sq world units: the island's water | + dry land painted"
      " as water, as built | re-registered")
for f in sys.argv[5:]:
    a = json.loads(Path(f).read_text())
    k = float(a["tile_scale"]) / 0.1
    tot = np.zeros(4)
    for name, t in a["tiles"].items():
        p = t["plate"]; g, n, m = p["ground"], p["n"], p["m"]
        xs = -g[0] / 2 + (np.arange(p["nx"]) - m[0]) * (g[0] / n[0])
        zs = -g[1] / 2 + (np.arange(p["nz"]) - m[1]) * (g[1] / n[1])
        F = np.array(p["f"]).reshape(p["nz"], p["nx"]); ins = F >= 0
        anyc = ins[:-1, :-1] | ins[1:, :-1] | ins[:-1, 1:] | ins[1:, 1:]
        cen, area = [], []
        quad = type("P", (), {"mx": m[0], "mz": m[1], "nx_naip": n[0], "nz_naip": n[1]})()
        for j, i in zip(*np.nonzero(anyc)):
            if pt.Plate.naip_cell(quad, int(i), int(j)):
                continue
            poly, _ = pt.cell_polygon(xs, zs, F, int(i), int(j))
            if len(poly) < 3:
                continue
            cen.append(np.array(poly).mean(0)); area.append(pt._area(poly))
        cen = np.array(cen); area = np.array(area) * k * k
        ax, az = t["anchor"]
        wx, wz = ax + cen[:, 0] * k, az + cen[:, 1] * k
        wet = mask(wx, wz) > 0
        row = [area.sum(), area[wet].sum()]
        for fixed in (False, True):
            r, c = texel(wx, wz, fixed)
            row.append(area[wet | waterish[r, c]].sum())
        tot += row
        print("   %-24s %-10s green %9.0f: %8.0f | %8.0f | %8.0f" % (Path(f).parent.name + "/" + Path(f).name, name, *row))
    print("   %-24s %-10s green %9.0f: %8.0f | %8.0f | %8.0f" % (Path(f).parent.name + "/" + Path(f).name, "TOTAL", *tot))
