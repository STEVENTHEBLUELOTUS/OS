# Island photo, same cameras: round 2's drawing (--island-texture as-built, left) vs the photo over the USGS export's
# extent (the default, right). The renders come from the close-out's final run (run_closeout_final.sh).
#   python3 -I photo_tiles_ab.py AS_BUILT_RENDERS_DIR EXPORT_RENDERS_DIR OUT.jpg
import sys
from PIL import Image, ImageDraw
before, after, out = sys.argv[1], sys.argv[2], sys.argv[3]
W, H = 640, 360
names = [("Viejo San Juan", "w02_vsj_tile_in_place"), ("Santurce", "w04_santurce_tile_in_place"),
         ("Ponce", "w06_ponce_tile_in_place"), ("Mayaguez", "w08_mayaguez_tile_in_place"),
         ("island", "w01_island_overview")]
sheet = Image.new("RGB", (2 * W, 40 + len(names) * (H + 26)), (20, 20, 20))
d = ImageDraw.Draw(sheet)
d.text((8, 12), "Same cameras: the island photo as built (left) vs where the USGS export put it (right)",
       fill=(255, 255, 255))
for i, (t, n) in enumerate(names):
    y = 40 + i * (H + 26)
    for k, src in enumerate((before, after)):
        sheet.paste(Image.open(f"{src}/{n}.png").convert("RGB").resize((W, H), Image.LANCZOS), (k * W, y))
    d.text((8, y + H + 6), f"as built {t}", fill=(255, 255, 255))
    d.text((W + 8, y + H + 6), f"re-registered {t}", fill=(255, 255, 255))
sheet.save(out, quality=85)
print(out, sheet.size)
