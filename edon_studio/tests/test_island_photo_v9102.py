"""V9.10.2: the round-2 island's photo drawn over the extent the USGS export covers (map_maker/island_texture.py and
world.gd --island-texture). Found checking the road-strip clip (Steven 12-19): south of Ponce the photo painted the
island's land as sea, because the builder mapped a square-pixel 2:1 export onto the 2.65:1 box it asked for."""
import re
import sys
from pathlib import Path

import pytest

MM = Path(__file__).resolve().parents[1] / "map_maker"
sys.path.insert(0, str(MM))
import island_texture as it  # noqa: E402


def test_the_export_widens_the_latitude_to_square_pixels():
    assert it.export_extent(it.ASKED_BOX, it.NAIP_SIZE) == pytest.approx((-67.32, 17.75, -65.52, 18.65), abs=1e-9)
    # the 3DEP export of the same box: Sigma's GeoTIFF carries tiepoint (-67.32, 18.65), 0.003515625 degrees per pixel
    dem = it.export_extent(it.ASKED_BOX, it.DEM_SIZE)
    assert dem == pytest.approx((-67.32, 17.75, -65.52, 18.65), abs=1e-9)
    assert (dem[2] - dem[0]) / it.DEM_SIZE[0] == pytest.approx(0.003515625, abs=1e-12)
    assert (dem[3] - dem[1]) / it.DEM_SIZE[1] == pytest.approx(0.003515625, abs=1e-12)


def test_a_box_with_the_images_aspect_is_kept_and_a_tall_one_widens_in_longitude():
    assert it.export_extent((-1.0, 0.0, 1.0, 1.0), (200, 100)) == pytest.approx((-1.0, 0.0, 1.0, 1.0))
    assert it.export_extent((0.0, 0.0, 1.0, 1.0), (200, 100)) == pytest.approx((-0.5, 0.0, 1.5, 1.0))
    with pytest.raises(ValueError):
        it.export_extent((0.0, 1.0, 1.0, 0.0), (2, 1))


def test_the_uv_transform_puts_round_2s_uvs_on_the_export():
    su, ou, sv, ov = it.uv_transform(it.ASKED_BOX, it.export_extent(it.ASKED_BOX, it.NAIP_SIZE))
    assert (su, ou) == pytest.approx((1.0, 0.0), abs=1e-12)
    assert ov == pytest.approx((18.65 - 18.54) / 0.90)            # v = 0 is lat 18.54
    assert sv + ov == pytest.approx((18.65 - 17.86) / 0.90)       # v = 1 is lat 17.86
    assert sv == pytest.approx(0.68 / 0.90)
    # as built (no widening) the transform is the identity
    assert it.uv_transform(it.ASKED_BOX, it.ASKED_BOX) == pytest.approx((1.0, 0.0, 1.0, 0.0))


def test_geotiff_extent_reads_the_tags(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image, TiffImagePlugin
    info = TiffImagePlugin.ImageFileDirectory_v2()
    info[33550] = (0.003515625, 0.003515625, 0.0)
    info[33922] = (0.0, 0.0, 0.0, -67.32, 18.65, 0.0)
    path = tmp_path / "dem.tif"
    Image.new("F", (512, 256)).save(path, tiffinfo=info)
    assert it.geotiff_extent(path) == pytest.approx((-67.32, 17.75, -65.52, 18.65), abs=1e-9)
    bare = tmp_path / "bare.tif"
    Image.new("F", (4, 2)).save(bare)
    with pytest.raises(ValueError):
        it.geotiff_extent(bare)


def test_the_world_draws_the_photo_over_the_export_by_default():
    s = (MM / "godot" / "world.gd").read_text()
    assert re.search(r'^const ISLAND_TEXTURE := "export"', s, re.M)
    asked = [float(v) for v in re.search(r"^const PHOTO_LAT_ASKED := \[([\d.]+), ([\d.]+)\]", s, re.M).groups()]
    export = [float(v) for v in re.search(r"^const PHOTO_LAT_EXPORT := \[([\d.]+), ([\d.]+)\]", s, re.M).groups()]
    w, south, e, north = it.export_extent(it.ASKED_BOX, it.NAIP_SIZE)
    assert asked == [it.ASKED_BOX[3], it.ASKED_BOX[1]]
    assert export == pytest.approx([north, south], abs=1e-9)
    assert 'args.find("--island-texture")' in s and "photo = island_photo(" in s
    body = s[s.index("func island_photo"):s.index("func _process")]
    assert '"as-built"' in body and "uv1_scale" in body and "uv1_offset" in body
    assert 'check(not photo.begins_with("error")' in s          # the stream test fails if the photo was not found
