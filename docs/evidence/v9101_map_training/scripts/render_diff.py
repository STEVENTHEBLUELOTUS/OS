"""python3 -I render_diff.py DIR_A DIR_B: share of differing pixels, and the share of those that are water-blue in A."""
import sys, os
import numpy as np
from PIL import Image
a_dir, b_dir = sys.argv[1], sys.argv[2]
for name in sorted(os.listdir(b_dir)):
    pa, pb = os.path.join(a_dir, name), os.path.join(b_dir, name)
    if not name.endswith(".png") or not os.path.exists(pa):
        continue
    A = np.asarray(Image.open(pa).convert("RGB")).astype(int)
    B = np.asarray(Image.open(pb).convert("RGB")).astype(int)
    if A.shape != B.shape:
        print(name, "size differs", A.shape, B.shape); continue
    d = np.abs(A - B).max(axis=2)
    diff = d > 0
    big = d > 24
    blue = (A[..., 2] > A[..., 0] + 40) & (A[..., 2] > 120)
    n = diff.sum()
    print(f"{name}: differing pixels {n / diff.size:.2%}, over 24 levels {big.sum() / diff.size:.2%}, "
          f"differing pixels that are blue in A {(diff & blue).sum() / max(n, 1):.1%}, max level diff {d.max()}")
