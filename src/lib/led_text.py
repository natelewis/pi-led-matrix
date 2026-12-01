"""Backwards-compatible matrix.text() and matrix.neon_text() helpers backed by led_fonts."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from lib.led_fonts import Pixel5x7Font, load_font


def text(self, message, start, font_size, rgb_color, ttf_file="dosis.ttf"):
    """Draw text onto matrix.frame using cached fonts with safe fallback."""
    image = Image.fromarray(self.frame)
    font = load_font(ttf_file, int(font_size))
    if isinstance(font, Pixel5x7Font):
        mask = font.render_mask(str(message))
        color_img = Image.new("RGB", mask.size, tuple(int(c) for c in rgb_color))
        image.paste(color_img, (int(start[0]), int(start[1])), mask)
    else:
        draw = ImageDraw.Draw(image)
        draw.text(
            (int(start[0]), int(start[1])),
            str(message),
            font=font,
            fill=tuple(int(c) for c in rgb_color),
        )
    self.image(image)


def neon_text(
    self,
    message,
    y_center,
    rgb_color=(255, 255, 255),
    glow=(0, 220, 255),
    ttf_file="dosis.ttf",
    font_size=None,
):
    """Draw horizontally centered text with an optional soft Gaussian glow onto matrix.frame."""
    label = str(message or "").strip()
    if not label or not math.isfinite(y_center):
        return
    h, w = self.frame.shape[:2]
    if font_size is None or not math.isfinite(font_size):
        size = max(8, int(round(h * 0.28)))
    else:
        size = max(1, int(round(font_size)))
    font = load_font(ttf_file, size)
    base = Image.fromarray(self.frame, mode="RGB").convert("RGBA")

    if isinstance(font, Pixel5x7Font):
        mask = font.render_mask(label)
        tw, th = mask.size
        x = int(round((w - tw) / 2.0))
        y = int(round(y_center - th / 2.0))
        if glow is not None and any(glow):
            gr, gg, gb = int(glow[0]), int(glow[1]), int(glow[2])
            glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            glow_layer.paste((gr, gg, gb, 210), (x, y), mask)
            glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=2.0))
            base = Image.alpha_composite(base, glow_layer)
        cr, cg, cb = int(rgb_color[0]), int(rgb_color[1]), int(rgb_color[2])
        fg_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        fg_layer.paste((cr, cg, cb, 255), (x, y), mask)
        base = Image.alpha_composite(base, fg_layer)
    else:
        scratch = ImageDraw.Draw(Image.new("RGBA", (w, h), (0, 0, 0, 0)))
        bbox = scratch.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = int(round((w - tw) / 2.0 - bbox[0]))
        y = int(round(y_center - th / 2.0 - bbox[1]))
        if glow is not None and any(glow):
            gr, gg, gb = int(glow[0]), int(glow[1]), int(glow[2])
            glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(glow_layer).text((x, y), label, font=font, fill=(gr, gg, gb, 210))
            glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=2.0))
            base = Image.alpha_composite(base, glow_layer)
        cr, cg, cb = int(rgb_color[0]), int(rgb_color[1]), int(rgb_color[2])
        fg_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(fg_layer).text((x, y), label, font=font, fill=(cr, cg, cb, 255))
        base = Image.alpha_composite(base, fg_layer)

    self.frame[:] = np.array(base.convert("RGB"), dtype=np.uint8)


def fit_font_size(label, max_w, max_h, ttf_file="dosis.ttf", min_size=4):
    """Pick the largest font size whose rendered bounding box fits within max_w x max_h."""
    best = min_size
    for size in range(min_size, max(min_size + 1, max_h * 2)):
        font = load_font(ttf_file, size)
        bbox = font.getbbox(label)
        if (bbox[2] - bbox[0]) <= max_w and (bbox[3] - bbox[1]) <= max_h:
            best = size
        else:
            break
    return best


def centered_pos(label, font_size, width, height, ttf_file="dosis.ttf"):
    """Return top-left draw position so `label` is visually centered in width x height."""
    bbox = load_font(ttf_file, font_size).getbbox(label)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    return ((width - text_w) // 2 - bbox[0], (height - text_h) // 2 - bbox[1])
