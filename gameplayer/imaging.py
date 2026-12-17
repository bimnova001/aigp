"""Frame preprocessing: downscale (never upscale), normalised grid overlay, JPEG."""
from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont


@dataclass
class ProcessedFrame:
    image: Image.Image  # RGB
    jpeg: bytes


def _to_rgb_black_bg(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    if image.mode == "L":
        return image.convert("RGB")
    if image.mode == "I;16" or image.mode == "I":
        # 16-bit greyscale -> 8-bit
        return image.point(lambda v: v * (1 / 256)).convert("L").convert("RGB")
    return image.convert("RGB")


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=max(8, size))
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _draw_grid(image: Image.Image) -> Image.Image:
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    line_w = max(1, int(round(min(w, h) / 320)))
    line_color = (235, 235, 235, 110)
    shadow_color = (0, 0, 0, 90)

    # Grid lines every 100 units in the 0-1000 normalised coordinate system.
    for i in range(1, 10):
        x = int(round(i * w / 10.0))
        y = int(round(i * h / 10.0))
        draw.line([(x, 0), (x, h)], fill=line_color, width=line_w)
        draw.line([(0, y), (w, y)], fill=line_color, width=line_w)

    # Frame border
    draw.rectangle([0, 0, max(0, w - 1), max(0, h - 1)], outline=(235, 235, 235, 150), width=line_w)

    if w < 24 or h < 24:
        return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")

    font_size = max(9, int(round(min(w, h) * 0.024)))
    font = _font(font_size)
    labels = ["0", "100", "200", "300", "400", "500", "600", "700", "800", "900", "1000"]

    # Labels on top edge (x axis) and left edge (y axis), readable on light and dark.
    for i, text in enumerate(labels):
        cx = int(round(i * w / 10.0))
        cy = int(round(i * h / 10.0))
        # x labels along the top
        tx = min(max(2, cx - font_size), max(2, w - len(text) * font_size - 3))
        ty = 2
        for ox, oy, col in ((1, 1, (0, 0, 0, 220)), (0, 0, (255, 255, 255, 245))):
            draw.text((tx + ox, ty + oy), text, font=font, fill=col)
        # y labels along the left
        tx = 2
        ty = min(max(2, cy - font_size // 2), max(2, h - font_size - 3))
        for ox, oy, col in ((1, 1, (0, 0, 0, 220)), (0, 0, (255, 255, 255, 245))):
            draw.text((tx + ox, ty + oy), text, font=font, fill=col)

    # Small backdrop behind label corners for contrast on busy scenes.
    draw.rectangle([0, 0, w, font_size + 5], fill=(0, 0, 0, 0))
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def process_frame(
    image: Image.Image,
    *,
    width: int = 1024,
    quality: int = 80,
    grid: bool = True,
) -> ProcessedFrame:
    rgb = _to_rgb_black_bg(image)
    w, h = rgb.size
    if w <= 0 or h <= 0:
        raise ValueError("image has zero size")
    longest = max(w, h)
    scale = min(1.0, float(width) / float(longest)) if width > 0 else 1.0
    if scale < 1.0:
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        rgb = rgb.resize((new_w, new_h), Image.Resampling.LANCZOS)
    if grid:
        rgb = _draw_grid(rgb)
    buf = io.BytesIO()
    q = max(1, min(100, int(quality)))
    rgb.save(buf, format="JPEG", quality=q, optimize=False)
    return ProcessedFrame(image=rgb, jpeg=buf.getvalue())
