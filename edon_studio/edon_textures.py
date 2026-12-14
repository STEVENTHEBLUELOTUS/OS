"""Texture downscale for the PS2 look (V9.5, standard library only, Pydroid-safe).

Caps every image embedded in a GLB at `max_texture` pixels on its longer side, keeping the aspect
ratio: decode, box-filter down, re-encode as PNG. Geometry, accessors and every other bufferView keep
their bytes; only the BIN chunk layout changes (image views shrink, gaps between views are dropped).

    python3 edon_textures.py IN.glb OUT.glb --max-texture 256 [--nearest] [--no-pillow]
    ./run_edon.sh textures IN.glb OUT.glb --max-texture 256          # same, from edon_studio/

Decoding:
- PNG: pure-stdlib decoder (zlib + the five row filters; grey/RGB/palette/alpha, 1-16 bit). Adam7
  interlaced PNGs need Pillow.
- JPEG (what most Meshy textures are): the standard library has no JPEG decoder, so this needs Pillow,
  which stays optional. Without it the image is left as it was and the report says
  textures_resized: false with the reason. Nothing is skipped silently.

The filter is a plain area (box) average in the stored sRGB values, so a 2048 -> 256 cap averages
8x8 blocks. Output is always PNG (lossless, so the small texture is not degraded a second time).
`--nearest` also sets every sampler to NEAREST (magFilter 9728, minFilter 9984), the studio look.
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct
import sys
import zlib
from operator import add
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # V9.7: python3 -I does not add the script's folder
import edon_gltf_fix as gf  # noqa: E402

PNG_SIG = b"\x89PNG\r\n\x1a\n"
NEAREST = 9728
NEAREST_MIPMAP_NEAREST = 9984
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # PNG colour type -> samples per pixel (palette = index)


class PngUnsupported(ValueError):
    """A valid PNG this stdlib decoder does not handle (Adam7 interlace)."""


# ---------------------------------------------------------------------------- PNG decode
def png_decode(data: bytes):
    """Decode a PNG to 8-bit samples. Returns (width, height, channels, pixels).

    channels: 1 grey, 2 grey+alpha, 3 RGB, 4 RGBA. Palette images expand to RGB (RGBA when they
    carry tRNS); a tRNS key colour on grey/RGB adds an alpha channel; 16-bit samples keep the high
    byte. Raises ValueError on a malformed file and PngUnsupported for interlaced files."""
    if data[:8] != PNG_SIG:
        raise ValueError("not a PNG file")
    off = 8
    ihdr = None
    plte = trns = None
    idat = []
    while off + 8 <= len(data):
        length, ctype = struct.unpack_from(">I4s", data, off)
        body = data[off + 8: off + 8 + length]
        if len(body) != length:
            raise ValueError("truncated PNG chunk %r" % ctype)
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif ctype == b"PLTE":
            plte = body
        elif ctype == b"tRNS":
            trns = body
        elif ctype == b"IDAT":
            idat.append(body)
        elif ctype == b"IEND":
            break
        off += 12 + length
    if ihdr is None or not idat:
        raise ValueError("PNG has no IHDR or IDAT")
    w, h, depth, color, _comp, _filt, interlace = ihdr
    if color not in _CHANNELS or depth not in (1, 2, 4, 8, 16) or w == 0 or h == 0:
        raise ValueError("unsupported PNG header (colour %d, depth %d)" % (color, depth))
    if interlace:
        raise PngUnsupported("interlaced (Adam7) PNG: the stdlib path needs a non-interlaced file")
    if color == 3 and plte is None:
        raise ValueError("palette PNG without PLTE")

    samples = _CHANNELS[color]
    bits_pp = samples * depth
    bpp = max(1, bits_pp // 8)                      # filter distance in bytes
    stride = (w * bits_pp + 7) // 8
    raw = zlib.decompress(b"".join(idat))
    if len(raw) < (stride + 1) * h:
        raise ValueError("PNG image data is short")

    rows = []
    prev = bytearray(stride)
    pos = 0
    for _y in range(h):
        ftype = raw[pos]
        line = bytearray(raw[pos + 1: pos + 1 + stride])
        pos += stride + 1
        _unfilter(ftype, line, prev, bpp)
        rows.append(line)
        prev = line
    flat = b"".join(rows)

    # to 8 bits per sample
    if depth == 16:
        flat = flat[0::2]
    elif depth < 8:
        flat = _unpack_bits(flat, w, h, stride, depth, scale=(color == 0))

    if color == 3:  # palette -> RGB / RGBA
        n = len(plte) // 3
        alpha = trns or b""
        if alpha:
            lut = [plte[3 * i:3 * i + 3] + bytes([alpha[i] if i < len(alpha) else 255]) for i in range(n)]
            ch = 4
        else:
            lut = [plte[3 * i:3 * i + 3] for i in range(n)]
            ch = 3
        try:
            return w, h, ch, b"".join(lut[i] for i in flat)
        except IndexError:
            raise ValueError("palette index out of range") from None

    ch = samples
    if trns is not None and color in (0, 2):  # key-colour transparency -> add alpha
        if color == 0:
            key = struct.unpack(">H", trns[:2])[0]
            key8 = key >> 8 if depth == 16 else (key * 255 // ((1 << depth) - 1) if depth < 8 else key)
            out = bytearray()
            for v in flat:
                out += bytes((v, 0 if v == key8 else 255))
            return w, h, 2, bytes(out)
        r, g, b = struct.unpack(">HHH", trns[:6])
        if depth == 16:
            r, g, b = r >> 8, g >> 8, b >> 8
        key = bytes((r, g, b))
        out = bytearray()
        for i in range(0, len(flat), 3):
            px = flat[i:i + 3]
            out += px + (b"\x00" if px == key else b"\xff")
        return w, h, 4, bytes(out)
    return w, h, ch, bytes(flat)


def _unfilter(ftype: int, line: bytearray, prev: bytearray, bpp: int) -> None:
    n = len(line)
    if ftype == 0:
        return
    if ftype == 1:      # Sub
        for i in range(bpp, n):
            line[i] = (line[i] + line[i - bpp]) & 0xFF
    elif ftype == 2:    # Up
        line[:] = bytes([(a + b) & 0xFF for a, b in zip(line, prev)])
    elif ftype == 3:    # Average
        for i in range(bpp):
            line[i] = (line[i] + (prev[i] >> 1)) & 0xFF
        for i in range(bpp, n):
            line[i] = (line[i] + ((line[i - bpp] + prev[i]) >> 1)) & 0xFF
    elif ftype == 4:    # Paeth
        for i in range(bpp):
            line[i] = (line[i] + prev[i]) & 0xFF
        for i in range(bpp, n):
            a = line[i - bpp]
            b = prev[i]
            c = prev[i - bpp]
            p = a + b - c
            pa = p - a if p > a else a - p
            pb = p - b if p > b else b - p
            pc = p - c if p > c else c - p
            if pa <= pb and pa <= pc:
                line[i] = (line[i] + a) & 0xFF
            elif pb <= pc:
                line[i] = (line[i] + b) & 0xFF
            else:
                line[i] = (line[i] + c) & 0xFF
    else:
        raise ValueError("bad PNG filter type %d" % ftype)


def _unpack_bits(flat: bytes, w: int, h: int, stride: int, depth: int, scale: bool) -> bytes:
    out = bytearray()
    per = 8 // depth
    mask = (1 << depth) - 1
    mul = 255 // mask if scale else 1
    for y in range(h):
        row = flat[y * stride:(y + 1) * stride]
        count = 0
        for byte in row:
            for k in range(per):
                if count == w:
                    break
                out.append(((byte >> (8 - depth * (k + 1))) & mask) * mul)
                count += 1
    return bytes(out)


# ---------------------------------------------------------------------------- PNG encode
def png_encode(w: int, h: int, channels: int, pixels: bytes) -> bytes:
    """8-bit PNG (grey, grey+alpha, RGB, RGBA). Row filter Up (Sub on the first row), zlib level 9."""
    ctype = {1: 0, 2: 4, 3: 2, 4: 6}[channels]
    stride = w * channels
    if len(pixels) != stride * h:
        raise ValueError("pixel buffer is %d bytes, expected %d" % (len(pixels), stride * h))
    parts = []
    prev = None
    for y in range(h):
        row = pixels[y * stride:(y + 1) * stride]
        if prev is None:
            sub = bytes([row[i] if i < channels else (row[i] - row[i - channels]) & 0xFF
                         for i in range(stride)])
            parts.append(b"\x01" + sub)
        else:
            parts.append(b"\x02" + bytes([(a - b) & 0xFF for a, b in zip(row, prev)]))
        prev = row

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (PNG_SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, ctype, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(parts), 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------------------- box filter
def target_size(w: int, h: int, cap: int):
    """Largest size with the longer side <= cap, same aspect (rounded, at least 1). Never upscales."""
    if max(w, h) <= cap:
        return w, h
    if w >= h:
        return cap, max(1, round(h * cap / w))
    return max(1, round(w * cap / h)), cap


def _bins(n: int, m: int):
    """Split n source pixels into m contiguous, non-empty ranges that cover all of them."""
    return [(i * n // m, (i + 1) * n // m) for i in range(m)]


def box_downscale(w: int, h: int, channels: int, pixels: bytes, ow: int, oh: int):
    """Area average: each output pixel is the rounded mean of the source pixels in its cell.
    Returns (ow, oh, pixels)."""
    if ow > w or oh > h or ow < 1 or oh < 1:
        raise ValueError("box_downscale only reduces (%dx%d -> %dx%d)" % (w, h, ow, oh))
    stride = w * channels
    xbins = _bins(w, ow)
    out = bytearray()
    for y0, y1 in _bins(h, oh):
        acc = list(pixels[y0 * stride:(y0 + 1) * stride])
        for y in range(y0 + 1, y1):
            acc = list(map(add, acc, pixels[y * stride:(y + 1) * stride]))
        ny = y1 - y0
        planes = [acc[c::channels] for c in range(channels)]
        for x0, x1 in xbins:
            n = (x1 - x0) * ny
            for plane in planes:
                s = sum(plane[x0:x1])
                out.append((2 * s + n) // (2 * n))  # round half up
    return ow, oh, bytes(out)


# ---------------------------------------------------------------------------- one image
def _sniff(data: bytes) -> str:
    if data[:8] == PNG_SIG:
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:12] == b"\xabKTX 20\xbb\r\n\x1a\n":
        return "image/ktx2"
    return "unknown"


def _image_size(data: bytes, kind: str):
    """(w, h) read from the header without decoding, or None."""
    if kind == "image/png" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if kind == "image/jpeg":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + seg
    return None


def _pillow():
    try:
        from PIL import Image  # optional dependency
        return Image
    except Exception:
        return None


def resize_image(data: bytes, cap: int, use_pillow=None):
    """Return (new_png_bytes_or_None, row). None means the image is kept as it was."""
    kind = _sniff(data)
    row = {"mime_detected": kind, "before": {"size": None, "bytes": len(data)},
           "after": None, "method": None, "action": None, "reason": None}
    size = _image_size(data, kind)
    if size:
        row["before"]["size"] = list(size)
        if max(size) <= cap:
            row["action"] = "kept (under cap)"
            row["after"] = dict(row["before"])
            return None, row

    Image = None if use_pillow is False else _pillow()
    if use_pillow is True and Image is None:
        raise RuntimeError("use_pillow=True but Pillow is not installed")

    if Image is not None and kind in ("image/png", "image/jpeg"):
        import io
        im = Image.open(io.BytesIO(data))
        im.load()
        mode = "RGBA" if ("A" in im.mode or "transparency" in im.info) else ("L" if im.mode in ("L", "1", "I", "I;16") else "RGB")
        if im.mode == "LA":
            mode = "LA"
        im = im.convert(mode)
        w, h = im.size
        row["before"]["size"] = [w, h]
        if max(w, h) <= cap:
            row["action"] = "kept (under cap)"
            row["after"] = dict(row["before"])
            return None, row
        ow, oh = target_size(w, h, cap)
        small = im.resize((ow, oh), Image.BOX)
        buf = io.BytesIO()
        small.save(buf, "PNG", optimize=True)
        new = buf.getvalue()
        row.update(method="pillow", action="resized",
                   after={"size": [ow, oh], "bytes": len(new)})
        return new, row

    if kind == "image/png":
        try:
            w, h, ch, px = png_decode(data)
        except PngUnsupported as e:
            row.update(action="not resized", reason=str(e) + "; install Pillow to resize it")
            return None, row
        row["before"]["size"] = [w, h]
        ow, oh = target_size(w, h, cap)
        _, _, small = box_downscale(w, h, ch, px, ow, oh)
        new = png_encode(ow, oh, ch, small)
        row.update(method="stdlib", action="resized", after={"size": [ow, oh], "bytes": len(new)})
        return new, row

    if kind == "image/jpeg":
        row.update(action="not resized",
                   reason="JPEG: the Python standard library cannot decode JPEG; install Pillow "
                          "(optional) to resize it")
    else:
        row.update(action="not resized", reason="unsupported image format (%s)" % kind)
    return None, row


# ---------------------------------------------------------------------------- GLB
def _align4(n: int) -> int:
    return n + (-n % 4)


def downscale_glb_textures(data: bytes, max_texture: int, use_pillow=None, nearest: bool = False):
    """Cap every image in a GLB at max_texture px (longer side). Returns (new_glb_bytes, report).

    use_pillow: None = use Pillow when installed, False = stdlib only (PNG), True = require Pillow.
    report["textures_resized"] is True when every over-cap image was resized, False when any was
    left as it was (each such image carries a reason), None when the file has no images."""
    if not isinstance(max_texture, int) or max_texture < 1:
        raise ValueError("max_texture must be a positive integer, got %r" % (max_texture,))
    gltf, bin_chunk = gf.read_glb(data)
    views = gltf.get("bufferViews", [])
    buffers = gltf.get("buffers", [])
    glb_buffer = 0 if buffers and "uri" not in buffers[0] else None

    rows = []
    new_view_bytes = {}   # bufferView index -> replacement bytes
    for i, img in enumerate(gltf.get("images", [])):
        base = {"index": i, "name": img.get("name"), "mime_in": img.get("mimeType")}
        if "bufferView" in img:
            vi = img["bufferView"]
            v = views[vi]
            if v.get("buffer", 0) != glb_buffer or bin_chunk is None:
                rows.append({**base, "action": "not resized",
                             "reason": "image bytes are in an external buffer"})
                continue
            off = v.get("byteOffset", 0)
            raw = bin_chunk[off:off + v["byteLength"]]
            if vi in new_view_bytes:  # several images share one view: already handled
                rows.append({**base, "action": "shared bufferView (resized once)"})
                img["mimeType"] = "image/png"
                continue
            new, row = resize_image(raw, max_texture, use_pillow)
            if new is not None:
                new_view_bytes[vi] = new
                img["mimeType"] = "image/png"
            rows.append({**base, **row, "mime_out": img.get("mimeType")})
        elif str(img.get("uri", "")).startswith("data:"):
            head, _, b64 = img["uri"].partition(",")
            if ";base64" not in head:
                rows.append({**base, "action": "not resized", "reason": "data URI is not base64"})
                continue
            new, row = resize_image(base64.b64decode(b64), max_texture, use_pillow)
            if new is not None:
                img["uri"] = "data:image/png;base64," + base64.b64encode(new).decode()
                if "mimeType" in img:
                    img["mimeType"] = "image/png"
            rows.append({**base, **row, "mime_out": "image/png" if new is not None else base["mime_in"]})
        else:
            rows.append({**base, "action": "not resized",
                         "reason": "external image file %r is not inside the GLB; resize it "
                                   "separately" % img.get("uri")})

    samplers_set = 0
    if nearest and gltf.get("textures"):
        samplers = gltf.setdefault("samplers", [])
        for s in samplers:
            s["magFilter"] = NEAREST
            s["minFilter"] = NEAREST_MIPMAP_NEAREST
            samplers_set += 1
        missing = [t for t in gltf["textures"] if "sampler" not in t]
        if missing:
            samplers.append({"magFilter": NEAREST, "minFilter": NEAREST_MIPMAP_NEAREST})
            samplers_set += 1
            for t in missing:
                t["sampler"] = len(samplers) - 1

    if new_view_bytes:
        # Re-lay buffer 0: every view keeps its bytes (or gets its new image), 4-byte aligned,
        # in the original byte order. Bytes no view refers to are dropped.
        order = sorted((i for i, v in enumerate(views) if v.get("buffer", 0) == glb_buffer),
                       key=lambda i: views[i].get("byteOffset", 0))
        out = bytearray()
        for vi in order:
            v = views[vi]
            off = v.get("byteOffset", 0)
            chunk = new_view_bytes.get(vi, bin_chunk[off:off + v["byteLength"]])
            out += b"\x00" * (_align4(len(out)) - len(out))
            v["byteOffset"] = len(out)
            v["byteLength"] = len(chunk)
            out += chunk
        out += b"\x00" * (_align4(len(out)) - len(out))
        bin_chunk = bytes(out)
        buffers[glb_buffer]["byteLength"] = len(bin_chunk)

    changed = bool(new_view_bytes) or samplers_set or any(
        r.get("action") == "resized" for r in rows)
    result = gf.write_glb(gltf, bin_chunk) if changed else data

    over_cap_left = [r for r in rows if r.get("action") == "not resized"]
    report = {
        "max_texture": max_texture,
        "images": rows,
        "images_total": len(rows),
        "images_resized": sum(1 for r in rows if r.get("action") == "resized"),
        "images_not_resized": len(over_cap_left),
        "textures_resized": (None if not rows else not over_cap_left),
        "samplers_set_nearest": samplers_set,
        "pillow_available": _pillow() is not None,
        "pillow_used": any(r.get("method") == "pillow" for r in rows),
        "bytes_before": len(data),
        "bytes_after": len(result),
    }
    return result, report


# ---------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    import argparse
    from pathlib import Path

    p = argparse.ArgumentParser(description="Cap GLB textures for the PS2 look (stdlib; Pillow optional)")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--max-texture", type=int, required=True, help="longer side in pixels, e.g. 256 or 512")
    p.add_argument("--nearest", action="store_true", help="also set samplers to NEAREST (9728/9984)")
    p.add_argument("--no-pillow", action="store_true", help="stdlib only (PNG); JPEG is then reported, not resized")
    p.add_argument("--report", default=None, help="JSON report path (default OUTPUT.textures.json)")
    a = p.parse_args(argv)
    return run(a.input, a.output, a.max_texture, a.nearest, a.no_pillow, a.report)


def run(inp, outp, max_texture, nearest=False, no_pillow=False, report=None) -> int:
    from pathlib import Path

    src, dst = Path(inp), Path(outp)
    if src.resolve() == dst.resolve():
        print("refusing to overwrite the input; give a new output path", file=sys.stderr)
        return 2
    data = src.read_bytes()
    out, rep = downscale_glb_textures(data, max_texture, use_pillow=False if no_pillow else None,
                                      nearest=nearest)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(out)
    rep["input"] = str(src)
    rep["output"] = str(dst)
    rep["input_sha256"] = hashlib.sha256(data).hexdigest()
    rep["output_sha256"] = hashlib.sha256(out).hexdigest()
    rpath = Path(report) if report else dst.with_suffix(".textures.json")
    rpath.write_text(json.dumps(rep, indent=2), encoding="utf-8")
    for r in rep["images"]:
        b, a = r.get("before") or {}, r.get("after") or {}
        print("image %d: %s %s -> %s %s%s" % (r["index"], b.get("size"), r.get("mime_in"), a.get("size"),
              r["action"], (" (" + r["reason"] + ")") if r.get("reason") else ""))
    print("textures_resized: %s; %s -> %s bytes; report %s" % (
        rep["textures_resized"], f"{rep['bytes_before']:,}", f"{rep['bytes_after']:,}", rpath))
    return 3 if rep["textures_resized"] is False else 0


if __name__ == "__main__":
    raise SystemExit(main())
