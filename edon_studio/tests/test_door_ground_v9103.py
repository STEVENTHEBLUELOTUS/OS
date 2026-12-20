"""V9.10.3 door ground (BLD-19, Steven's grade of V9.10.2: the ground at the doors reads as blue water).

Measured (BLD-19.w4 packet; no Godot run here): in the graded door render (interior_test.gd, i01_door_1920x1080.png)
the ground is the plate's NAIP photo (63,292 of 64,220 sampled ground pixels; luminance correlation 0.95 between the
render and the photo under it), lit by the blue sky alone: interior_test.gd hides the island, and Sigma's island holds
the world's only sun as its child. Linear gain rendered / photo (0.0730, 0.7567, 1.8368); 81% of those pixels are in
the README's water colour, 0% of the photo under them. In the world's light (w10_ponce_street, island shown, same
plate) the gain is (1.9027, 2.3561, 2.5521) and 24% of the plate's ground pixels are still in the water colour; 996 of
7,474 doors have Sigma's slate-blue road ribbon 1 m out.

The fix: the interior test keeps the island's sun (a copy outside the hidden island, off inside the cell), and every
door gets a paved apron on the plate in a stone colour that does not read as water in the world's light. These pins
fail on V9.10.2 / V9.10.3 Round 1's scripts; the Godot runs (interior test renders, stream test, slice check) are the
evidence still to be made.
"""
import re
from pathlib import Path

GODOT = Path(__file__).resolve().parent.parent / "map_maker" / "godot"
ROAD_Y = 0.09 * 2.5                        # Sigma's scan_tile(): road ribbons at 0.09 x TILE_SCALE above the tile node
ROAD_BLUE = (0.36, 0.40, 0.52)             # Sigma's scan_tile(): residential, living_street and pedestrian ribbons
SUN = (1.9027, 2.3561, 2.5521)             # linear gain rendered / albedo on the Ponce plate, island shown (w10)
SKY_ONLY = (0.0730, 0.7567, 1.8368)        # the same, island hidden (i01_door): no sun


def src(name):
    return (GODOT / name).read_text(encoding="utf-8")


def fn(text, name):
    a = text.find("\nfunc " + name + "(")
    assert a >= 0, name
    b = text.find("\nfunc ", a + 1)
    return text[a + 1:b + 1 if b >= 0 else len(text)]


def const(text, name):
    m = re.search(r"^const %s := ([0-9.]+)" % name, text, re.M)
    assert m, name
    return float(m.group(1))


def water(rgb):
    # the V9.10.2 README rule (section 2.2), 8-bit sRGB: the photo's no-data fill, or blue over red by 60 and green by 30
    r, g, b = (int(round(c)) for c in rgb)
    return (r, g, b) == (22, 110, 193) or (b - r >= 60 and b - g >= 30)


def blue_cast(rgb):
    r, g, b = (int(round(c)) for c in rgb)
    return b - r >= 25 and b - g >= 15


def shade(albedo, gain):
    # albedo (0..1 sRGB) through a measured per-channel linear gain, back to 8-bit sRGB
    out = []
    for c, k in zip(albedo, gain):
        lin = c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        v = min(1.0, lin * k)
        out.append(255.0 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055))
    return out


def test_the_interior_test_keeps_the_worlds_sun_outside():
    t = src("interior_test.gd")
    run = fn(t, "run")
    assert "w.island.visible = false" in run
    keep = run[run.find("w.island.visible = false"):run.find("w.streamer.enabled = false")]
    assert "for c in w.island.get_children():" in keep and "if c is DirectionalLight3D:" in keep
    assert "c.duplicate()" in keep and "add_child(sun)" in keep and "sun.global_transform = c.global_transform" in keep
    phys = fn(t, "_physics_process")
    i = phys.find('phase = "inside"')
    j = phys.find('phase = "back"')
    assert 0 <= i < j
    assert "_world_light(false)" in phys[i:j] and "_world_light(true)" in phys[j:]
    assert "s.visible = on" in fn(t, "_world_light")


def test_every_door_gets_an_apron_on_the_plate():
    ext = src("exterior_v2.gd")
    run = fn(ext, "run")
    assert "_door(dv, dn, dc, c0, tang, nrm, h)\n\t\t\t_apron(av, an, ac, c0, tang, nrm)\n" in run
    assert '"door_aprons_v2"' in run and "ai.visibility_range_end = DOOR_RANGE" in run
    assert '"door_aprons": av.size() / 6' in run
    plate_y = const(src("scan_tile_node.gd"), "PLATE_Y")
    assert const(ext, "PLATE_Y") == plate_y
    assert const(ext, "APRON_W") >= const(ext, "DOOR_W") + 0.08          # wider than the door's frame
    assert 0.0 < const(ext, "APRON_D") <= 0.5
    assert 0.0 < const(ext, "APRON_LIFT") and plate_y + const(ext, "APRON_LIFT") < ROAD_Y
    ap = fn(ext, "_apron")
    assert "maxf(c0.y, PLATE_Y) + APRON_LIFT" in ap
    assert "(t2 - t0).cross(t1 - t0).y < 0.0" in ap                    # faces up, as the parapet cap
    assert "an.append(Vector3.UP)" in ap and "ac.append(APRON_COLOUR)" in ap


def test_the_apron_does_not_read_as_water_in_the_worlds_light():
    m = re.search(r"^const APRON_COLOUR := Color\(([0-9.]+), ([0-9.]+), ([0-9.]+)\)", src("exterior_v2.gd"), re.M)
    assert m, "APRON_COLOUR"
    apron = tuple(float(g) for g in m.groups())
    lit = shade(apron, SUN)
    assert not water(lit) and not blue_cast(lit), lit
    # why both parts of the fix: Sigma's slate-blue ribbon keeps a blue cast in the world's light, and under the sky
    # alone (the island hidden) even the apron is drawn in the water colour
    assert blue_cast(shade(ROAD_BLUE, SUN))
    assert water(shade(apron, SKY_ONLY))
