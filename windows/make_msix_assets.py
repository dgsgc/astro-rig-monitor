"""The Microsoft Store package's pictures, from the same drawing as icon.ico (make_icon.py): the suite's
green crosshair on its dark square.

    python windows/make_msix_assets.py        (needs Pillow; writes windows/msix/Assets/*.png)

Only needed when the icon changes; the results are committed.
"""

from pathlib import Path

from PIL import Image

from make_icon import draw

ASSETS = Path(__file__).resolve().parent / "msix" / "Assets"
ASSETS.mkdir(parents=True, exist_ok=True)

for name, n in [("Square44x44Logo", 44), ("Square44x44Logo.targetsize-44_altform-unplated", 44),
                ("Square44x44Logo.targetsize-24_altform-unplated", 24),
                ("Square44x44Logo.targetsize-16_altform-unplated", 16),
                ("Square150x150Logo", 150), ("StoreLogo", 50)]:
    draw(n).save(ASSETS / f"{name}.png")
wide = Image.new("RGBA", (310, 150), (0, 0, 0, 0))
mark = draw(110)
wide.paste(mark, (100, 20), mark)
wide.save(ASSETS / "Wide310x150Logo.png")
print("wrote", len(list(ASSETS.glob("*.png"))), "pictures in", ASSETS)
