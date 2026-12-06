"""Draw the repository's social preview (1280 x 640): the icon, the name and what it does.

    python scripts/make_banner.py

Upload the result on GitHub: Settings → General → Social preview.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "custom_components/casomes/brand/icon@2x.png"
OUT = ROOT / ".github/social-preview.png"

W, H = 1280, 640
SCALE = 2  # draw big, scale down for anti-aliasing
BACKGROUND = (245, 249, 253)
BLUE = (25, 118, 210)
INK = (38, 50, 56)
GREY = (96, 125, 139)

# A font with Romanian letters (ă, ș): the first one found.
FONTS = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
BOLD = [
    ("/System/Library/Fonts/Helvetica.ttc", 1),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
    ("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", 0),
    ("C:/Windows/Fonts/arialbd.ttf", 0),
]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for path, index in BOLD if bold else [(f, 0) for f in FONTS]:
        if Path(path).exists():
            return ImageFont.truetype(path, size * SCALE, index=index)
    raise SystemExit("no TrueType font with Romanian letters found")


img = Image.new("RGB", (W * SCALE, H * SCALE), BACKGROUND)
d = ImageDraw.Draw(img)
d.rectangle((0, 0, 24 * SCALE, H * SCALE), fill=BLUE)

icon = Image.open(ICON).convert("RGBA").resize((300 * SCALE, 300 * SCALE), Image.LANCZOS)
img.paste(icon, (90 * SCALE, 170 * SCALE), icon)

x = 450 * SCALE
lines = [
    (170, "Compania de Apă Someș", font(56, bold=True), INK),
    (240, "myCAS for Home Assistant", font(40), BLUE),
    (325, "Water bills · Meter index · Water outages", font(30), INK),
    (370, "Read-only · Calendar · English, Română, Magyar", font(30), INK),
    (450, "Community-made. Not affiliated with Compania de Apă Someș.", font(22), GREY),
]
for y, text, f, colour in lines:
    d.text((x, y * SCALE), text, font=f, fill=colour)

OUT.parent.mkdir(exist_ok=True)
img.resize((W, H), Image.LANCZOS).save(OUT, optimize=True)
print(OUT)
