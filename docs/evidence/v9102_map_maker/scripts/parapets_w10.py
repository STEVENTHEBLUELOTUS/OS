# Parapets, same camera (w10, Ponce street), all with round 2's photo so only the exterior changes: the clip's run (no
# parapets), the first close-out run (band and cap lighter than the tint), the second (darkened) and the final run (the
# walls' material on the plain top strip of each wall's atlas cell; the cap darkened).
#   python3 -I parapets_w10.py CLIP_W10.png FIRST_W10.png SECOND_W10.png FINAL_W10.png OUT.jpg
import sys
from PIL import Image, ImageDraw
paths, out = sys.argv[1:5], sys.argv[5]
labels = ["clip run: no parapets",
          "first close-out run: band and cap in the tint, lightened (pale rims)",
          "second close-out run: the tint darkened 15% / 30% (still pale rims: the wall's colour is the atlas's)",
          "final: the walls' material on the plain top strip of each wall's atlas cell; the cap darkened 30%"]
W, H = 816, 459
crop = (300, 400, 1500, 1075)                # the far roofs, where the rims showed
CW, CH = 816, 459
sheet = Image.new("RGB", (W + CW + 8, 40 + 4 * (H + 26)), (20, 20, 20))
d = ImageDraw.Draw(sheet)
d.text((8, 12), "Same camera (w10, Ponce street), round 2's photo in all four; right: the far roofs at 0.68 x",
       fill=(255, 255, 255))
for i, (p, t) in enumerate(zip(paths, labels)):
    y = 40 + i * (H + 26)
    im = Image.open(p).convert("RGB")
    sheet.paste(im.resize((W, H), Image.LANCZOS), (0, y))
    sheet.paste(im.crop(crop).resize((CW, CH), Image.LANCZOS), (W + 8, y))
    d.text((8, y + H + 6), t, fill=(255, 255, 255))
sheet.save(out, quality=85)
print(out, sheet.size)
