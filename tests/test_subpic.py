import io
import struct
import unittest

from arm import subpic


def fits(w, h, values, bayer=None, bzero=32768):
    """A small 16-bit FITS file as an ASIAIR saves it (unsigned data stored signed, BZERO 32768)."""
    cards = ["SIMPLE  =                    T", "BITPIX  =                   16", "NAXIS   =                    2",
             f"NAXIS1  = {w:20d}", f"NAXIS2  = {h:20d}", f"BZERO   = {bzero:20d}"]
    if bayer:
        cards.append(f"BAYERPAT= '{bayer:<8}'           / Bayer pattern")
    cards.append("END")
    head = "".join(c.ljust(80) for c in cards).encode()
    head += b" " * (-len(head) % 2880)
    body = b"".join(struct.pack(">h", v - bzero) for v in values)
    return head + body + b"\0" * (-len(body) % 2880)


def image(jpeg):
    from PIL import Image
    return Image.open(io.BytesIO(jpeg))


class SubPictureTest(unittest.TestCase):
    def test_header(self):
        cards = subpic.header(fits(4, 2, [0] * 8, "RGGB"))
        self.assertEqual((cards["NAXIS1"], cards["BAYERPAT"], cards["_size"]), ("4", "RGGB", "2880"))
        self.assertIsNone(subpic.header(b"not a fits file"))

    def test_mono_keeps_bright_stars_bright(self):
        # background 1000, one saturated pixel: stored signed, so a reader that ignores BZERO
        # would wrap the star round to black.
        w = h = 64
        vals = [1000 + (i * 7) % 50 for i in range(w * h)]
        vals[h // 2 * w + w // 2] = 65000
        pic = image(subpic.picture(fits(w, h, vals)))
        self.assertEqual((pic.mode, pic.size), ("L", (64, 64)))
        self.assertGreater(pic.getpixel((32, 32)), 245)
        self.assertLess(sorted(pic.getdata())[w * h // 2], 90)          # background stays dark

    def test_colour_rggb(self):
        # red brighter than green brighter than blue at every pixel: stretched one channel at a time,
        # so a grey background; the picture is half size and colour
        w, h = 64, 48
        level = {(0, 0): 3000, (1, 0): 2000, (0, 1): 2000, (1, 1): 1000}
        vals = [level[(x % 2, y % 2)] + (x * 13 + y * 7) % 40 for y in range(h) for x in range(w)]
        pic = image(subpic.picture(fits(w, h, vals, "RGGB")))
        self.assertEqual((pic.mode, pic.size), ("RGB", (32, 24)))
        r, g, b = pic.getpixel((10, 10))
        self.assertLess(max(r, g, b) - min(r, g, b), 40)

    def test_scaled_down(self):
        pic = image(subpic.picture(fits(400, 200, [1000 + i % 30 for i in range(80000)]), long_side=100))
        self.assertEqual(pic.size, (100, 50))

    def test_not_readable(self):
        whole = fits(8, 8, [100] * 64)
        self.assertIsNone(subpic.picture(whole[:3000]))         # still being written
        self.assertIsNone(subpic.picture(b"\xff\xd8 a jpeg"))


if __name__ == "__main__":
    unittest.main()
