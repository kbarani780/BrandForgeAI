"""
BrandForge AI — Local Branded Card Renderer.

Draws social media graphics (headline, kicker, tagline, brand name) entirely on the
server with Pillow. No third-party API, no network, no quota: the same input always
produces the same image, so every post can get a platform-sized visual.

Fonts: Bitstream Vera (free licence) that already ships inside the ``reportlab``
dependency, so no font files need to be added to the project.
"""

from __future__ import annotations

import colorsys
import hashlib
import io
import os
import re
from typing import List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

RGB = Tuple[int, int, int]

# Curated dark palettes (start, end). All keep white text readable.
_PALETTES: Sequence[Tuple[RGB, RGB]] = (
    ((23, 37, 84), (99, 102, 241)),    # indigo
    ((6, 78, 59), (16, 185, 129)),     # emerald
    ((76, 5, 25), (225, 29, 72)),      # rose
    ((30, 41, 59), (14, 165, 233)),    # slate-sky
    ((67, 20, 7), (234, 88, 12)),      # ember
    ((46, 16, 101), (168, 85, 247)),   # violet
    ((12, 74, 110), (20, 184, 166)),   # ocean
    ((15, 23, 42), (37, 99, 235)),      # royal blue
)

_HEX_RE = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
LAYOUT_COUNT = 3


def _font_path(bold: bool) -> str:
    import reportlab

    base = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
    return os.path.join(base, "VeraBd.ttf" if bold else "Vera.ttf")


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(_font_path(bold), max(10, int(size)))


def _parse_hex(value: str) -> Optional[RGB]:
    m = _HEX_RE.search(value or "")
    if not m:
        return None
    h = m.group(1)
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _luminance(c: RGB) -> float:
    r, g, b = (v / 255 for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _darken(c: RGB, factor: float) -> RGB:
    return tuple(int(v * factor) for v in c)  # type: ignore[return-value]


def pick_palette(brand_name: str, brand_colors: Optional[Sequence[str]] = None) -> Tuple[RGB, RGB]:
    """Brand hex colours when provided (made dark enough for white text), else a stable palette per brand."""
    parsed = [c for c in (_parse_hex(x) for x in (brand_colors or [])) if c]
    if parsed:
        a = parsed[0]
        b = parsed[1] if len(parsed) > 1 else a
        if _luminance(a) > 0.35:
            a = _darken(a, 0.45)
        if _luminance(b) > 0.6:
            b = _darken(b, 0.7)
        if a == b:
            h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in a))
            b = tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h, s, min(1.0, v + 0.35)))  # type: ignore[assignment]
        return a, b
    digest = hashlib.sha256((brand_name or "brand").strip().lower().encode("utf-8")).digest()
    return _PALETTES[digest[0] % len(_PALETTES)]


def _gradient(size: Tuple[int, int], c1: RGB, c2: RGB) -> Image.Image:
    w, h = size
    mask = Image.linear_gradient("L").resize((w, h))
    return Image.composite(Image.new("RGB", size, c2), Image.new("RGB", size, c1), mask)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
    lines: List[str] = []
    current = ""
    for word in (text or "").split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _fit_headline(
    draw: ImageDraw.ImageDraw, text: str, max_width: int, max_height: int, start: int, minimum: int
) -> Tuple[ImageFont.FreeTypeFont, List[str], int]:
    size = start
    while True:
        font = _font(size, bold=True)
        lines = _wrap(draw, text, font, max_width)
        line_h = int(size * 1.18)
        if len(lines) * line_h <= max_height or size <= minimum:
            return font, lines[: max(1, max_height // line_h)], line_h
        size -= 4


def _clean(text: Optional[str], limit: int) -> str:
    cleaned = re.sub(r"[#*_`>]+", "", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > limit:
        cut = cleaned[:limit].rsplit(" ", 1)[0].rstrip(",;:-")
        cleaned = cut + "…"
    return cleaned


def render_card(
    *,
    width: int,
    height: int,
    brand_name: str,
    headline: str,
    kicker: Optional[str] = None,
    tagline: Optional[str] = None,
    brand_colors: Optional[Sequence[str]] = None,
    variant: Optional[str] = None,
    fmt: str = "jpeg",
) -> Tuple[bytes, str]:
    """
    Render one branded card. Returns (image_bytes, mime_type).
    ``variant`` (any string, e.g. the post id) picks one of three layouts deterministically.
    """
    c1, c2 = pick_palette(brand_name, brand_colors)
    seed = hashlib.sha256((variant or headline or brand_name).encode("utf-8")).digest()
    layout = seed[0] % LAYOUT_COUNT
    im = _gradient((width, height), c1, c2)
    d = ImageDraw.Draw(im, "RGBA")

    short = min(width, height)
    margin = int(short * 0.085)
    text_w = width - 2 * margin

    # Decoration per layout
    if layout == 0:
        d.ellipse((width * 0.55, -height * 0.25, width * 1.25, height * 0.45), fill=(255, 255, 255, 28))
        d.ellipse((-width * 0.2, height * 0.70, width * 0.4, height * 1.2), fill=(255, 255, 255, 22))
    elif layout == 1:
        d.rectangle((0, 0, int(short * 0.025), height), fill=(255, 255, 255, 190))
        for i in range(5):
            x = width - int(short * (0.12 + i * 0.07))
            d.line((x, 0, x - int(short * 0.4), height), fill=(255, 255, 255, 14), width=int(short * 0.03))
    else:
        d.rectangle((0, height - int(height * 0.16), width, height), fill=(0, 0, 0, 70))
        d.ellipse((width * 0.62, height * 0.08, width * 0.98, height * 0.08 + width * 0.36), outline=(255, 255, 255, 60), width=int(short * 0.008))

    top = margin
    if kicker:
        kf = _font(short * 0.028, bold=True)
        label = _clean(kicker, 32).upper()
        pad = int(short * 0.022)
        kw = int(d.textlength(label, font=kf)) + 2 * pad
        kh = int(short * 0.028 * 1.9)
        d.rounded_rectangle((margin, top, margin + kw, top + kh), kh // 2, fill=(255, 255, 255, 46))
        d.text((margin + pad, top + int(kh * 0.2)), label, font=kf, fill="white")
        top += kh

    foot = int(short * 0.07)
    area_top = top + int(height * 0.06)
    area_bottom = height - margin - foot
    tag_text = _clean(tagline, 110)
    tag_font = _font(short * 0.034)
    tag_lines = _wrap(d, tag_text, tag_font, text_w)[:3] if tag_text else []
    tag_h = len(tag_lines) * int(short * 0.05) + (int(short * 0.05) if tag_lines else 0)

    head_font, head_lines, line_h = _fit_headline(
        d,
        _clean(headline, 150) or brand_name,
        text_w,
        max(int(short * 0.2), area_bottom - area_top - tag_h),
        start=int(short * 0.085),
        minimum=int(short * 0.045),
    )
    block_h = len(head_lines) * line_h + tag_h
    y = area_top + max(0, (area_bottom - area_top - block_h) // 2)
    for line in head_lines:
        d.text((margin, y), line, font=head_font, fill="white")
        y += line_h
    if tag_lines:
        d.rectangle((margin, y + int(short * 0.012), margin + int(short * 0.09), y + int(short * 0.018)), fill=(255, 255, 255, 210))
        y += int(short * 0.05)
        for line in tag_lines:
            d.text((margin, y), line, font=tag_font, fill=(255, 255, 255, 228))
            y += int(short * 0.05)

    d.text((margin, height - margin - int(short * 0.04)), _clean(brand_name, 40), font=_font(short * 0.034, bold=True), fill="white")

    buf = io.BytesIO()
    fmt = (fmt or "jpeg").lower()
    if fmt in ("jpg", "jpeg"):
        im.save(buf, format="JPEG", quality=92, optimize=True)
        return buf.getvalue(), "image/jpeg"
    if fmt == "webp":
        im.save(buf, format="WEBP", quality=92)
        return buf.getvalue(), "image/webp"
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), "image/png"
