"""Text-only verification of the v2 icons: XML validity, no background plates,
alpha silhouette (ASCII), ink coverage at 16/24/32/48 px. No image viewer needed."""
import io, sys, xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "_piptmp" / "site"))
import resvg_py  # noqa: E402
from PIL import Image  # noqa: E402

NAMES = ["app", "cli", "service-start", "service-stop", "self-check", "config", "uninstall"]
SRC = HERE


def render(name, px):
    return Image.open(io.BytesIO(resvg_py.svg_to_bytes(
        svg_path=str(SRC / f"{name}.svg"), width=px, height=px))).convert("RGBA")


def ascii_silhouette(name, px=40):
    im = render(name, px)
    a = im.getchannel("A")
    rows = []
    for y in range(px):
        line = ""
        for x in range(px):
            v = a.getpixel((x, y))
            line += "#" if v > 170 else ("+" if v > 90 else ("." if v > 25 else " "))
        rows.append(line.rstrip())
    return "\n".join(rows)


ok = True
for n in NAMES:
    p = SRC / f"{n}.svg"
    root = ET.parse(p).getroot()
    tag = root.tag.split("}")[-1]
    vb = root.get("viewBox")
    # background-plate audit: any full-canvas rect / big filled shapes?
    rects = [e for e in root.iter() if e.tag.split("}")[-1] == "rect"]
    plates = [r for r in rects
              if float(r.get("width", 0)) >= 60 and float(r.get("height", 0)) >= 60]
    ext = [e for e in root.iter()
           if e.tag.split("}")[-1] in ("image", "use", "text", "foreignObject")]
    href = [e.get("{http://www.w3.org/1999/xlink}href") or e.get("href")
            for e in root.iter() if e.get("{http://www.w3.org/1999/xlink}href") or e.get("href")]
    # corner transparency (must be empty: no plate)
    big = render(n, 256)
    corners = [big.getpixel(c)[3] for c in ((2, 2), (253, 2), (2, 253), (253, 253),
                                             (128, 2), (128, 253), (2, 128), (253, 128))]
    cov = {}
    for s in (16, 24, 32, 48):
        im = render(n, s)
        al = im.getchannel("A")
        solid = sum(1 for v in al.getdata() if v > 128)
        cov[s] = round(solid / (s * s) * 100, 1)
    problems = []
    if tag != "svg" or vb not in ("0 0 64 64", "0 0 96 96"):
        problems.append(f"root/viewBox {tag} {vb}")
    if plates:
        problems.append("full-canvas rect plate")
    if ext or href:
        problems.append(f"external/text elements {ext} {href}")
    if max(corners) > 0:
        problems.append(f"edge pixels not transparent {corners}")
    if problems:
        ok = False
    print(f"== {n}  viewBox={vb}  ink%@16/24/32/48={cov}  {'OK' if not problems else problems}")

print("\n--- silhouettes at 40px ---")
for n in NAMES:
    print(f"\n[{n}]")
    print(ascii_silhouette(n))
print("\nALL CHECKS PASS" if ok else "\nPROBLEMS FOUND")
