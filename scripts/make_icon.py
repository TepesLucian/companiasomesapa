"""Draw the integration icon: a water drop with a bill badge.

Original artwork (not the utility's logo, since this integration is unofficial).
    python scripts/make_icon.py
"""

from pathlib import Path
import sys

from PIL import Image, ImageDraw

S = 2048  # draw big, scale down for anti-aliasing
out = (
    Path(sys.argv[1])
    if len(sys.argv) > 1
    else Path(__file__).resolve().parents[1] / "custom_components/casomes/brand"
)
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

BLUE = (25, 118, 210, 255)
LIGHT = (100, 181, 246, 255)
WHITE = (255, 255, 255, 255)
INK = (38, 50, 56, 255)
GREEN = (46, 125, 50, 255)
GREY = (176, 190, 197, 255)


def u(x: float) -> int:  # units on a 100 grid
    return int(x * S / 100)


# drop: a circle with a triangle on top
cx, cy, r = 42, 58, 30
d.ellipse([u(cx - r), u(cy - r), u(cx + r), u(cy + r)], fill=BLUE)
d.polygon([(u(cx), u(4)), (u(cx - r * 0.87), u(cy - r * 0.5)), (u(cx + r * 0.87), u(cy - r * 0.5))], fill=BLUE)
# highlight
d.ellipse([u(cx - 19), u(cy - 6), u(cx - 9), u(cy + 14)], fill=LIGHT)

# bill badge, bottom right
bx0, by0, bx1, by1 = 58, 50, 94, 96
d.rounded_rectangle([u(bx0) - u(2.5), u(by0) - u(2.5), u(bx1) + u(2.5), u(by1) + u(2.5)], radius=u(7), fill=(0, 0, 0, 0))
d.rounded_rectangle([u(bx0), u(by0), u(bx1), u(by1)], radius=u(5), fill=WHITE, outline=INK, width=u(2.4))
for i, w in enumerate((24, 18, 24)):
    y = by0 + 10 + i * 8
    d.rounded_rectangle([u(bx0 + 6), u(y), u(bx0 + 6 + w), u(y + 3)], radius=u(1.5), fill=GREY)
# check mark: paid
d.line([(u(bx0 + 9), u(by1 - 13)), (u(bx0 + 15), u(by1 - 7)), (u(bx0 + 27), u(by1 - 19))], fill=GREEN, width=u(3.6), joint="curve")

bbox = img.getbbox()
img = img.crop(bbox)
w, h = img.size
side = max(w, h)
square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
square.paste(img, ((side - w) // 2, (side - h) // 2))
out.mkdir(parents=True, exist_ok=True)
for name, px in (("icon.png", 256), ("icon@2x.png", 512), ("logo.png", 256), ("logo@2x.png", 512)):
    square.resize((px, px), Image.LANCZOS).save(out / name, optimize=True)

print("ok", bbox)
