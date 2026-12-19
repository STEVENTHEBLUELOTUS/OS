# V9.10.1 (right column of v9101's tiles_before_after.jpg, same shot cameras) vs V9.10.2 (w02/w04/w06/w08 renders).
import sys
from PIL import Image, ImageDraw
old_sheet, rdir, out = sys.argv[1], sys.argv[2], sys.argv[3]
old = Image.open(old_sheet).convert("RGB")
W, H = 640, 360
tops = [62, 448, 834, 1220]            # image rows in the old sheet (header 62 px, 360 px image + 26 px label per row)
names = [("vsj", "w02_vsj_tile_in_place"), ("santurce", "w04_santurce_tile_in_place"),
         ("ponce", "w06_ponce_tile_in_place"), ("mayaguez", "w08_mayaguez_tile_in_place")]
sheet = Image.new("RGB", (2 * W, 40 + len(names) * (H + 26)), (20, 20, 20))
d = ImageDraw.Draw(sheet)
d.text((8, 12), "Same cameras: V9.10.1 plate trimmed to the buildings (left) vs V9.10.2 plate covering the street life, exterior v2 (right)", fill=(255, 255, 255))
for i, (t, n) in enumerate(names):
    y = 40 + i * (H + 26)
    sheet.paste(old.crop((640, tops[i], 1280, tops[i] + H)), (0, y))
    sheet.paste(Image.open(f"{rdir}/{n}.png").convert("RGB").resize((W, H), Image.LANCZOS), (W, y))
    d.text((8, y + H + 6), f"V9.10.1 {t}", fill=(255, 255, 255))
    d.text((W + 8, y + H + 6), f"V9.10.2 {t}", fill=(255, 255, 255))
sheet.save(out, quality=85)
print(out, sheet.size, old.size)
