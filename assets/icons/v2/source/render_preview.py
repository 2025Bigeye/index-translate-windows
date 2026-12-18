"""Render PNG previews of the v2 icon set with resvg (pure vector rasterizer).

Requires `resvg-py` (pip install resvg-py). A copy was unpacked to
assets/icons/v2/_piptmp/site for the initial render; re-create it or install
the package normally if this script cannot import resvg_py.

Usage: python render_preview.py [icons_dir] [out_dir]

Outputs (in out_dir):
  <name>-256.png        transparent PNG of each icon at 256 px
  overview.png          all seven icons on light / mid / dark wallpaper strips,
                        each at 128 / 48 / 32 / 24 / 16 px
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_piptmp" / "site"))
import resvg_py  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

SRC = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE
OUT = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else HERE.parent / "preview"
OUT.mkdir(parents=True, exist_ok=True)

NAMES = ["app", "cli", "service-start", "service-stop", "self-check", "config", "uninstall"]
SIZES = [128, 48, 32, 24, 16]
BGS = [("#FFFFFF", "light"), ("#8C8F94", "mid"), ("#1E2430", "dark")]


def render(name, px):
    data = resvg_py.svg_to_bytes(svg_path=str(SRC / f"{name}.svg"), width=px, height=px)
    return Image.open(__import__("io").BytesIO(data)).convert("RGBA")


def bbox_report(name):
    im = render(name, 512)
    box = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return {
        "bbox_64": [round(v / 8, 2) for v in (x0, y0, x1, y1)],
        "w_pct": round(w / 512 * 100, 1),
        "h_pct": round(h / 512 * 100, 1),
        "cx_off": round(((x0 + x1) / 2 - 256) / 512 * 100, 1),
        "cy_off": round(((y0 + y1) / 2 - 256) / 512 * 100, 1),
    }


# 1) individual transparent PNGs
for n in NAMES:
    render(n, 256).save(OUT / f"{n}-256.png")

# 2) overview sheet
PAD, GAP, LBL = 28, 26, 30
colw = sum(SIZES) + GAP * (len(SIZES) - 1)
rowh = max(SIZES) + LBL
W = PAD * 2 + len(NAMES) * colw + (len(NAMES) - 1) * 40
H = PAD * 2 + len(BGS) * (rowh + 24)
sheet = Image.new("RGBA", (W, H), (243, 244, 246, 255))
d = ImageDraw.Draw(sheet)
for r, (bg, _) in enumerate(BGS):
    y0 = PAD + r * (rowh + 24)
    d.rounded_rectangle((PAD - 12, y0 - 12, W - PAD + 12, y0 + rowh + 8), radius=14, fill=bg)
    for c, n in enumerate(NAMES):
        x = PAD + c * (colw + 40)
        d.text((x, y0), n, fill=(150, 156, 164))
        cx = x
        for s in SIZES:
            im = render(n, s)
            sheet.alpha_composite(im, (cx, y0 + LBL + (max(SIZES) - s)))
            cx += s + GAP
sheet.convert("RGB").save(OUT / "overview.png")

print("out:", OUT)
for n in NAMES:
    print(f"{n:15s}", bbox_report(n))
