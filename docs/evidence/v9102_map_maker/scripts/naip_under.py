# colour of the NAIP photo under each street item (scratch measurement)
import json, sys
import numpy as np
from PIL import Image
sys.path.insert(0, "/home/user/steventhebluelotus/os/edon_studio/map_maker")
import plate_trim as pt
S = 2.5
tex = sys.argv[1]; dump = sys.argv[2]; old = json.load(open(sys.argv[3]))
for t in ["vsj", "santurce", "ponce", "mayaguez"]:
    im = np.asarray(Image.open(f"{tex}/naip_{t}.png").convert("RGB")).astype(float)
    H, W, _ = im.shape
    gw, gh = old["tiles"][t]["plate"]["ground"]
    meta = json.load(open(f"{dump}/street_dump.json"))["tiles"][t]["street"]
    po = old["tiles"][t]["plate"]
    xs = -gw / 2 + (np.arange(po["nx"]) - po["m"][0]) * (gw / po["n"][0]); zs = -gh / 2 + (np.arange(po["nz"]) - po["m"][1]) * (gh / po["n"][1])
    class P: pass
    pl = pt.Plate.__new__(pt.Plate); pl.xs, pl.zs = xs, zs; pl.cx, pl.cz = xs[1]-xs[0], zs[1]-zs[0]; pl.f = np.array(po["f"]).reshape(po["nz"], po["nx"])
    for kind in ("trees", "cars", "lamps", "roads"):
        r = meta[kind]; xz = np.frombuffer(open(f"{dump}/{r['file']}", "rb").read(), "<f4").astype(float).reshape(-1, 2) / S
        per = r["per_item"]; c = xz.reshape(-1, per, 2).mean(1)
        inq = (np.abs(c[:, 0]) < gw / 2) & (np.abs(c[:, 1]) < gh / 2)
        u = np.clip(((c[:, 0] + gw / 2) / gw * W).astype(int), 0, W - 1); v = np.clip(((c[:, 1] + gh / 2) / gh * H).astype(int), 0, H - 1)
        rgb = im[v, u]
        # water: blue at least as strong as red and green, fairly dark
        water = inq & (rgb[:, 2] >= rgb[:, 0]) & (rgb[:, 2] + 8 >= rgb[:, 1]) & (rgb.mean(1) < 120)
        kept_old = np.array([pl.inside(np.array(it[:, 0]), np.array(it[:, 1])).all() for it in xz.reshape(-1, per, 2)])
        print(f"{t:9s} {kind:6s} items {len(c):5d} | in quad {inq.sum():5d} | water-like {water.sum():4d} | V9.10.1 kept {kept_old.sum():5d} | dropped {(~kept_old).sum():4d}: off quad {(~kept_old & ~inq).sum():4d}, water-like {(~kept_old & water).sum():4d}, land-like {(~kept_old & inq & ~water).sum():4d}")
