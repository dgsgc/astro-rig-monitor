"""A picture of a light frame from its FITS file: binned, debayered and auto-stretched, as JPEG.

An ASIAIR's own thumbnail beside each frame is only 200 x 200, so with `share_fits` the monitor
reads the frame itself and makes a picture the size of N.I.N.A.'s preview (at most 1600 px).
Pillow only (no numpy): about a tenth of a second for a 26 MP colour frame.

Handles what cameras save: 8 or 16 bit (unsigned 16 bit is stored signed with BZERO 32768), mono
or one-shot colour (BAYERPAT RGGB/BGGR/GRBG/GBRG, read as 2 x 2 super-pixels). Rows are kept in
the order they're stored, which is how ZWO cameras save them (top first). Anything else: None.
"""

import io
from typing import Dict, Optional

LONG_SIDE = 1600            # as N.I.N.A.'s preview (arm/nina.py SUB_SIZE)
QUALITY = 75
BLOCK = 2880


def header(data: bytes) -> Optional[Dict[str, str]]:
    """The primary header's cards (keyword -> value as text), with "_size" for its length in bytes."""
    if not data.startswith(b"SIMPLE  ="):
        return None
    cards: Dict[str, str] = {}
    pos = 0
    while pos + BLOCK <= len(data):
        block = data[pos:pos + BLOCK].decode("ascii", "replace")
        pos += BLOCK
        for i in range(0, BLOCK, 80):
            card = block[i:i + 80]
            key = card[:8].strip()
            if key == "END":
                cards["_size"] = str(pos)
                return cards
            if card[8:10] == "= ":
                value = card[10:]
                if value.lstrip().startswith("'"):
                    value = value.split("'")[1] if value.count("'") >= 2 else value
                else:
                    value = value.split("/")[0]
                cards[key] = value.strip()
    return None


def _num(cards, key, default=0.0) -> float:
    try:
        return float(cards.get(key, default))
    except ValueError:
        return default


def _image(data: bytes):
    """(mode "I" image with values 0..65535 in stored row order, Bayer pattern or None), or None."""
    from PIL import Image
    cards = header(data)
    if not cards or cards.get("NAXIS") != "2":
        return None
    bits = int(_num(cards, "BITPIX"))
    w, h = int(_num(cards, "NAXIS1")), int(_num(cards, "NAXIS2"))
    start = int(cards["_size"])
    need = w * h * abs(bits) // 8
    if w < 2 or h < 2 or len(data) < start + need:
        return None                         # not all there (still being written?)
    raw = data[start:start + need]
    if bits == 16:
        zero = _num(cards, "BZERO")
        if zero == 32768:
            im = Image.frombuffer("I", (w, h), raw, "raw", "I;16BS", 0, 1).point(lambda v: v + 32768)
        elif zero == 0:
            im = Image.frombuffer("I", (w, h), raw, "raw", "I;16BS", 0, 1)     # signed: below 0 is clipped
        else:
            return None
    elif bits == 8:
        im = Image.frombuffer("L", (w, h), raw, "raw", "L", 0, 1).convert("I").point(lambda v: v * 257)
    else:
        return None
    pattern = cards.get("BAYERPAT", "").strip().upper()
    if sorted(pattern) != ["B", "G", "G", "R"]:
        pattern = None
    return im, pattern


def _flat(im):
    get = getattr(im, "get_flattened_data", None) or im.getdata
    return list(get())


def _stretch(plane, background: float = 0.15):
    """An 8-bit picture of one channel, auto-stretched so the sky background sits at `background`
    (the usual screen stretch: clip below the background noise, then a midtones curve)."""
    from PIL import ImageMath
    sample = plane.reduce(max(1, max(plane.size) // 300))
    v = sorted(_flat(sample))
    med = v[len(v) // 2]
    mad = sorted(abs(x - med) for x in v)[len(v) // 2] or 1
    low = max(0.0, med - 2.8 * 1.4826 * mad)
    top = 65535.0
    if top <= low:
        low = 0.0
    x = (med - low) / (top - low)
    m = x * (background - 1) / ((2 * background - 1) * x - background) if 0 < x < 1 else 0.5
    m = min(max(m, 1e-4), 0.9999)
    f = plane.convert("F")
    f = ImageMath.lambda_eval(lambda a: a["min"](a["max"]((a["p"] - low) / (top - low), 0.0), 1.0), p=f)
    f = ImageMath.lambda_eval(lambda a: (m - 1) * a["x"] / ((2 * m - 1) * a["x"] - m) * 255.0, x=f)
    return f.convert("L")


def picture(data: bytes, long_side: int = LONG_SIDE, quality: int = QUALITY) -> Optional[bytes]:
    """JPEG of a FITS light frame, or None if it isn't one this can read."""
    from PIL import Image, ImageMath
    got = _image(data)
    if got is None:
        return None
    im, pattern = got
    if pattern:
        w, h = im.width // 2, im.height // 2
        planes: Dict[str, list] = {}
        for colour, (ox, oy) in zip(pattern, ((0, 0), (1, 0), (0, 1), (1, 1))):
            planes.setdefault(colour, []).append(
                im.transform((w, h), Image.AFFINE, (2, 0, ox + 0.5, 0, 2, oy + 0.5), Image.NEAREST))
        green = ImageMath.lambda_eval(lambda a: (a["p"] + a["q"]) / 2,
                                      p=planes["G"][0].convert("F"), q=planes["G"][1].convert("F")).convert("I")
        k = max(1, round(max(w, h) / long_side))
        chans = [c.reduce(k) if k > 1 else c for c in (planes["R"][0], green, planes["B"][0])]
        out = Image.merge("RGB", [_stretch(c) for c in chans])
    else:
        k = max(1, round(max(im.size) / long_side))
        out = _stretch(im.reduce(k) if k > 1 else im)
    if max(out.size) > long_side:
        out.thumbnail((long_side, long_side))
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=quality)
    return buf.getvalue()
