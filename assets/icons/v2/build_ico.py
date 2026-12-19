"""Package the approved v2 SVG artwork as multi-size transparent Windows ICOs.

The SVG sources are read-only inputs. Each ICO frame is rendered from vector at
its native target size (not resized from one bitmap). Frames 16..128 are 32-bit
DIBs with an AND mask; 256 is a PNG-compressed frame as Windows expects.

Requirements: Python 3.10+, Pillow, resvg-py.
Usage: python build_ico.py [output_dir]
"""
from __future__ import annotations

import io
import struct
import sys
from pathlib import Path

import resvg_py
from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE / "source"
OUT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE / "ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
# gui is the same approved app artwork, packaged under the name used by the GUI.
ICONS = {
    "app": "app.svg",
    "gui": "app.svg",
    "cli": "cli.svg",
    "service-start": "service-start.svg",
    "service-stop": "service-stop.svg",
    "self-check": "self-check.svg",
    "config": "config.svg",
    "uninstall": "uninstall.svg",
}
# Tray status icons: approved app artwork with a small status dot added in memory
# (sources stay untouched). running = green dot, stopped = grey dot, with a
# thin white ring so the dot reads on both dark and light taskbars.
TRAY_DOTS = {
    "tray-running": ("#1E9E62", "7.2"),
    "tray-stopped": ("#8C8F94", "7.2"),
}


def render(svg_path: Path, px: int) -> Image.Image:
    raw = resvg_py.svg_to_bytes(svg_path=str(svg_path), width=px, height=px)
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    if im.size != (px, px):
        raise ValueError(f"{svg_path.name}: rendered {im.size}, expected {(px, px)}")
    return im


def dib_frame(im: Image.Image) -> bytes:
    """32-bit bottom-up BGRA DIB with the legacy 1-bit AND mask."""
    w, h = im.size
    pw = im.load()
    bgra = bytearray()
    mask_stride = ((w + 31) // 32) * 4
    mask = bytearray(mask_stride * h)
    pixels = []
    for y in range(h - 1, -1, -1):
        for x in range(w):
            r, g, b, a = pw[x, y]
            bgra.extend((b, g, r, a))
            pixels.append((x, y, a))
    # AND mask is bottom-up too; 1 = transparent, 0 = opaque.
    for x, y, a in pixels:
        row = h - 1 - y
        if a == 0:
            mask[row * mask_stride + x // 8] |= 1 << (7 - (x % 8))
    header = struct.pack(
        "<IIIHHIIIIII", 40, w, h * 2, 1, 32, 0, len(bgra) + len(mask), 0, 0, 0, 0
    )
    return header + bytes(bgra) + bytes(mask)


def png_frame(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def tray_svg_sources() -> dict[str, str]:
    """Return SVG markup for tray variants, derived from the approved app.svg."""
    base = (SRC / "app.svg").read_text(encoding="utf-8")
    marker = "</svg>"
    if marker not in base:
        raise ValueError("app.svg has no closing </svg>")
    out = {}
    for name, (color, radius) in TRAY_DOTS.items():
        dot = (
            f'  <circle cx="49.5" cy="49.5" r="{radius}" fill="#FFFFFF" fill-opacity="0.95"/>\n'
            f'  <circle cx="49.5" cy="49.5" r="5.4" fill="{color}"/>\n'
        )
        out[name] = base.replace(marker, dot + marker)
    return out


def build_ico_from_markup(markup: str, dst: Path) -> list[int]:
    """Render an in-memory SVG string to a multi-size ICO."""
    frames = []
    for px in SIZES:
        raw_svg = resvg_py.svg_to_bytes(svg_string=markup, width=px, height=px)
        im = Image.open(io.BytesIO(raw_svg)).convert("RGBA")
        if im.size != (px, px):
            raise ValueError(f"{dst.name}: rendered {im.size}, expected {(px, px)}")
        raw = png_frame(im) if px >= 256 else dib_frame(im)
        frames.append((px, raw))
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = len(header) + 16 * len(frames)
    entries, payload = [], []
    for px, raw in frames:
        entries.append(struct.pack(
            "<BBBBHHII", 0 if px == 256 else px, 0 if px == 256 else px,
            0, 0, 1, 32, len(raw), offset
        ))
        payload.append(raw)
        offset += len(raw)
    dst.write_bytes(header + b"".join(entries) + b"".join(payload))
    return list(SIZES)


def build_ico(svg_path: Path, dst: Path) -> list[int]:
    frames = []
    for px in SIZES:
        im = render(svg_path, px)
        raw = png_frame(im) if px >= 256 else dib_frame(im)
        frames.append((px, raw))
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = len(header) + 16 * len(frames)
    entries, payload = [], []
    for px, raw in frames:
        entries.append(struct.pack(
            "<BBBBHHII", 0 if px == 256 else px, 0 if px == 256 else px,
            0, 0, 1, 32, len(raw), offset
        ))
        payload.append(raw)
        offset += len(raw)
    dst.write_bytes(header + b"".join(entries) + b"".join(payload))
    return list(SIZES)


def verify_ico(path: Path) -> dict[int, Image.Image]:
    """Read back each frame via Pillow's independent ICO decoder."""
    data = path.read_bytes()
    reserved, typ, count = struct.unpack_from("<HHH", data, 0)
    if (reserved, typ, count) != (0, 1, len(SIZES)):
        raise ValueError(f"{path.name}: bad ICO header {(reserved, typ, count)}")
    got: dict[int, Image.Image] = {}
    for size in SIZES:
        with Image.open(path) as img:
            img.size = (size, size)
            frame = img.ico.getimage((size, size)).convert("RGBA")
        if frame.size != (size, size):
            raise ValueError(f"{path.name}: decoded frame size mismatch")
        alpha = frame.getchannel("A")
        lo, hi = alpha.getextrema()
        # Thin 16px antialiased strokes may peak just under 255; require solid coverage.
        if lo != 0 or hi < 200:
            raise ValueError(f"{path.name}: alpha extrema {(lo, hi)} at {size}px")
        corners = [frame.getpixel(p)[3] for p in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1))]
        if max(corners) != 0:
            raise ValueError(f"{path.name}: non-transparent corner at {size}px: {corners}")
        bbox = alpha.getbbox()
        if not bbox:
            raise ValueError(f"{path.name}: empty frame at {size}px")
        got[size] = frame
    return got


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, svg in ICONS.items():
        path = OUT / f"{name}.ico"
        build_ico(SRC / svg, path)
        frames = verify_ico(path)
        print(f"{name:14s} {path.stat().st_size:6d} bytes  sizes={','.join(map(str, frames))}  (source {svg})")
    for name, markup in tray_svg_sources().items():
        path = OUT / f"{name}.ico"
        build_ico_from_markup(markup, path)
        frames = verify_ico(path)
        print(f"{name:14s} {path.stat().st_size:6d} bytes  sizes={','.join(map(str, frames))}  (source app.svg + status dot)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
