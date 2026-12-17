"""Imaging tests: resize rules, grid overlay, JPEG encode."""
from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageChops

from gameplayer.imaging import ProcessedFrame, process_frame


def _img(w: int, h: int, color=(30, 60, 90), mode="RGB") -> Image.Image:
    return Image.new(mode, (w, h), color)


def test_scales_longest_side_down_to_width_preserving_aspect():
    out = process_frame(_img(1600, 900), width=1024, grid=False)
    assert isinstance(out, ProcessedFrame)
    assert out.image.size == (1024, 576)
    assert out.image.mode == "RGB"
    out2 = process_frame(_img(900, 1600), width=1024, grid=False)
    assert out2.image.size == (576, 1024)


def test_does_not_upscale_small_images_and_non_16_9():
    out = process_frame(_img(640, 480), width=1024, grid=False)
    assert out.image.size == (640, 480)
    out = process_frame(_img(500, 500), width=1024, grid=False)
    assert out.image.size == (500, 500)
    out = process_frame(_img(1920, 1200), width=1024, grid=False)
    assert out.image.size == (1024, 640)
    out = process_frame(_img(100, 1000), width=512, grid=False)
    assert out.image.size == (51, 512)


def test_rgba_converted_to_rgb_jpeg_decodable():
    rgba = Image.new("RGBA", (800, 600), (200, 10, 10, 0))
    # a fully transparent red image must become black, not red
    out = process_frame(rgba, width=400, quality=90, grid=False)
    assert out.image.mode == "RGB"
    assert out.image.size == (400, 300)
    assert out.image.getpixel((10, 10)) == (0, 0, 0)
    decoded = Image.open(BytesIO(out.jpeg))
    assert decoded.format == "JPEG"
    assert decoded.size == (400, 300)
    assert decoded.mode == "RGB"
    # opaque RGBA keeps its colour
    opaque = Image.new("RGBA", (100, 100), (10, 20, 30, 255))
    out2 = process_frame(opaque, width=1024, grid=False)
    assert out2.image.getpixel((50, 50)) == (10, 20, 30)


def test_grid_overlay_changes_pixels_but_keeps_dimensions_and_zero_size_ok():
    src = _img(400, 300, (40, 40, 40))
    plain = process_frame(src, width=1024, grid=False)
    gridded = process_frame(src, width=1024, grid=True)
    assert gridded.image.size == plain.image.size == (400, 300)
    assert gridded.image.mode == "RGB"
    diff = ImageChops.difference(plain.image, gridded.image)
    assert diff.getbbox() is not None
    # JPEG still decodable and grid survives encoding (white-ish pixels exist)
    decoded = Image.open(BytesIO(gridded.jpeg)).convert("RGB")
    assert decoded.size == (400, 300)
    assert decoded.convert("L").getextrema()[1] > 150
    # odd tiny images do not crash
    for size in ((1, 1), (2, 2), (17, 5), (20, 300)):
        o = process_frame(_img(*size), width=1024, grid=True)
        assert o.image.size == size
        assert len(o.jpeg) > 0


def test_jpeg_quality_affects_size():
    src = Image.effect_noise((300, 300), 80).convert("RGB")
    low = process_frame(src, width=1024, quality=20, grid=False)
    high = process_frame(src, width=1024, quality=95, grid=False)
    assert len(low.jpeg) < len(high.jpeg)
