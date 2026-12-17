"""Contact sheet: python3 -I sheet.py OUT.jpg COLS TITLE IMG=LABEL ... (thumbnails 640x360, JPEG q82)."""
import sys
from PIL import Image, ImageDraw, ImageFont
out, cols, title, items = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4:]
W, H, LAB, TOP = 640, 360, 26, 62
rows = -(-len(items) // cols)
sheet = Image.new("RGB", (cols * W, TOP + rows * (H + LAB)), (24, 24, 28))
d = ImageDraw.Draw(sheet)
try:
    f = ImageFont.truetype("DejaVuSans.ttf", 17); ft = ImageFont.truetype("DejaVuSans-Bold.ttf", 20)
except OSError:
    f = ft = ImageFont.load_default()
d.text((10, 9), title, fill=(240, 240, 240), font=ft)
for k, it in enumerate(items):
    path, label = it.split("=", 1)
    im = Image.open(path).convert("RGB")
    im.thumbnail((W, H), Image.LANCZOS)
    x, y = (k % cols) * W, TOP + (k // cols) * (H + LAB)
    sheet.paste(im, (x + (W - im.width) // 2, y))
    d.text((x + 8, y + H + 3), label, fill=(230, 230, 230), font=f)
sheet.save(out, "JPEG", quality=82, optimize=True)
print(out, sheet.size)
