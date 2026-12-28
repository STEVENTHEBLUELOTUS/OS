#!/usr/bin/env python3
"""The island's roads (V9.13, island loop 3): Puerto Rico's real road lines turned into one network the game can use.

At 0.06 scale the two sides of a motorway are 1 m apart and an interchange is 15 m across: drawn as they are, the lines are
a tangle no car fits. network() draws every class of road as wide as the game needs it, closes what is left between, and
takes the middle lines back out: one road where several ran side by side, one junction where ramps met.

  island_roads.py fetch DIR                 Puerto Rico's road segments out of Overture Maps (43 MB by range requests)
  island_roads.py lines DIR                 DIR/roads.npz: the lines of the classes used, in game metres

Source: Overture Maps Foundation, transportation theme (OpenStreetMap contributors, ODbL). fetch and lines need pyarrow and
fsspec; everything else numpy and scipy."""
from __future__ import annotations

import argparse
import json
import math
import re
import struct
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

HOST = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
RELEASE = "2026-12-16.0"
BOX = (-67.98, 17.85, -65.18, 18.56)               # lon, lat: Mona is left out
FILE = "overture_segments.parquet"
CREDIT = "Roads: Overture Maps Foundation " + RELEASE + ", (c) OpenStreetMap contributors (ODbL)"

AUTOPISTA, PRIMARIA, TERCIARIA, CALLE = range(4)
KINDS = ["autopista", "primaria", "terciaria", "calle"]
WIDTH = [14.0, 8.4, 6.8, 6.4]                      # paved, metres
OF_CLASS = {"motorway": AUTOPISTA, "trunk": AUTOPISTA, "primary": PRIMARIA, "secondary": PRIMARIA, "tertiary": TERCIARIA}
REACH = [6.0, 5.0, 4.5]                            # each class drawn this far to either side before what is between closes
PX = 2.0                                           # metres a pixel, where the lines are merged
RING = 6.2                                         # a ring road's middle, metres from the scan city it goes round
STEP = 4.0                                         # metres between a road's stations
GRADE = [0.16, 0.24, 0.30, 0.20]                   # steepest a road of each kind climbs ...
STEEP = [0.27, 0.30, 0.34, 0.27]                   # ... and where it would else run OFF metres under or over its hill
OFF = 8.0
SOFT = [14.0, 9.0, 7.5, 6.0]                       # metres its bends are rounded over
TIGHT = [13.0, 8.5, 7.5, 7.0]                      # no bend is tighter than this
TURN = [15.0, 10.0, 8.5, 8.0]                      # radius of a hairpin, metres
SHOULDER, SKIRT = 1.2, 2.2                         # metres past the pavement: gravel, then a face down into the ground
UNDER = 0.18                                       # the graded ground lies this far under the pavement
FLAT = 3.2                                         # metres past the pavement the ground is graded level
BANK = math.tan(math.radians(38.0))                # cuts and fills beside it
CLEAR = 1.7                                        # a deck's top over the water it crosses, at least
DRY = 1.0                                          # and any road over the sea
BLOCK = 1800.0                                     # m2: a smaller block between roads is closed
STUB = (45.0, 45.0, 45.0)                          # metres: a dead end shorter than this leads nowhere (by kind, 2 = the rest)


# ---------------------------------------------------------------------------------------------- the source
def fetch(folder) -> Path:
    """The road segments whose box meets the island's, by range requests on the few row groups that hold them."""
    import concurrent.futures as cf

    import fsspec
    import pyarrow as pa
    import pyarrow.parquet as pq
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    out = d / FILE
    if out.is_file():
        return out
    url = f"{HOST}?list-type=2&prefix=release/{RELEASE}/theme=transportation/type=segment/&max-keys=1000"
    keys = re.findall(r"<Key>([^<]+)</Key>", urllib.request.urlopen(url, timeout=60).read().decode())
    fs = fsspec.filesystem("https")

    def groups(k):
        for a in range(4):
            try:
                m = pq.ParquetFile(fs.open(HOST + k, block_size=1 << 20)).metadata
                break
            except Exception:
                if a == 3:
                    raise
                time.sleep(1 + a)
        ix = {m.row_group(0).column(c).path_in_schema: c for c in range(m.num_columns)}
        hit = []
        for g in range(m.num_row_groups):
            s = {n: m.row_group(g).column(ix["bbox." + n]).statistics for n in ("xmin", "xmax", "ymin", "ymax")}
            if s["xmin"].min <= BOX[2] and s["xmax"].max >= BOX[0] and s["ymin"].min <= BOX[3] and s["ymax"].max >= BOX[1]:
                hit.append(g)
        return k, hit
    with cf.ThreadPoolExecutor(24) as ex:
        hits = [(k, g) for k, g in ex.map(groups, keys) if g]
    tabs = []
    for k, g in hits:
        tb = pq.ParquetFile(fs.open(HOST + k, block_size=8 << 20), pre_buffer=True).read_row_groups(
            g, columns=["id", "geometry", "subtype", "class", "names", "routes", "road_flags", "bbox"])
        b = tb["bbox"].combine_chunks()
        x0, x1, y0, y1 = (b.field(n).to_numpy(zero_copy_only=False) for n in ("xmin", "xmax", "ymin", "ymax"))
        tabs.append(tb.filter(pa.array((x0 <= BOX[2]) & (x1 >= BOX[0]) & (y0 <= BOX[3]) & (y1 >= BOX[1]))))
    pq.write_table(pa.concat_tables(tabs, promote_options="default"), out, compression="zstd")
    return out


def _wkb(b):
    e = "<" if b[0] == 1 else ">"
    kind, n = struct.unpack(e + "II", b[1:9])
    if kind % 1000 != 2:
        raise ValueError(f"not a line: WKB type {kind}")
    return np.frombuffer(b, e + "f8", offset=9).reshape(n, -1)[:, :2]


def lines(folder) -> dict:
    """The lines of the classes used, in game metres (x east, z south): xz, start of each, its class, its route number."""
    import pyarrow.parquet as pq

    from island_terrain import LAT0, LON0, M_PER_DEG_LAT, M_PER_DEG_LON, SCALE
    d = Path(folder)
    t = pq.read_table(d / FILE, columns=["geometry", "class", "subtype", "routes", "names"])
    xz, at, kind, ref, name = [], [0], [], [], []
    k = np.array([M_PER_DEG_LON * SCALE, -M_PER_DEG_LAT * SCALE])
    for g, c, s, r, n in zip(*(t[q].to_pylist() for q in ("geometry", "class", "subtype", "routes", "names"))):
        if s != "road" or c not in OF_CLASS:
            continue
        p = (_wkb(g) - [LON0, LAT0]) * k
        xz.append(p)
        at.append(at[-1] + len(p))
        kind.append(OF_CLASS[c])
        ref.append(next((q["ref"] for q in r or [] if q.get("ref")), ""))
        name.append((n or {}).get("primary") or "")
    out = {"xz": np.concatenate(xz).astype(np.float32), "at": np.array(at, np.int64), "kind": np.array(kind, np.uint8),
           "ref": np.array(ref), "name": np.array(name)}
    np.savez_compressed(d / "roads.npz", **out)
    return out


_NUMBER = re.compile(r"(?:\bPR|\bCarr(?:etera|\.)?|\bRuta)(?:\s+Estatal)?[\s.-]*0*(\d{1,4}R?)(?!\w)|^\s*0*(\d{1,4}R?)\s*$", re.I)


def _number(text) -> str:
    """The route number in a reference or a road's name ("PR-129", "2", "Carretera 157", "PR-167R": a branch), "" if none."""
    m = _NUMBER.search(str(text).split(";")[0].strip())
    return (m.group(1) or m.group(2)).upper() if m else ""


def numbers(src):
    """Every line's route number and name: its own reference's number, else its name's, else the one the numbered lines of
    its name carry, where these are a third of all with that name and nine tenths of them agree (the Ruta Panoramica is one
    name over some forty routes)."""
    ref, name = src.get("ref"), src.get("name")
    n = len(src["at"]) - 1
    if ref is None or name is None:
        return [""] * n, [""] * n
    name = [str(q) for q in name]
    num = [_number(r) or _number(q) for r, q in zip(ref, name)]
    ln = [_len(src["xz"][a:b]) for a, b in zip(src["at"][:-1], src["at"][1:])]
    of = {}
    for q, r, w in zip(name, num, ln):
        if q:
            c = of.setdefault(q, {})
            c[r] = c.get(r, 0.0) + w
    for q, c in of.items():
        whole, r = sum(c.values()), max((r for r in c if r), key=c.get, default="")
        with_one = whole - c.get("", 0.0)
        of[q] = r if r and with_one >= whole / 3 and c[r] >= 0.9 * with_one else ""
    return [r or of.get(q, "") for q, r in zip(name, num)], name


def call(net, src, near=14.0, far=26.0, share=0.3):
    """Each road's route number and name: those of the source's lines beside it, the best class first (a motorway and the
    road along it are one road here), if `share` of its length has them."""
    from scipy.spatial import cKDTree
    num, name = numbers(src)
    P, of = [], []
    for k, (a, b) in enumerate(zip(src["at"][:-1], src["at"][1:])):
        q = _even(src["xz"][a:b], 5.0)
        P.append(q)
        of.append(np.full(len(q), k))
    P, of = np.concatenate(P), np.concatenate(of)
    tree = cKDTree(P)
    for e in net.edges:
        q = _even(e["p"][:, :2], 5.0)
        votes = ({}, {})
        for p in q:
            i = tree.query_ball_point(p, near) or tree.query_ball_point(p, far)
            if not i:
                continue
            d = np.hypot(*(P[i] - p).T)
            k = of[i[int(np.lexsort((d, src["kind"][of[i]]))[0])]]
            for v, t in zip(votes, (num[k], name[k])):
                v[t] = v.get(t, 0) + 1
        for v, key in zip(votes, ("ref", "name")):
            v.pop("", None)
            t = max(v, key=v.get) if v else ""
            e[key] = t if t and v[t] >= share * len(q) else ""


# ---------------------------------------------------------------------------------------------- lines into one network
def _thin_table():
    """Zhang and Suen's rule for every ring of eight neighbours, for both half steps."""
    t = np.zeros((2, 256), bool)
    for c in range(256):
        p = [(c >> k) & 1 for k in range(8)]                # N, NE, E, SE, S, SW, W, NW
        b, a = sum(p), sum(p[k] == 0 and p[(k + 1) % 8] == 1 for k in range(8))
        n, e, s, w = p[0], p[2], p[4], p[6]
        if 2 <= b <= 6 and a == 1:
            t[0, c] = n * e * s == 0 and e * s * w == 0
            t[1, c] = n * e * w == 0 and n * s * w == 0
    return t


def thin(mask):
    """The middle lines of a mask, one pixel wide, joined as the mask is."""
    m = np.pad(np.asarray(mask, np.uint8), 1)
    table = _thin_table()
    ring = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]
    w = m.shape[1]
    f = m.ravel()
    live = np.flatnonzero(f)                                # only what is left is looked at again
    while True:
        gone = 0
        for half in table:
            c = np.zeros(len(live), np.int64)
            for k, (dj, di) in enumerate(ring):
                c |= f[live + dj * w + di].astype(np.int64) << k
            off = half[c]
            f[live[off]] = 0
            live = live[~off]
            gone += int(off.sum())
        if not gone:
            break
    # corners the rule leaves: a pixel whose neighbours are joined without it
    for q in live.tolist():
        n, e, s, o = f[q - w], f[q + 1], f[q + w], f[q - 1]
        if (n and e and not f[q + w - 1]) or (e and s and not f[q - w - 1]) or (s and o and not f[q - w + 1]) or (o and n and not f[q + w + 1]):
            if n + e + s + o == 2:
                f[q] = 0
    return f.reshape(m.shape)[1:-1, 1:-1].astype(bool)


def trace(sk):
    """The lines of a one pixel wide mask as a graph: nodes [j, i] and edges (node, node, pixels [j, i] from end to end)."""
    from scipy import ndimage as ndi
    m = np.pad(np.asarray(sk, bool), 1)
    w = m.shape[1]
    nb = [-w - 1, -w, -w + 1, -1, 1, w - 1, w, w + 1]
    f = m.ravel()
    px = np.flatnonzero(f)
    deg = sum(f[px + o].astype(int) for o in nb)
    isnode = np.zeros(f.shape, bool)
    isnode[px[deg != 2]] = True
    lab, n = ndi.label(isnode.reshape(m.shape), structure=np.ones((3, 3)))
    lab = lab.ravel()
    seen = np.zeros(f.shape, bool)
    edges = []

    def walk(start, q):
        run = [start, q]
        seen[q] = True
        while True:
            nxt = [q + o for o in nb if f[q + o] and q + o != run[-2]]
            end = [r for r in nxt if lab[r] and not (len(run) == 2 and lab[r] == lab[start])]
            if end:
                return run + [end[0]]
            nxt = [r for r in nxt if not seen[r] and not lab[r]]
            if not nxt:
                back = [q + o for o in nb if lab[q + o]]
                return run + back[:1]
            q = nxt[0]
            run.append(q)
            seen[q] = True
    for p in px[isnode[px]].tolist():
        for o in nb:
            q = p + o
            if f[q] and not lab[q] and not seen[q]:
                edges.append(walk(p, q))
    for p in px.tolist():                                   # rings with no node on them
        if not seen[p] and not lab[p]:
            n += 1
            lab[p] = n
            q = next(p + o for o in nb if f[p + o])
            edges.append(walk(p, q))
    pos = np.zeros((n + 1, 2))
    cnt = np.zeros(n + 1)
    on = np.flatnonzero(lab)
    np.add.at(pos, lab[on], np.stack([on // w - 1, on % w - 1], 1))
    np.add.at(cnt, lab[on], 1)
    pos = pos[1:] / cnt[1:, None]
    out = []
    for r in edges:
        a, b = lab[r[0]] - 1, lab[r[-1]] - 1
        if b < 0:
            continue
        q = np.array([[c // w - 1, c % w - 1] for c in r], float)
        q[0], q[-1] = pos[a], pos[b]
        out.append((int(a), int(b), q))
    return pos, out


def _drawn(xz, at, pick, shape, x0, z0, px):
    from PIL import Image, ImageDraw
    im = Image.new("1", (shape[1], shape[0]))
    d = ImageDraw.Draw(im)
    for k in np.flatnonzero(pick):
        p = (xz[at[k]:at[k + 1]] - [x0, z0]) / px - 0.5
        d.line([tuple(q) for q in p.tolist()], fill=1)
    return np.asarray(im)


class Net:
    """Roads: nodes [x, z] and edges {a, b, kind, p: points [x, z] from a to b}."""

    def __init__(self, nodes, edges):
        self.nodes, self.edges = np.asarray(nodes, float).reshape(-1, 2), edges

    def degree(self):
        d = np.zeros(len(self.nodes), int)
        for e in self.edges:
            d[e["a"]] += 1
            d[e["b"]] += 1
        return d

    def length(self, kind=None):
        return sum(_len(e["p"]) for e in self.edges if kind is None or e["kind"] == kind)

    def joined(self):
        """Which part of the network each node belongs to."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        n = len(self.nodes)
        a, b = np.array([e["a"] for e in self.edges], int), np.array([e["b"] for e in self.edges], int)
        return connected_components(coo_matrix((np.ones(len(a)), (a, b)), (n, n)), directed=False)[1]

    def tidy(self, stub=(0.0, 0.0, 45.0), keep=()):
        """Dead ends shorter than `stub` (by kind) go, nodes two roads of one kind pass through too: again until none."""
        keep = set(keep)
        while True:
            d = self.degree()
            n = len(self.edges)
            self.edges = [e for e in self.edges if not (min(d[e["a"]], d[e["b"]]) == 1 and e["a"] != e["b"]
                          and (e["a"] if d[e["a"]] == 1 else e["b"]) not in keep and _len(e["p"]) < stub[min(e["kind"], 2)])]
            self.edges = [e for e in self.edges if e["a"] != e["b"] or _len(e["p"]) > 60]
            if len(self.edges) == n and not self._through(keep):
                break
        used = np.unique([q for e in self.edges for q in (e["a"], e["b"])]).astype(int)
        new = np.full(len(self.nodes), -1)
        new[used] = np.arange(len(used))
        self.nodes = self.nodes[used]
        for e in self.edges:
            e["a"], e["b"] = int(new[e["a"]]), int(new[e["b"]])
        return new

    def _through(self, keep):
        at = {}
        for k, e in enumerate(self.edges):
            at.setdefault(e["a"], []).append(k)
            at.setdefault(e["b"], []).append(k)
        done = 0
        gone = set()
        for n, ks in at.items():
            if len(ks) != 2 or ks[0] == ks[1] or n in keep:
                continue
            i, j = ks
            while i in gone:
                i = self._into[i]
            while j in gone:
                j = self._into[j]
            if i == j or self.edges[i]["kind"] != self.edges[j]["kind"]:
                continue
            a, b = self.edges[i], self.edges[j]
            p = a["p"] if a["b"] == n else a["p"][::-1]
            q = b["p"] if b["a"] == n else b["p"][::-1]
            first, last = (a["a"] if a["b"] == n else a["b"]), (b["b"] if b["a"] == n else b["a"])
            long = a if _len(a["p"]) >= _len(b["p"]) else b      # the longer one's number and name
            self.edges[i] = {**a, **{t: long[t] for t in ("ref", "name") if t in long}, "a": first, "b": last, "p": np.concatenate([p, q[1:]])}
            gone.add(j)
            self._into = getattr(self, "_into", {})
            self._into[j] = i
            done += 1
        self.edges = [e for k, e in enumerate(self.edges) if k not in gone]
        self._into = {}
        return done


def _len(p):
    return float(np.hypot(*np.diff(np.asarray(p), axis=0).T).sum())


def network(src, x0, z0, nx, nz, cell, core=None, px=PX, block=BLOCK, log=lambda *a: None) -> Net:
    """One network out of the source's lines: merged where they run side by side, its junctions at the middles. core:
    metres to the scan cities on the same pixels: nothing runs inside them, a ring road goes round each."""
    from scipy import ndimage as ndi
    shape = (int(round((nz - 1) * cell / px)), int(round((nx - 1) * cell / px)))
    drawn = [_drawn(src["xz"], src["at"], src["kind"] == k, shape, x0, z0, px).copy() for k in range(3)]
    if core is not None:
        for d in drawn:
            d &= core > RING
        drawn[PRIMARIA] |= np.abs(core - RING) <= 0.75 * px
    near = [ndi.distance_transform_edt(~d) * px if d.any() else np.full(shape, 1e6) for d in drawn]
    on = np.zeros(shape, bool)
    for k in range(3):
        on |= near[k] <= REACH[k]
    lab, n = ndi.label(~on)
    size = np.bincount(lab.ravel(), minlength=n + 1) * px * px
    size[0] = 0
    on |= (size[lab] < block) & (lab > 0)
    log("drawn", round(float(on.mean()), 4))
    pos, edges = trace(thin(on))
    log("traced", len(pos), "nodes", len(edges), "edges")
    out = []
    for a, b, q in edges:
        j, i = np.rint(q).astype(int).T
        kind = TERCIARIA
        for k in (AUTOPISTA, PRIMARIA):
            if (near[k][j, i] <= REACH[k] + 5.0).mean() >= 0.6:
                kind = k
                break
        if core is not None and (np.abs(core[j, i] - RING) < 4.0).mean() > 0.7:
            kind = PRIMARIA                                 # one road all round, not a motorway where one ran beside it
        out.append({"a": a, "b": b, "kind": kind, "p": np.stack([x0 + (q[:, 1] + 0.5) * px, z0 + (q[:, 0] + 0.5) * px], 1)})
    return Net(np.stack([x0 + (pos[:, 1] + 0.5) * px, z0 + (pos[:, 0] + 0.5) * px], 1), out)


# ---------------------------------------------------------------------------------------------- the network on the ground
def _even(p, step=STEP):
    """The line's points, evenly spaced, about `step` apart, both ends kept."""
    p = np.asarray(p, float)
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))])
    n = max(int(round(s[-1] / step)), 1)
    t = np.linspace(0, s[-1], n + 1)
    return np.stack([np.interp(t, s, p[:, k]) for k in range(p.shape[1])], 1)


def _spaced(p, a, b, step=STEP):
    """The line's points about `step` apart with one exactly `a` metres from its start and one `b` metres from its end."""
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p[:, :2], axis=0).T))])
    marks = [0.0] + [q for q in (a, s[-1] - b) if 0.05 < q < s[-1] - 0.05] + [s[-1]]
    t = [np.zeros(1)]
    for q, r in zip(marks[:-1], marks[1:]):
        t.append(np.linspace(q, r, max(int(round((r - q) / step)), 1) + 1)[1:])
    t = np.concatenate(t)
    return np.stack([np.interp(t, s, p[:, k]) for k in range(p.shape[1])], 1)


def _soft(p, sigma):
    """The line with its bends rounded over `sigma` metres, both ends where they were."""
    from scipy import ndimage as ndi
    q = _even(p, 1.5)
    n = len(q)
    if n < 5:
        return q
    m = min(n - 1, int(4 * sigma / 1.5) + 1)
    r = np.concatenate([2 * q[0] - q[m:0:-1], q, 2 * q[-1] - q[-2:-m - 2:-1]])
    r = ndi.gaussian_filter1d(r, sigma / 1.5, axis=0)[m:m + n]
    r[0], r[-1] = q[0], q[-1]
    return r


def _fillet(p, radius):
    """The line with each corner turned into an arc of that radius, or as wide a one as its two sides have room for."""
    p = np.asarray(p, float)
    keep = [0]
    for k in range(1, len(p) - 1):                          # points on a straight line are no corners
        a, b = p[k] - p[keep[-1]], p[k + 1] - p[k]
        if abs(a[0] * b[1] - a[1] * b[0]) > 0.02 * np.hypot(*a) * np.hypot(*b) or a @ b < 0:
            keep.append(k)
    p = p[keep + [len(p) - 1]]
    if len(p) < 3:
        return p
    ln = np.hypot(*np.diff(p, axis=0).T)
    out = [p[:1]]
    for k in range(1, len(p) - 1):
        u, v = (p[k] - p[k - 1]) / max(ln[k - 1], 1e-9), (p[k + 1] - p[k]) / max(ln[k], 1e-9)
        th = math.acos(float(np.clip(u @ v, -1, 1)))
        room = min(ln[k - 1] * (1.0 if k == 1 else 0.5), ln[k] * (1.0 if k == len(p) - 2 else 0.5)) * 0.98
        t = min(radius * math.tan(min(th, 3.0) / 2), room)
        r = t / math.tan(min(th, 3.0) / 2)
        n = max(2, int(math.ceil(r * th / 1.5)) + 1)
        side = 1.0 if u[0] * v[1] - u[1] * v[0] >= 0 else -1.0
        c = p[k] - u * t + side * r * np.array([-u[1], u[0]])
        a = np.linspace(0, th, n) * side
        w = p[k] - u * t - c
        out.append(c + np.stack([np.cos(a) * w[0] - np.sin(a) * w[1], np.sin(a) * w[0] + np.cos(a) * w[1]], 1))
    return np.concatenate(out + [p[-1:]])


def _radius(p, k):
    """The radius of the circle through each point and the two k points before and after it; inf at the ends."""
    r = np.full(len(p), np.inf)
    if len(p) > 2 * k:
        a, b, c = p[:-2 * k], p[k:-k], p[2 * k:]
        x = np.abs((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0])
        r[k:-k] = np.hypot(*(b - a).T) * np.hypot(*(c - b).T) * np.hypot(*(c - a).T) / np.maximum(2 * x, 1e-9)
    return r


def _round_off(p, radius, passes=240):
    """The line pulled straighter where it turns tighter than `radius`, until it does not; the rest, and its ends, stay."""
    q = _even(p, 2.0)
    done = 0
    for done in range(passes):
        t = np.flatnonzero(_radius(q, 2) < radius)
        if not len(t):
            break
        m = np.zeros(len(q), bool)
        for o in range(-5, 6):
            m[np.clip(t + o, 0, len(q) - 1)] = True
        m[[0, -1]] = False
        i = np.flatnonzero(m)
        lo, hi = np.maximum(i - 3, 0), np.minimum(i + 3, len(q) - 1)
        q[i] = 0.4 * q[i] + 0.3 * (q[lo] + q[hi])
        q = _even(q, 2.0)
    return q if done else p


def contract(net: Net, short=13.0) -> Net:
    """Junctions nearer to each other than a road is wide become one."""
    parent = np.arange(len(net.nodes))

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    w = net.degree().astype(float)
    pos = net.nodes * w[:, None]
    for e in sorted(net.edges, key=lambda e: _len(e["p"])):
        a, b = root(e["a"]), root(e["b"])
        if a == b:
            continue
        gap = np.hypot(*(pos[a] / w[a] - pos[b] / w[b]))
        if gap < short + (3.0 if e["kind"] == AUTOPISTA else 0.0) and _len(e["p"]) < 2.2 * short:
            parent[b] = a
            pos[a] += pos[b]
            w[a] += w[b]
    at = np.array([root(a) for a in range(len(parent))])
    nodes = pos / np.maximum(w, 1e-9)[:, None]
    out, seen = [], {}
    for e in net.edges:
        a, b = int(at[e["a"]]), int(at[e["b"]])
        l = _len(e["p"])
        if a == b and l < 6 * short:
            continue
        p = np.array(e["p"], float)
        p[0], p[-1] = nodes[a], nodes[b]
        k = (min(a, b), max(a, b))
        twin = seen.get(k)
        if twin is not None and max(l, _len(out[twin]["p"])) < 1.4 * np.hypot(*(nodes[a] - nodes[b])) + 20:
            if e["kind"] < out[twin]["kind"]:                # two roads side by side between the same two junctions
                out[twin]["kind"] = e["kind"]
            continue
        seen[k] = len(out)
        out.append({**e, "a": a, "b": b, "p": p})
    n = Net(nodes, out)
    n.tidy(stub=(0, 0, 0))
    return n


WAYS = [(0, 1), (1, 0), (1, 1), (1, -1), (1, 2), (2, 1), (1, -2), (2, -1)]


def _path(a, b, guide, y, cost, cell, reach):
    """The cheapest way over the ground from grid point a to b ([j, i]) near a guide line: short, close to the guide, no
    steeper than it must be, along the slope and not across it, over water only straight across."""
    from scipy import ndimage as ndi
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    r = int(math.ceil(reach / cell))
    lo = np.maximum(np.minimum(guide.min(0), np.minimum(a, b)).astype(int) - r, 0)
    hi = np.minimum(np.maximum(guide.max(0), np.maximum(a, b)).astype(int) + r + 2, y.shape)
    w = np.ones(hi - lo, bool)
    g = np.rint(guide - lo).astype(int)
    w[g[:, 0], g[:, 1]] = False
    d = ndi.distance_transform_edt(w) * cell
    c = cost[lo[0]:hi[0], lo[1]:hi[1]] + 0.0008 * d * d
    h = y[lo[0]:hi[0], lo[1]:hi[1]]
    on = (d <= reach) & (c < 500)
    on[tuple(a - lo)] = on[tuple(b - lo)] = True
    ix = np.full(on.shape, -1)
    ix[on] = np.arange(on.sum())
    I, J, V = [], [], []
    for dj, di in WAYS:
        s = (slice(0, on.shape[0] - dj), slice(max(-di, 0), on.shape[1] - max(di, 0)))
        t = (slice(dj, on.shape[0]), slice(max(di, 0), on.shape[1] - max(-di, 0)))
        m = on[s] & on[t]
        l = cell * math.hypot(dj, di)
        up = np.abs(h[s] - h[t])[m] / l
        I.append(ix[s][m])
        J.append(ix[t][m])
        V.append(l * (1 + 0.5 * (c[s] + c[t])[m] + 40 * np.maximum(up - 0.08, 0) ** 2))
    n = int(on.sum())
    m = coo_matrix((np.concatenate(V), (np.concatenate(I), np.concatenate(J))), (n, n)).tocsr()
    s, e = int(ix[tuple(a - lo)]), int(ix[tuple(b - lo)])
    far, prev = dijkstra(m, directed=False, indices=s, return_predecessors=True)
    if not np.isfinite(far[e]):
        return None
    run = [e]
    while run[-1] != s:
        run.append(int(prev[run[-1]]))
    jj, ii = np.nonzero(on)
    q = np.array(run[::-1])
    return np.stack([jj[q] + lo[0], ii[q] + lo[1]], 1)


def _simple(p, tol):
    """Douglas and Peucker's line: the fewest of its points that stay within `tol` of it."""
    keep = np.zeros(len(p), bool)
    keep[[0, -1]] = True
    todo = [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        u = p[b] - p[a]
        l = np.hypot(*u)
        q = p[a + 1:b] - p[a]
        d = np.abs(q[:, 0] * u[1] - q[:, 1] * u[0]) / l if l > 1e-6 else np.hypot(*q.T)
        k = int(d.argmax())
        if d[k] > tol:
            keep[a + 1 + k] = True
            todo += [(a, a + 1 + k), (a + 1 + k, b)]
    return p[keep]


def through(net: Net, reach=44.0, sharp=24.0, only=None):
    """The main road runs through each junction without a kink: its two sides are laid as one line and the junction, with
    the other roads that end there, moves onto it. Returns how many junctions had one."""
    at = {}
    for k, e in enumerate(net.edges):
        if e["a"] != e["b"]:
            at.setdefault(e["a"], []).append((k, 0))
            at.setdefault(e["b"], []).append((k, 1))
    done = 0
    for n, ends in at.items():
        if len(ends) < 2 or (only is not None and n not in only):
            continue
        arm = []
        for k, side in ends:
            e = net.edges[k]
            p = e["p"][::-1] if side else e["p"]
            s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
            far = min(reach, 0.45 * s[-1])
            m = int(np.searchsorted(s, far))
            u = p[min(int(np.searchsorted(s, min(14.0, far))), len(p) - 1)] - p[0]
            arm.append((p, m, u / max(np.hypot(*u), 1e-9), e["kind"], bool(e.get("ring")), far))
        best = None
        for i in range(len(arm)):
            for j in range(i + 1, len(arm)):
                turn = math.degrees(math.acos(float(np.clip(-arm[i][2] @ arm[j][2], -1, 1))))
                rank = (not (arm[i][4] and arm[j][4]), max(arm[i][3], arm[j][3]), turn)
                if best is None or rank < best[0]:
                    best = (rank, i, j, turn)
        _, i, j, turn = best
        if turn < sharp or arm[i][4] or arm[j][4] or min(arm[i][5], arm[j][5]) < 9.0:
            continue
        a, b = arm[i], arm[j]
        line = np.concatenate([a[0][a[1]::-1], b[0][1:b[1] + 1]])
        r = TURN[min(a[3], b[3])] * 1.4
        line = _soft(_fillet(_simple(line, 2.0), r), 2.5)
        o = a[0][0]
        k0 = int(np.hypot(*(line - o).T).argmin())
        if k0 < 2 or k0 > len(line) - 3:
            continue
        spot = line[k0].copy()
        new = {i: np.concatenate([line[k0::-1], a[0][a[1] + 1:]]), j: np.concatenate([line[k0:], b[0][b[1] + 1:]])}
        for q in range(len(arm)):                           # the others: bent over to the junction's new place
            if q not in (i, j):
                p, m = arm[q][0].copy(), max(arm[q][1], 1)
                s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p[:m + 1], axis=0).T))])
                f = (1 - s / max(s[-1], 1e-9)) ** 2
                p[:m + 1] += (spot - o) * f[:, None]
                new[q] = p
        for q, (k, side) in enumerate(ends):
            p = _even(_round_off(new[q], TIGHT[net.edges[k]["kind"]]))
            net.edges[k]["p"] = p[::-1].copy() if side else p
        net.nodes[n] = spot
        done += 1
    return done


def _bent(p, spot, reach=30.0):
    """The line with its start moved to `spot`, the first `reach` metres (or nearly half of it) bent over to it."""
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    f = np.clip(1 - s / max(min(reach, 0.45 * s[-1]), 1e-9), 0, 1)
    return p + (np.asarray(spot) - p[0]) * (f * f * (3 - 2 * f))[:, None]


def merge_near(net: Net, most=40.0, share=0.92, rounds=6):
    """Junctions so near each other that their crossings would overlap become one: the road between them goes, the other
    roads bend over to the middle (to the ring's own junction where one of the two is on a ring road). Returns how many."""
    done = 0
    for _ in range(rounds):
        need = mouths(net, most, cut=False)
        ln = np.array([_len(e["p"]) for e in net.edges])
        deg = net.degree()
        ring = {n for e in net.edges if e.get("ring") for n in (e["a"], e["b"])}
        busy, gone = set(), set()
        at = {}
        for k, e in enumerate(net.edges):
            at.setdefault(e["a"], []).append((k, 0))
            at.setdefault(e["b"], []).append((k, 1))
        for k in np.argsort(ln):
            e = net.edges[k]
            a, b = e["a"], e["b"]
            if a == b or need[k].sum() <= share * ln[k] or a in busy or b in busy:
                continue
            w = np.array([deg[a] + 1e3 * (a in ring), deg[b] + 1e3 * (b in ring)], float)
            if min(w) > 1e3:
                w = np.array([deg[a], deg[b]], float)
            spot = (net.nodes[a] * w[0] + net.nodes[b] * w[1]) / w.sum() if max(w) < 1e3 else net.nodes[a if w[0] > w[1] else b].copy()
            gone.add(int(k))
            for n in (a, b):
                busy.add(n)
                for q, side in at[n]:
                    if q in gone:
                        continue
                    f = net.edges[q]
                    busy.update((f["a"], f["b"]))
                    p = _bent(f["p"][::-1] if side else f["p"], spot)
                    p = _even(_round_off(p, TIGHT[f["kind"]]))
                    f["p"] = p[::-1].copy() if side else p
                    f["b" if side else "a"] = a
            net.nodes[a] = spot
            done += 1
        if not gone:
            break
        out, seen = [], {}
        for k, e in enumerate(net.edges):
            if k in gone or (e["a"] == e["b"] and _len(e["p"]) < 70):
                continue
            key = (min(e["a"], e["b"]), max(e["a"], e["b"]))
            twin = seen.get(key)
            if twin is not None and _beside(e["p"], out[twin]["p"]):
                out[twin]["kind"] = min(out[twin]["kind"], e["kind"])
                continue
            seen[key] = len(out)
            out.append(e)
        net.edges = out
        net.tidy(stub=(0, 0, 0), keep=ring)
    return done


def _push(q, core, need):
    """Each point nearer to a city than `need` moved straight away from it, at most 2 m."""
    d = core(q)
    g = np.stack([core(q + o) - core(q - o) for o in ([1.0, 0.0], [0.0, 1.0])], 1)
    g /= np.maximum(np.hypot(*g.T), 1e-6)[:, None]
    return q + g * np.clip(need + 0.05 - d, 0, 2.0)[:, None]


def _clear_of(p, core, need, radius, sigma=0.0, passes=300):
    """The line with its bends rounded over `sigma` metres and no tighter than `radius`, `need` metres from the cities all
    the way; its ends stay. core: metres to the nearest city at [x, z] points. Rounded a little at a time and pushed out
    again each time: softened in one go, the line would cut a corner of the plate, or the whole of a pad that sticks out.
    Where a corner makes it turn too tightly it goes round further out."""
    q = _even(np.asarray(p, float)[:, :2], 2.0)
    if len(q) < 4 or (not sigma and core(q)[1:-1].min() >= need):
        return p
    q = np.column_stack([q, np.zeros(len(q))])               # x, z, how much further out than `need`
    soft = int(math.ceil(2 * (sigma / 2.0) ** 2))           # a quarter of each neighbour is half a step squared
    for n in range(soft + passes):
        i = np.arange(1, len(q) - 1)
        if n >= soft:
            t = np.flatnonzero(_radius(q[:, :2], 2) < radius)
            i = np.unique(np.clip(t[:, None] + np.arange(-5, 6), 1, len(q) - 2))
            if len(i):
                near = i[core(q[i, :2]) < need + q[i, 2] + 0.6]
                q[near, 2] = np.minimum(q[near, 2] + 0.1, max(radius + 0.5 - need, 0.0))
        r = q.copy()
        r[i] = 0.5 * q[i] + 0.25 * (q[i - 1] + q[i + 1])
        m = core(r[:, :2]) < need + r[:, 2]
        m[[0, -1]] = False
        if n >= soft and not len(i) and not (core(q[:, :2])[1:-1] < need - 0.05).any():
            break
        if m.any():
            r[m, :2] = _push(r[m, :2], core, need + r[m, 2])
        q = _even(r, 2.0)
    return _even(q[:, :2])


def round_bends(net: Net, core=None):
    """No road turns tighter than its kind may (two roads made one can meet in a corner), and none runs into a city."""
    for e in net.edges:
        r = TIGHT[e["kind"]]
        e["p"] = _even(_round_off(e["p"][:, :2], r))
        if core is not None:
            e["p"] = _clear_of(e["p"], core, WIDTH[e["kind"]] / 2 + SHOULDER + 0.3, r)


def _near_for(p, q, w):
    """How many points of p, from its start, stay within w of the line q, and the last that does."""
    d = np.hypot(p[:, None, 0] - q[None, :, 0], p[:, None, 1] - q[None, :, 1]).min(1)
    far, close = np.flatnonzero(d >= w), np.flatnonzero(d < w)
    return int(far[0]) if len(far) else len(p), int(close[-1]) if len(close) else 0


def _lap(p, q, w, gap=24):
    """How many points of p, from its start, lie beside the line q before the two part for good: not only for a stretch
    shorter than `gap` points, after which they touch again."""
    d = np.hypot(p[:, None, 0] - q[None, :, 0], p[:, None, 1] - q[None, :, 1]).min(1)
    close = np.flatnonzero(d < w)
    if not len(close):
        return 0
    cut = np.flatnonzero(np.diff(close) > gap)
    return int(close[cut[0]] if len(cut) else close[-1]) + 1


def part(net: Net, reach=130.0, rounds=3):
    """Two roads that leave a junction side by side, so that their pavements lie over each other for longer than twice
    their width, run as one until they part: the lesser one leaves the main one at a junction of its own, at an angle
    that keeps the two apart. Returns how many did."""
    done = 0
    for _ in range(rounds):
        at = {}
        for k, e in enumerate(net.edges):
            if e["a"] != e["b"]:
                at.setdefault(e["a"], []).append((k, 0))
                at.setdefault(e["b"], []).append((k, 1))
        nodes, busy, more, before = [q for q in net.nodes], set(), [], done
        for n, ends in at.items():
            out = {}
            for k, side in ends:
                if k not in busy and len(ends) > 1:
                    e = net.edges[k]
                    out[k] = _even((e["p"][::-1] if side else e["p"])[:, :2], 1.0)
            wide = lambda i, j: (WIDTH[net.edges[i]["kind"]] + WIDTH[net.edges[j]["kind"]]) / 2 + 0.6
            rank = sorted(out, key=lambda k: (not net.edges[k].get("ring"), net.edges[k]["kind"], -len(out[k])))
            pairs = [(_lap(out[k][:160], out[m][:160], wide(m, k)), m, k) for i, m in enumerate(rank) for k in rank[i + 1:]]
            for lap, m, k in sorted(pairs, reverse=True):
                w = wide(m, k)
                if lap <= max(2 * w, 16.0):
                    continue
                q, p = out[m], out[k]
                room = max([_near_for(q[:40], out[o][:54], wide(m, o))[1] for o in out if o not in (m, k)] + [w])
                first = max((room + w + 4.0) / 0.92 + 3.0, 24.0)   # so far from the junction it has one of its own
                got = _leave(q, p, w, first, reach)
                if got is None:
                    continue
                a, b = got
                em, ek = net.edges[m], net.edges[k]
                end = lambda e: e["b"] if e["a"] == n else e["a"]
                r = _soft(_fillet(np.concatenate([q[a:a + 1], _simple(p[b:], 0.5)]), TURN[ek["kind"]]), 2.0)
                more += [{**em, "a": len(nodes), "b": end(em), "p": _even(q[a:])},
                         {**ek, "a": len(nodes), "b": end(ek), "p": _even(_round_off(r, TIGHT[ek["kind"]]))}]
                net.edges[m] = {**em, "a": n, "b": len(nodes), "p": _even(q[:a + 1])}
                net.edges[k] = None
                nodes.append(q[a].copy())
                busy.update((m, k))
                done += 1
                break                                       # its other roads: in the next round
        net.nodes, net.edges = np.array(nodes), [e for e in net.edges if e is not None] + more
        if done == before:
            break
    return done


def _leave(q, p, w, first, reach):
    """Where the road p, beside the road q from their common start (both a point a metre), can leave it: (points along q,
    the point of p it then goes straight to), the first pair for which their pavements part soon; None: nowhere."""
    for b in range(int(w), min(len(p) - 12, int(first + reach))):
        d = np.hypot(*(q - p[b]).T)
        c = int(d.argmin())
        if d[c] < w + 3.0:
            continue
        for back in (1.25, 0.8, 0.45):
            a = int(max(first, c - d[c] * back))
            if a > len(q) - first:
                continue
            u = p[b] - q[a]
            l = float(np.hypot(*u))
            r = np.concatenate([q[a] + u * np.arange(0, 1, 1 / max(l, 1.0))[:, None], p[b:b + 40]])[:60]
            if max(_near_for(r, q[a:a + 80], w)[1], _near_for(r, q[max(a - 60, 0):a + 1], w)[1]) <= 1.7 * w:
                return a, b
    return None


def _beside(p, q, gap=14.0):
    """Whether two lines between the same two junctions run side by side all the way."""
    from scipy.spatial import cKDTree
    a, b = _even(p, 2.0), _even(q, 2.0)
    return max(float(cKDTree(b).query(a)[0].max()), float(cKDTree(a).query(b)[0].max())) < gap


def crossings(net: Net, near=6.0):
    """Where roads cross with no junction: [(edge, how far along it in points, edge, how far, [x, z])]; an edge may cross
    itself."""
    from scipy.spatial import cKDTree
    p = [e["p"][:, :2] for e in net.edges]
    n = np.array([len(q) - 1 for q in p])
    at = np.concatenate([[0], np.cumsum(n)])
    A, B = np.concatenate([q[:-1] for q in p]), np.concatenate([q[1:] for q in p])
    of = np.repeat(np.arange(len(p)), n)
    run = np.arange(len(A)) - at[of]
    long = float(np.hypot(*(B - A).T).max())
    i, j = cKDTree(0.5 * (A + B)).query_pairs(long + 0.1, output_type="ndarray").T
    m = (of[i] != of[j]) | (np.abs(run[i] - run[j]) > 2)
    i, j = i[m], j[m]
    u, v, w = B[i] - A[i], B[j] - A[j], A[j] - A[i]
    c = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    c = np.where(np.abs(c) < 1e-9, np.inf, c)
    s, t = (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / c, (w[:, 0] * u[:, 1] - w[:, 1] * u[:, 0]) / c
    met = np.hypot(*((A[i] + u * s[:, None]) - (A[j] + v * t[:, None])).T) < 0.01         # not so for two stretches of one line
    out = []
    for k in np.flatnonzero((s >= 0) & (s < 1) & (t >= 0) & (t < 1) & met):
        a, b, x = int(of[i[k]]), int(of[j[k]]), A[i[k]] + u[k] * s[k]
        ends = {net.edges[a]["a"], net.edges[a]["b"]} & {net.edges[b]["a"], net.edges[b]["b"]}
        if a != b and any(np.hypot(*(net.nodes[q] - x)) < near for q in ends):
            continue
        out.append((a, float(run[i[k]] + s[k]), b, float(run[j[k]] + t[k]), x))
    return out


def join_crossings(net: Net, short=9.0):
    """A junction wherever two roads cross. Returns how many there were."""
    hits = crossings(net)
    cut, nodes = {}, [q for q in net.nodes]
    for a, s, b, t, x in hits:
        near = [k for e in (a, b) for k in (net.edges[e]["a"], net.edges[e]["b"]) if np.hypot(*(nodes[k] - x)) < short]
        near += [k for e in (a, b) for _, k in cut.get(e, []) if np.hypot(*(nodes[k] - x)) < short]
        if near:
            n = near[0]
        else:
            n = len(nodes)
            nodes.append(np.asarray(x, float))
        cut.setdefault(a, []).append((s, n))
        cut.setdefault(b, []).append((t, n))
    out = []
    for k, e in enumerate(net.edges):
        marks = sorted(cut.get(k, []))
        if not marks:
            out.append(e)
            continue
        p, last, at = e["p"][:, :2], 0.0, e["a"]
        for s, n in marks + [(len(p) - 1.0, e["b"])]:
            q = np.concatenate([[nodes[at]], p[int(last) + 1:int(math.ceil(s))], [nodes[n]]])
            if at != n or _len(q) > 60:
                out.append({**e, "a": at, "b": n, "p": _even(q)})
            last, at = s, n
    net.nodes, net.edges = np.array(nodes), out
    return len(hits)


def join_ends(net: Net, reach=11.0):
    """A road that ends beside another, its end within `reach` metres of that one's pavement, goes on to its middle, where
    join_crossings makes the junction, or to its end where that is nearer. Returns how many did."""
    from scipy.spatial import cKDTree
    line = [_even(e["p"][:, :2], 1.0) for e in net.edges]
    P = np.concatenate(line)
    of = np.repeat(np.arange(len(line)), [len(q) for q in line])
    half = np.array([WIDTH[e["kind"]] / 2 for e in net.edges])[of]
    tree, deg, busy, done = cKDTree(P), net.degree(), set(), 0
    for k, e in enumerate(net.edges):
        for side, n in ((0, e["a"]), (1, e["b"])):
            i = np.array(tree.query_ball_point(net.nodes[n], reach + max(WIDTH) / 2), int) if deg[n] == 1 and k not in busy else []
            i = [q for q in i if of[q] != k and int(of[q]) not in busy]
            if not i:
                continue
            d = np.hypot(*(P[i] - net.nodes[n]).T) - half[i]
            if d.min() > reach:
                continue
            j = i[int(d.argmin())]
            f = net.edges[of[j]]
            p = e["p"][::-1, :2] if side else e["p"][:, :2]
            end = min((f["a"], f["b"]), key=lambda q: float(np.hypot(*(net.nodes[q] - P[j]))))
            if np.hypot(*(net.nodes[end] - P[j])) < 9.0:
                p = np.concatenate([[net.nodes[end]], p])
                e["b" if side else "a"] = end
            else:                                           # a hair past the middle, so that the two do cross
                u = P[j] - net.nodes[n]
                p = np.concatenate([[P[j] + u / max(float(np.hypot(*u)), 1e-6) * 0.05], p])
                net.nodes[n] = p[0]
            e["p"] = p[::-1].copy() if side else p
            busy.update((k, int(of[j])))
            done += 1
    return done


def _hairpins(a, b, guide, h, cost, cell, reach, limit, k=3, turn=34.0):
    """A way up from grid point a to b that is never steeper than `limit`, turning back on itself where it must: over a
    lattice k cells apart whose points also know which way the road comes in, so every turn has its price."""
    from scipy import ndimage as ndi
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    s = k * cell
    r = int(math.ceil(reach / s)) + 1
    G = (guide - a) / k
    e = np.rint((np.asarray(b) - a) / k).astype(int)
    lo = np.floor(np.minimum(G.min(0), np.minimum(0, e))).astype(int) - r
    hi = np.ceil(np.maximum(G.max(0), np.maximum(0, e))).astype(int) + r + 1
    J, I = np.mgrid[lo[0]:hi[0], lo[1]:hi[1]]
    jj, ii = a[0] + k * J, a[1] + k * I
    on = (jj >= 2) & (ii >= 2) & (jj < h.shape[0] - 2) & (ii < h.shape[1] - 2)
    jj, ii = np.clip(jj, 0, h.shape[0] - 1), np.clip(ii, 0, h.shape[1] - 1)
    w = np.ones(on.shape, bool)
    g = np.rint(G - lo).astype(int)
    w[g[:, 0], g[:, 1]] = False
    d = ndi.distance_transform_edt(w) * s
    c = cost[jj, ii] + 0.0002 * d * d
    y = h[jj, ii]
    on &= (d <= reach) & (cost[jj, ii] < 500)
    p0, p1 = tuple(-lo), tuple(e - lo)
    on[p0] = on[p1] = True
    y[p1] = h[tuple(np.asarray(b))]
    way = np.array(WAYS + [(-q, -t) for q, t in WAYS])
    ang = np.arctan2(way[:, 0], way[:, 1])
    ln = s * np.hypot(way[:, 0], way[:, 1])
    N, D = on.size, len(way)
    idx = np.arange(N).reshape(on.shape)
    A, B, V = [], [], []
    for q, (dj, di) in enumerate(way):                      # one more stretch along way q, coming in along any other
        a0 = (slice(max(-dj, 0), on.shape[0] - max(dj, 0)), slice(max(-di, 0), on.shape[1] - max(di, 0)))
        a1 = (slice(max(dj, 0), on.shape[0] - max(-dj, 0)), slice(max(di, 0), on.shape[1] - max(-di, 0)))
        m = on[a0] & on[a1]
        f, t = idx[a0][m], idx[a1][m]
        up = np.abs(y[a1] - y[a0])[m] / ln[q]
        v = ln[q] * (1 + 0.25 * (c[a0] + c[a1])[m] + 3000 * np.maximum(up - limit, 0) ** 2 + 8 * np.maximum(up - 0.10, 0) ** 2)
        for u in range(D):
            x = abs((ang[q] - ang[u] + math.pi) % (2 * math.pi) - math.pi)
            A.append(f * D + u)
            B.append(t * D + q)
            V.append(v + turn * (x / 2.0) ** 2)
    S = N * D
    A.append(np.full(D, S))
    B.append(idx[p0] * D + np.arange(D))
    V.append(np.full(D, 1e-3))
    m = coo_matrix((np.concatenate(V), (np.concatenate(A), np.concatenate(B))), (S + 1, S + 1)).tocsr()
    far, prev = dijkstra(m, directed=True, indices=S, return_predecessors=True)
    end = idx[p1] * D + int(np.argmin(far[idx[p1] * D:idx[p1] * D + D]))
    if not np.isfinite(far[end]):
        return None
    run = [end]
    while prev[run[-1]] != S:
        run.append(int(prev[run[-1]]))
    q = np.array(run[::-1]) // D
    out = np.stack([jj.ravel()[q], ii.ravel()[q]], 1)
    out[-1] = b
    return out


def reclimb(net: Net, y, cost, cell, x0, z0, ground, limit=5.0, reach=130.0, log=lambda *a: None):
    """The roads whose heights had to leave the ground by more than `limit` metres, laid again: as hairpins. Returns how
    many changed."""
    from scipy import ndimage as ndi
    h = ndi.gaussian_filter(y, 1.5, mode="nearest")
    at = lambda p: np.stack([(np.asarray(p)[:, 1] - z0) / cell, (np.asarray(p)[:, 0] - x0) / cell], 1)

    def off(e):
        q = ~e["free"]
        return float(np.abs(e["p"][q, 2] - ground(e["p"][q, :2])).max()) if q.any() else 0.0
    bad = [(off(e), k) for k, e in enumerate(net.edges) if not e.get("ring")]
    bad = sorted((b for b in bad if b[0] > limit), reverse=True)
    if not bad:
        return 0
    taken = np.full(y.shape, 99.0, np.float32)              # metres to the other roads' middles
    todo = {k for _, k in bad}

    def take(e):
        g = np.rint(at(_even(e["p"][:, :2], cell))).astype(int)
        r = int(math.ceil(24.0 / cell))
        lo, hi = np.maximum(g.min(0) - r, 0), np.minimum(g.max(0) + r + 1, y.shape)
        m = np.ones(hi - lo, bool)
        m[tuple(np.clip(g - lo, 0, hi - lo - 1).T)] = False
        v = taken[lo[0]:hi[0], lo[1]:hi[1]]
        np.minimum(v, ndi.distance_transform_edt(m) * cell, out=v)
    for k, e in enumerate(net.edges):
        if k not in todo:
            take(e)
    done = 0
    for was, k in bad:
        e = net.edges[k]
        a, b = (np.rint(at(net.nodes[[e[q]]])[0]).astype(int) for q in ("a", "b"))
        g = np.clip(at(_even(e["p"][:, :2], cell)), 0, np.array(y.shape) - 1)
        lo = np.maximum(np.floor(g.min(0)).astype(int) - int(reach / cell) - 9, 0)
        hi = np.minimum(np.ceil(g.max(0)).astype(int) + int(reach / cell) + 9, y.shape)
        c = cost[lo[0]:hi[0], lo[1]:hi[1]].copy()
        jj, ii = np.mgrid[lo[0]:hi[0], lo[1]:hi[1]]
        ends = np.minimum(np.hypot(jj - a[0], ii - a[1]), np.hypot(jj - b[0], ii - b[1])) * cell
        c += np.where((taken[lo[0]:hi[0], lo[1]:hi[1]] < 15.0) & (ends > 26.0), 60.0, 0)
        w = _hairpins(a - lo, b - lo, g - lo, h[lo[0]:hi[0], lo[1]:hi[1]], c, cell, reach, 0.82 * GRADE[e["kind"]]) if (a != b).any() else None
        if w is not None:
            w = w + lo
            p = np.stack([x0 + w[:, 1] * cell, z0 + w[:, 0] * cell], 1).astype(float)
            p[0], p[-1] = net.nodes[e["a"]], net.nodes[e["b"]]
            e["p"] = _even(_round_off(_soft(_fillet(p, TURN[e["kind"]]), 2.5), TIGHT[e["kind"]]))
            done += 1
        take(e)
    log("laid again", done, "roads, the worst was", round(bad[0][0], 1), "m off the ground")
    return done


def route(net: Net, y, cost, cell, x0, z0, core=None, log=lambda *a: None) -> Net:
    """Every road laid on the ground: its junctions moved to good ground, its line to the easiest way near the real one."""
    from scipy import ndimage as ndi
    soft = ndi.gaussian_filter(y, 1.5, mode="nearest")
    at = lambda p: np.stack([(np.asarray(p)[:, 1] - z0) / cell, (np.asarray(p)[:, 0] - x0) / cell], 1)
    ring = [core is not None and float((np.abs(core(e["p"]) - RING) < 4.0).mean()) > 0.7 for e in net.edges]
    onring = {n for e, r in zip(net.edges, ring) if r for n in (e["a"], e["b"])}
    G = np.rint(at(net.nodes)).astype(int)
    G = np.clip(G, 3, np.array(y.shape) - 4)
    k = 5
    jj, ii = np.mgrid[-k:k + 1, -k:k + 1]
    used = set()
    for n in range(len(G)):
        if n in onring:
            continue
        j, i = np.clip(G[n], k + 1, np.array(y.shape) - k - 2)
        c = 3 * cost[j - k:j + k + 1, i - k:i + k + 1] + (jj ** 2 + ii ** 2) * (cell / 7.0) ** 2
        for q in np.argsort(c, axis=None):
            b = (int(j + jj.flat[q]), int(i + ii.flat[q]))
            if b not in used:
                break
        used.add(b)
        G[n] = b
    off = WIDTH[PRIMARIA] / 2 + SHOULDER + 0.3              # a ring road's gravel ends short of its city
    for n in range(len(G)):
        if n not in onring:
            net.nodes[n] = [x0 + G[n, 1] * cell, z0 + G[n, 0] * cell]
        else:
            for _ in range(8):
                if core(net.nodes[n:n + 1])[0] < off:
                    net.nodes[n] = _push(net.nodes[n:n + 1], core, off)[0]
    cost = cost.copy()
    order = sorted(range(len(net.edges)), key=lambda q: (not ring[q], net.edges[q]["kind"], -_len(net.edges[q]["p"])))
    lost = 0
    for q in order:
        e = net.edges[q]
        hw = WIDTH[e["kind"]] / 2
        p = np.array(e["p"], float)
        p[0], p[-1] = net.nodes[e["a"]], net.nodes[e["b"]]
        if not ring[q] and e["a"] != e["b"]:
            g = np.clip(at(_even(p, 0.6 * cell)), 0, np.array(y.shape) - 1)
            for reach in (44.0, 110.0):
                w = _path(G[e["a"]], G[e["b"]], g, soft, cost, cell, reach)
                if w is not None:
                    p = np.stack([x0 + w[:, 1] * cell, z0 + w[:, 0] * cell], 1).astype(float)
                    p[0], p[-1] = net.nodes[e["a"]], net.nodes[e["b"]]
                    break
            lost += w is None
        if core is not None and core(p).min() < hw + SHOULDER + 2 * SOFT[e["kind"]]:
            e["p"] = _clear_of(p, core, hw + SHOULDER + 0.3, TIGHT[e["kind"]], SOFT[e["kind"]])
        else:
            e["p"] = _even(_round_off(_soft(p, SOFT[e["kind"]]), TIGHT[e["kind"]]))
        e["ring"] = bool(ring[q])
        g = np.rint(at(_even(e["p"], cell))).astype(int)         # the next ones keep off it
        r = int(math.ceil((hw + 9.0) / cell))
        lo, hi = np.maximum(g.min(0) - r, 0), np.minimum(g.max(0) + r + 1, y.shape)
        m = np.ones(hi - lo, bool)
        m[tuple(np.clip(g - lo, 0, hi - lo - 1).T)] = False
        d = ndi.distance_transform_edt(m) * cell
        v = cost[lo[0]:hi[0], lo[1]:hi[1]]
        np.maximum(v, np.where(d < hw + 9.0, 3.0, 0), out=v)
    log("routed", len(order), "without a way", lost)
    return net


def mouths(net: Net, most=40.0, cut=True):
    """How far from each end a road's pavement is clear of the other roads' there: (at a, at b) for every edge; not cut:
    also where the road between is too short for it."""
    at = {}
    for k, e in enumerate(net.edges):
        at.setdefault(e["a"], []).append((k, 0))
        at.setdefault(e["b"], []).append((k, 1))
    line = [_even(e["p"][:, :2], 1.0) for e in net.edges]
    out = np.zeros((len(net.edges), 2))
    for n, ends in at.items():
        for k, side in ends:
            e = net.edges[k]
            p = line[k][::-1] if side else line[k]
            p = p[:int(most) + 1]
            need = 0.0
            for m, other in ends:
                if (m, other) == (k, side):
                    continue
                o = line[m][::-1] if other else line[m]
                o = o[:int(most) + 14]
                d = np.hypot(p[:, None, 0] - o[None, :, 0], p[:, None, 1] - o[None, :, 1]).min(1)
                close = np.flatnonzero(d < (WIDTH[e["kind"]] + WIDTH[net.edges[m]["kind"]]) / 2 + 0.6)
                need = max(need, float(close.max()) + 2.0 if len(close) else 0.0)
            out[k, side] = min(need, most, 0.42 * _len(e["p"]) if cut else most) if len(ends) > 1 else 0.0
    return out


def _climb(value, I, J, step):
    """The lowest heights nowhere under `value` less than their neighbours by more than step: min over all stations j of
    value[j] + the most a road may climb on its way from there. (max-minus: -_climb(-value).)"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    n = len(value)
    on = np.flatnonzero(np.isfinite(value))
    if not len(on):
        return np.full(n, np.inf)
    lo = float(value[on].min()) - 1.0
    w = np.concatenate([step, step, value[on] - lo])
    m = coo_matrix((w, (np.concatenate([I, J, np.full(len(on), n)]), np.concatenate([J, I, on]))), (n + 1, n + 1)).tocsr()
    return dijkstra(m, directed=True, indices=n)[:n] + lo


def profile(net: Net, ground, floor, free, pin=None, log=lambda *a: None):
    """Every road's height at its stations: near the ground, never steeper than its kind may be, its crests and dips
    rounded, level through its junctions, level with a road close beside it, over the water it crosses. ground, floor:
    functions of [x, z] points; free: a station the ground does not pull (over water); pin: the height a road must have
    there (beside a city: the city's own), nan elsewhere."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import spsolve
    from scipy.spatial import cKDTree
    mouth = mouths(net)
    n = len(net.nodes)
    var, rows = [], []
    for k, e in enumerate(net.edges):
        p = e["p"] = _spaced(e["p"][:, :2], *mouth[k])
        m = len(p)
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
        v = np.empty(m, int)
        a, b = s <= mouth[k, 0] + 1e-6, s >= s[-1] - mouth[k, 1] - 1e-6
        a[0], b[-1] = True, True
        mid = ~a & ~b
        v[a], v[b] = e["a"], e["b"]
        v[mid] = n + np.arange(mid.sum())
        n += int(mid.sum())
        var.append(v)
        rows.append(s)
    P = np.concatenate([e["p"][:, :2] for e in net.edges])
    V = np.concatenate(var)
    of = np.repeat(np.arange(len(var)), [len(v) for v in var])
    half = np.array([WIDTH[e["kind"]] / 2 for e in net.edges])[of]
    g, lo, fr = ground(P), floor(P), free(P)
    w = np.where(fr, 0.02, 1.0)
    first = np.cumsum([0] + [len(v) for v in var])
    A2, B2, L2, I, J, step = [], [], [], [], [], []
    for k, e in enumerate(net.edges):
        v = var[k]
        ds = np.maximum(np.diff(rows[k]), 0.05)
        if len(v) > 2:
            u, w2 = STEP / np.maximum(ds[:-1], 0.5), STEP / np.maximum(ds[1:], 0.5)
            A2.append(np.stack([v[:-2], v[1:-1], v[2:]], 1))
            B2.append(np.stack([u, -u - w2, w2], 1))
            L2.append(np.full(len(v) - 2, 90.0 if e["kind"] == AUTOPISTA else 30.0))
        I.append(v[:-1])
        J.append(v[1:])
        q = 0.5 * (rows[k][1:] + rows[k][:-1])                # leaving and nearing a junction it steepens little by little
        q = np.minimum(q - mouth[k, 0], rows[k][-1] - mouth[k, 1] - q)
        step.append(ds * e.get("grade", GRADE[e["kind"]]) * 0.97 * np.clip((q + 1.0) / 10.0, 0.3, 1.0))
    A2, B2, L2, I, J, step = (np.concatenate(q) for q in (A2, B2, L2, I, J, step))
    own = I != J
    I, J, step = I[own], J[own], step[own]
    mean = np.bincount(V, w * np.maximum(g, lo), n) / np.maximum(np.bincount(V, w, n), 1e-9)
    need = np.full(n, -np.inf)
    np.maximum.at(need, V, lo)
    used = np.bincount(V, minlength=n) > 0
    fixed = np.full(n, np.nan)
    if pin is not None:
        q = pin(P)
        on = np.isfinite(q)
        fixed[V[on]] = q[on]
        fixed[need > fixed] = np.nan                        # over water: high enough comes first
        on = np.isfinite(fixed)
        mean[on] = fixed[on]
        w = np.where(on[V], 400.0, w)
    mean[~used], need[~used] = np.nan, np.nan
    most, least = _climb(fixed, I, J, step), _climb(-fixed, I, J, step)       # what a road can still climb down or up to them

    def held(t):
        """t no steeper than the roads may be, over the water: half cut and half filled where it was too steep."""
        t = np.where(used, t, np.nan)
        up, down = _climb(t, I, J, step), -_climb(-t, I, J, step)
        return np.maximum(np.clip(0.5 * (up + down), -least, most), -_climb(-need, I, J, step))
    t = held(mean)
    # roads whose pavements nearly touch lie at one height
    tree = cKDTree(P)
    a, b = tree.query_pairs(2 * max(WIDTH) / 2 + 5.0, output_type="ndarray").T
    gap = np.hypot(*(P[a] - P[b]).T) - half[a] - half[b]
    run = np.concatenate(rows)
    m = ((of[a] != of[b]) | (np.abs(run[a] - run[b]) > 3 * half[a] + 5)) & (gap < 5.0) & (V[a] != V[b])
    a, b, pull = V[a[m]], V[b[m]], 6.0 * np.clip(1 - gap[m] / 5.0, 0, 1)
    C = coo_matrix((np.concatenate([np.ones(len(a)), -np.ones(len(a))]), (np.tile(np.arange(len(a)), 2), np.concatenate([a, b]))),
                   (len(a), n)).tocsr()
    m = len(A2)
    S = coo_matrix((B2.T.ravel(), (np.tile(np.arange(m), 3), A2.T.ravel())), (m, n)).tocsr()
    base = np.bincount(V, w, n) + 1e-6
    M = (S.T @ diags(L2) @ S + diags(base) + C.T @ diags(pull) @ C).tocsc()
    y = spsolve(M, base * np.nan_to_num(t))
    hold = np.zeros(n)                                      # where that passes under what it must clear, it is drawn over it:
    for _ in range(12):                                     # a rounded crest, where a cut at the limit leaves a peak
        low = np.nan_to_num(need, nan=-np.inf) - y > 0.02
        if not low.any():
            break
        hold[low] = np.maximum(hold[low] * 3, 20.0)
        y = spsolve((M + diags(hold)).tocsc(), base * np.nan_to_num(t) + hold * np.where(hold > 0, need + 0.05, 0))
    y = held(y)
    d = np.abs(y[J] - y[I]) / step * 0.97
    log("heights: steepest x%.3f of its limit," % float(d.max() if len(d) else 0), "highest fill %.1f, deepest cut %.1f m" % (
        float((y[V] - g)[~fr].max()), float((g - y[V])[~fr].max())))
    for k, e in enumerate(net.edges):
        e["p"] = np.column_stack([e["p"][:, :2], y[var[k]]])       # x, z, height
        e["mouth"] = mouth[k]
        e["free"] = fr[first[k]:first[k + 1]]
    return net


def steepen(net: Net, ground, again, off=OFF, rounds=6, log=lambda *a: None):
    """The roads that end up more than `off` metres under or over the ground because they, or the ones that lead there,
    climb as steeply as they may: those may climb more (STEEP at most), and the heights are made `again`. The rest keep
    their grade. Returns how many roads were given more."""
    given = set()
    for _ in range(rounds):
        full, bad = [], []
        for k, e in enumerate(net.edges):
            p, g = e["p"], e.get("grade", GRADE[e["kind"]])
            s = np.maximum(np.hypot(*np.diff(p[:, :2], axis=0).T), 0.05)
            full.append(bool((np.abs(np.diff(p[:, 2])) / s > 0.9 * g).any()))
            d = np.where(e["free"], 0, np.nan_to_num(ground(p) - p[:, 2]))
            bad.append(float(np.abs(d).max()) > off)
        m = np.array(full) | np.array(bad)                  # a chain: from one road at its limit to the next
        part = Net(net.nodes, [e for e, q in zip(net.edges, m) if q]).joined()
        hit = {int(part[e["a"]]) for e, q in zip(net.edges, bad) if q}
        more = [k for k, e in enumerate(net.edges) if full[k] and int(part[e["a"]]) in hit
                and e.get("grade", GRADE[e["kind"]]) < STEEP[e["kind"]] - 1e-9]
        if not more:
            break
        for k in more:
            e = net.edges[k]
            e["grade"] = min(e.get("grade", GRADE[e["kind"]]) * 1.15, STEEP[e["kind"]])
        given.update(more)
        again()
    log("roads that may climb more steeply", len(given))
    return len(given)


def _window(p, reach, shape, cell, x0, z0):
    i0, j0 = np.maximum(((p[:, :2].min(0) - [x0, z0] - reach) / cell).astype(int), 0)
    i1, j1 = np.minimum(((p[:, :2].max(0) - [x0, z0] + reach) / cell).astype(int) + 2, [shape[1], shape[0]])
    return slice(j0, max(j1, j0)), slice(i0, max(i1, i0))


def grade(y, net: Net, cell, x0, z0, limit, reach=46.0, piece=48):
    """The ground brought to the roads: level just under each, cut or filled beside it no steeper than BANK, never higher
    than `limit` (the beds of rivers and lakes, which stay as they are), nor than any pavement. A road is taken in pieces
    of `piece` metres, so a hairpin's lower side counts beside its upper one."""
    from scipy.spatial import cKDTree
    W, WY = np.zeros(y.shape, np.float32), np.zeros(y.shape, np.float32)
    LB, UB, top = np.full(y.shape, -np.inf, np.float32), np.full(y.shape, np.inf, np.float32), np.full(y.shape, np.inf, np.float32)
    for e in net.edges:
        hw = WIDTH[e["kind"]] / 2
        whole = _even(e["p"], 1.0)
        n = max(1, int(round((len(whole) - 1) / piece)))
        cuts = np.rint(np.linspace(0, len(whole) - 1, n + 1)).astype(int)
        for a, b in zip(cuts[:-1], cuts[1:]):
            a, b = max(a - 9, 0), min(b + 9, len(whole) - 1)   # past its ends the next piece speaks
            q = whole[a:b + 1]
            s = _window(q, reach + hw, y.shape, cell, x0, z0)
            jj, ii = np.mgrid[s]
            if not jj.size:
                continue
            d, k = cKDTree(q[:, :2]).query(np.stack([x0 + ii.ravel() * cell, z0 + jj.ravel() * cell], 1), distance_upper_bound=reach + hw)
            ok = np.isfinite(d) & ~((k == 0) & (a > 0)) & ~((k == len(q) - 1) & (b < len(whole) - 1))
            d, h = d.reshape(jj.shape), np.where(ok, q[np.minimum(k, len(q) - 1), 2], 0).reshape(jj.shape) - UNDER
            ok = ok.reshape(jj.shape)
            flat = hw + FLAT
            w = np.where(ok & (d <= flat), np.maximum(1 - d / (flat + 2.0), 0) ** 2, 0)
            W[s] += w
            WY[s] += w * h
            r = np.where(ok, np.maximum(d - flat, 0) * BANK, np.inf)
            LB[s] = np.maximum(LB[s], np.where(ok, h - r, -np.inf))
            UB[s] = np.minimum(UB[s], np.where(ok, h + r, np.inf))
            top[s] = np.minimum(top[s], np.where(ok, h + np.maximum(d - hw - SHOULDER - 0.72 * cell, 0), np.inf))
    cross = LB > UB
    mid = 0.5 * (np.where(cross, LB, 0) + np.where(cross, UB, 0))
    new = np.where(cross, mid, np.clip(y, LB, UB))
    new = np.where(W > 0, WY / np.maximum(W, 1e-9), new)
    new = np.minimum(new, top)                              # the lower of two close roads is never covered
    y[:] = np.where(np.isfinite(limit), np.minimum(new, np.maximum(limit, np.minimum(y, new))), new)


def water_at(rivers, lakes, lake_id, cell, x0, z0):
    """A function of [x, z] points: (the level of the water there or beside it, metres to that water's edge)."""
    from scipy import ndimage as ndi
    from scipy.spatial import cKDTree
    R = np.concatenate([np.stack([r["x"], r["z"], r["y"], np.asarray(r["w"]) / 2], 1) for r in rivers]) if rivers else np.zeros((0, 4))
    tree = cKDTree(R[:, :2]) if len(R) else None
    level = np.array([-np.inf] + [k["level"] for k in lakes])
    lake = None
    if lake_id is not None and lakes and lake_id.any():
        ids = np.unique(lake_id[lake_id > 0])                # lakes a city covered are gone from the list, not from the ids
        of = np.full(int(lake_id.max()) + 1, -np.inf)
        of[ids[:len(lakes)]] = level[1:len(ids) + 1]
        far, (jj, ii) = ndi.distance_transform_edt(lake_id == 0, return_indices=True)
        lake = (far.astype(np.float32) * cell, of[lake_id][jj, ii].astype(np.float32))

    def at(p):
        p = np.asarray(p, float)
        y, d = np.full(len(p), -np.inf), np.full(len(p), np.inf)
        if tree is not None:
            dd, k = tree.query(p, k=min(6, len(R)), distance_upper_bound=60.0)
            dd, k = dd.reshape(len(p), -1), k.reshape(len(p), -1)
            e = np.where(np.isfinite(dd), dd - R[np.minimum(k, len(R) - 1), 3], np.inf)
            b = e.argmin(1)
            d = e[np.arange(len(p)), b]
            near = np.where(e < np.maximum(d, 0)[:, None] + 3.0, R[np.minimum(k, len(R) - 1), 2], -np.inf)
            y = near.max(1)
        if lake is not None:
            j = np.clip(np.rint((p[:, 1] - z0) / cell).astype(int), 0, lake_id.shape[0] - 1)
            i = np.clip(np.rint((p[:, 0] - x0) / cell).astype(int), 0, lake_id.shape[1] - 1)
            on = lake[0][j, i] - 0.5 * cell < d
            y, d = np.where(on, lake[1][j, i], y), np.where(on, lake[0][j, i] - 0.5 * cell, d)
        return y, d
    return at


def lay(src, y, cell, x0, z0, d=None, rivers=(), river_bed=None, lakes=(), lake_id=None, shapes=None, cities=None,
        log=lambda *a: None) -> Net:
    """The source's lines as a network on the ground y, and the ground brought to them (y is changed in place): round the
    scan cities, over the rivers, along the slopes."""
    from scipy import ndimage as ndi

    from island_terrain import PAD_MARGIN, SEA_Y, HeightField, city_distance
    nz, nx = y.shape
    shapes = shapes or {}
    bed = np.zeros(y.shape, bool) if river_bed is None else river_bed
    lake = np.zeros(y.shape, bool) if lake_id is None else lake_id > 0
    d = np.full(y.shape, 1e6) if d is None else d
    n = (int(round((nz - 1) * cell / PX)), int(round((nx - 1) * cell / PX)))
    core = None
    if shapes:
        core = city_distance(shapes, x0 + (np.arange(n[1]) + 0.5) * PX, z0 + (np.arange(n[0]) + 0.5) * PX)
    net = network(src, x0, z0, nx, nz, cell, core=core, log=log)
    call(net, src)
    net.tidy((0, 0, 60.0))
    net = contract(net)
    log(len(net.nodes), "junctions,", len(net.edges), "roads,", round(net.length() / 1000, 1), "km")
    near = city_distance(shapes, x0 + cell * np.arange(nx), z0 + cell * np.arange(nz))
    gz, gx = np.gradient(ndi.gaussian_filter(y, 1.5, mode="nearest"), cell)
    cost = (6.0 * (gx ** 2 + gz ** 2)).astype(np.float32)
    wet = ndi.distance_transform_edt(~(bed | lake)) * cell if (bed | lake).any() else np.full(y.shape, 1e3)
    cost += np.where(wet < 1.5 * cell, 9.0, 3.0 * np.clip((20.0 - wet) / 14.0, 0, 1)).astype(np.float32)   # room for its bank
    cost += np.where(d < 3, 25.0, np.where(d < 16, 3.0, 0.0)) * (near > PAD_MARGIN)
    cost[near < 2.0] = 1000.0                               # no road through a city
    of = lambda p: np.min([_sample(s.d, (p[:, 1] - s.o[1]) / s.px, (p[:, 0] - s.o[0]) / s.px) for s in shapes.values()], axis=0) \
        if shapes else np.full(len(p), np.inf)
    route(net, y, cost, cell, x0, z0, core=of if shapes else None, log=log)
    f = HeightField(y, x0, z0, cell)
    water = water_at(rivers, lakes, lake_id, cell, x0, z0)

    def across(p, h):
        return np.mean([f.height(p[:, 0] + a, p[:, 1] + b) for a, b in ((0, 0), (h, 0), (-h, 0), (0, h), (0, -h))], axis=0)

    def floor(p):
        lv, e = water(p)
        return np.maximum(np.where(e < 1.5, lv + CLEAR, np.where(e < 14.0, lv + 0.7, -np.inf)), SEA_Y + DRY)

    def free(p):
        lv, e = water(p)
        return (e < 1.5) | (f.height(p[:, 0], p[:, 1]) < SEA_Y - 0.3)
    tops = np.array([(cities or {}).get(q, {}).get("top", np.nan) for q in shapes])

    def pin(p):                                             # a road along a city's edge lies level with it
        far = np.stack([_sample(s.d, (p[:, 1] - s.o[1]) / s.px, (p[:, 0] - s.o[0]) / s.px) for s in shapes.values()])
        return np.where(far.min(0) < RING + 5.0, tops[far.argmin(0)], np.nan)
    pin = pin if shapes else None
    on = lambda p: across(p, 2.5)
    profile(net, on, floor, free, pin=pin, log=log)
    if reclimb(net, y, cost, cell, x0, z0, on, log=log):
        for e in net.edges:
            e["p"] = e["p"][:, :2]
        log("junctions the main road now runs through", through(net), "and new ones where roads crossed", join_crossings(net))
        net.tidy(STUB, keep={q for e in net.edges if e.get("ring") for q in (e["a"], e["b"])})
        near = parted = ends = 0
        for _ in range(4):                                  # bending roads over to a junction may make them cross again
            k = merge_near(net)
            near += k
            u = part(net)
            parted += u
            j = join_ends(net)
            ends += j
            if not k + u + j + join_crossings(net):
                break
        log("junctions merged with one beside them", near, "roads side by side made one until they part", parted,
            "ends joined to the road beside them", ends)
        round_bends(net, of if shapes else None)
        profile(net, on, floor, free, pin=pin, log=log)
    steepen(net, on, lambda: profile(net, on, floor, free, pin=pin, log=log), log=log)
    keep = bed | lake | (d < 0) & (near > PAD_MARGIN)
    grade(y, net, cell, x0, z0, np.where(keep, y, np.inf))
    return net


def _sample(a, j, i):
    """a at fractional rows j and columns i; inf off it."""
    from scipy import ndimage as ndi
    return ndi.map_coordinates(a, [np.asarray(j, float), np.asarray(i, float)], order=1, mode="constant", cval=np.inf)


def _sides(p, w):
    """The unit vector to the right of a road at each station times w (x, z): right of the way it runs."""
    t = np.gradient(p[:, :2], axis=0)
    t /= np.maximum(np.hypot(*t.T), 1e-9)[:, None]
    return np.stack([-t[:, 1], t[:, 0]], 1) * w


def clear(y, net: Net, cell, x0, z0, under=0.08, passes=60):
    """The ground lowered wherever it still stands over a pavement or its gravel: every triangle under one, `under` metres
    below it. Returns the passes it took; easing only cuts, so what easing left under the roads stays under them."""
    rows = []
    for e in net.edges:
        hw = WIDTH[e["kind"]] / 2
        q = _even(e["p"], 1.0)
        for o in np.linspace(-hw - SHOULDER, hw + SHOULDER, 2 * int(math.ceil(hw + SHOULDER)) + 1):
            r = _sides(q, o)
            rows.append(np.column_stack([q[:, 0] + r[:, 0], q[:, 1] + r[:, 1], q[:, 2] - under - 0.05 * (abs(o) > hw)]))
    P = np.concatenate(rows)
    u, v = (P[:, 0] - x0) / cell, (P[:, 1] - z0) / cell
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    ok = (i >= 0) & (j >= 0) & (i < y.shape[1] - 1) & (j < y.shape[0] - 1)
    u, v, i, j, top = (q[ok] for q in (u - i, v - j, i, j, P[:, 2]))
    near = u + v < 1                                        # Godot's own cut of a cell: from (x + 1, z) to (x, z + 1)
    w = np.stack([np.where(near, 1 - u - v, u + v - 1), np.where(near, u, 1 - v), np.where(near, v, 1 - u)], 1)
    n = y.shape[1]
    at = np.stack([np.where(near, j * n + i, (j + 1) * n + i + 1), j * n + i + 1, (j + 1) * n + i], 1)
    f = y.reshape(-1).astype(np.float64)
    for k in range(passes):
        over = (w * f[at]).sum(1) - top
        m = over > 1e-3
        if not m.any():
            break
        cut = np.zeros(len(f))                              # the smallest change of its three corners that brings it down
        np.maximum.at(cut, at[m].ravel(), (w[m] * (over[m] / (w[m] ** 2).sum(1))[:, None]).ravel())
        f -= cut
    y[:] = f.reshape(y.shape)
    return k


def settle(net: Net, field, gap=0.75, lap=1, log=lambda *a: None):
    """What the finished ground makes of each road: "deck", its stations on a bridge (the ground more than `gap` under it
    somewhere across, and `lap` more at each end); "left" and "right", the ground 5 m past each side of the pavement."""
    n = length = 0
    for e in net.edges:
        p, hw = e["p"], WIDTH[e["kind"]] / 2
        r = _sides(p, hw)
        g = [field.height(p[:, 0] + o * r[:, 0], p[:, 1] + o * r[:, 1]) for o in (-1, -0.5, 0, 0.5, 1)]
        on = p[:, 2] - np.nan_to_num(np.min(g, axis=0), nan=-99.0) > gap + UNDER
        for _ in range(lap):
            on = on | np.concatenate([on[1:], [False]]) | np.concatenate([[False], on[:-1]])
        e["deck"] = on
        far = _sides(p, hw + 5.0)
        e["right"], e["left"] = (np.nan_to_num(field.height(p[:, 0] + o * far[:, 0], p[:, 1] + o * far[:, 1]), nan=-99.0) for o in (1, -1))
        n += int((np.diff(np.concatenate([[0], on.astype(int)])) == 1).sum())
        length += float(np.hypot(*np.diff(p[:, :2], axis=0).T)[on[1:] | on[:-1]].sum())
    log("bridges", n, "of", round(length), "m in all")
    return n


def paint(net: Net, shape, cell, x0, z0, reach=14.0, bridges=False):
    """Metres from every point of the grid to the nearest pavement's edge, inside it negative; `reach` at most. Roads on
    bridges are left out (the ground under them is not paved) unless `bridges`: nothing may grow up through one."""
    from scipy.spatial import cKDTree
    out = np.full(shape, reach, np.float32)
    for e in net.edges:
        hw = WIDTH[e["kind"]] / 2
        q = _even(np.column_stack([e["p"][:, :2], np.zeros(len(e["p"])) if bridges else e.get("deck", np.zeros(len(e["p"])))]), 1.0)
        q = q[q[:, 2] < 0.5, :2]
        if not len(q):
            continue
        s = _window(q, reach + hw, shape, cell, x0, z0)
        jj, ii = np.mgrid[s]
        if jj.size:
            d, _ = cKDTree(q).query(np.stack([x0 + ii.ravel() * cell, z0 + jj.ravel() * cell], 1))
            out[s] = np.minimum(out[s], (d - hw).reshape(jj.shape))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("fetch", "lines"):
        sub.add_parser(n).add_argument("dir")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        p = fetch(a.dir)
        print(p, p.stat().st_size, "bytes")
    else:
        s = lines(a.dir)
        print(json.dumps({KINDS[k]: int((s["kind"] == k).sum()) for k in range(3)}), len(s["xz"]), "points")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
