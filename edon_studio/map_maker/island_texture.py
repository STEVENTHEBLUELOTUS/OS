"""The round-2 island's photo drawn where the USGS export put it (V9.10.2, found checking the road-strip clip, 12-19).

Sigma's real-island builder (build_boriken_real.py) asks the USGS National Map ImageServers for the island box
lon -67.32..-65.52, lat 17.86..18.54, at 2048 x 1024 (NAIP Plus, the terrain's photo) and 512 x 256 (3DEP, the
terrain's heights), and maps each image onto that box. The box's aspect is 2.65 and the images are 2:1. The export
keeps square pixels and widens the short side about the centre, so both images cover lat 17.75..18.65. The 3DEP
GeoTIFF says so in its own tags (tiepoint -67.32, 18.65; 0.003515625 degrees per pixel). The NAIP PNG has no tags;
over the same extent its coastline lands on the OSM coast at all four scan tiles (V9.10.2 evidence, section 2.2).

Drawn over the asked box, the photo is squeezed north-south by 0.68 / 0.90 about lat 18.20. Its coast lies up to
about 6 km inland of the OSM coast that the island's land mask, roads, rivers, cities and the tile anchors use: land
there is painted as sea. The heights come from the 3DEP image read the same way, so the relief is squeezed too; the
land mask is OSM's, so where the geometry puts the coast is right.

export_extent() is that widening; uv_transform() is the uv1 scale and offset that draw the photo over its true extent
(world.gd --island-texture export, the default); geotiff_extent() reads a north-up GeoTIFF's extent from its tags.
Boxes are (lon_w, lat_s, lon_e, lat_n) in degrees. numpy-free; Pillow only for geotiff_extent().
"""
from __future__ import annotations

ASKED_BOX = (-67.32, 17.86, -65.52, 18.54)   # build_boriken_real.py: LONW, LATS, LONE, LATN
NAIP_SIZE = (2048, 1024)                     # textures/naip_island.png (the builder's recolour keeps the size)
DEM_SIZE = (512, 256)                        # raw/usgs_elev_3DEPElevation.tif
NODATA_FILL = (22, 110, 193)                 # the builder's white no-data recolour: (16, 80, 140) * 1.38


def export_extent(box, size) -> tuple:
    """The extent an export of `box` at `size` (width, height) pixels covers with square pixels: the side with fewer
    degrees per pixel is widened about the box's centre."""
    w, s, e, n = (float(c) for c in box)
    width, height = int(size[0]), int(size[1])
    if not (e > w and n > s and width > 0 and height > 0):
        raise ValueError(f"not a box and size: {box}, {size}")
    px = max((e - w) / width, (n - s) / height)
    cx, cy = (w + e) / 2.0, (s + n) / 2.0
    return (cx - px * width / 2.0, cy - px * height / 2.0, cx + px * width / 2.0, cy + px * height / 2.0)


def uv_transform(asked, extent) -> tuple:
    """(scale_u, offset_u, scale_v, offset_v): terrain uvs made over `asked` (u east from lon_w, v south from lat_n)
    sample a texture that covers `extent` at uv * scale + offset (Godot's uv1_scale / uv1_offset)."""
    aw, a_s, ae, an = (float(c) for c in asked)
    w, s, e, n = (float(c) for c in extent)
    return ((ae - aw) / (e - w), (aw - w) / (e - w), (an - a_s) / (n - s), (n - an) / (n - s))


def geotiff_extent(path) -> tuple:
    """(lon_w, lat_s, lon_e, lat_n) of a north-up GeoTIFF from ModelPixelScale (33550) and ModelTiepoint (33922)."""
    from PIL import Image                     # Pillow: only this reader needs it
    with Image.open(path) as im:
        tags = im.tag_v2
        if 33550 not in tags or 33922 not in tags:
            raise ValueError(f"{path}: no ModelPixelScale / ModelTiepoint tags")
        width, height = im.size
        sx, sy = float(tags[33550][0]), float(tags[33550][1])
        i, j, _k, x, y = (float(c) for c in tags[33922][:5])
    w, n = x - i * sx, y + j * sy
    return (w, n - height * sy, w + width * sx, n)
