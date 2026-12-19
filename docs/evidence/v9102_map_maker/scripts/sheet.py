# Contact sheet: desktop renders in a 2-column grid on top, phone renders in a row below; each tile labelled.
import sys
from PIL import Image, ImageDraw
out, names, rdir = sys.argv[1], sys.argv[2].split(","), sys.argv[3]
DW, DH = 960, 540           # desktop tile (half of 1920x1080)
PW, PH = 195, 422           # phone tile (half of 390x844)
cols = 2
rows = (len(names) + cols - 1) // cols
W = DW * cols
H = DH * rows + PH + 30
sheet = Image.new("RGB", (W, H), (20, 20, 20))
d = ImageDraw.Draw(sheet)
for i, n in enumerate(names):
    im = Image.open(f"{rdir}/{n}_1920x1080.png").convert("RGB").resize((DW, DH), Image.LANCZOS)
    x, y = (i % cols) * DW, (i // cols) * DH
    sheet.paste(im, (x, y))
    d.rectangle([x, y, x + 300, y + 22], fill=(0, 0, 0))
    d.text((x + 6, y + 5), n + "  (1920x1080)", fill=(255, 255, 255))
y0 = DH * rows + 30
d.text((6, DH * rows + 8), "phone width 390x844 (same shots)", fill=(255, 255, 255))
for i, n in enumerate(names):
    im = Image.open(f"{rdir}/{n}_390x844.png").convert("RGB").resize((PW, PH), Image.LANCZOS)
    sheet.paste(im, (i * (PW + 8), y0))
sheet.save(out, quality=85)
print(out, sheet.size)
