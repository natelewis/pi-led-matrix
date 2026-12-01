"""Color conversion, parsing, and CSS3 color table helpers backed by Pillow."""

from collections.abc import Mapping
import colorsys
import math
import random

from PIL import ImageColor

_INDEX_MAP = {"r": 0, "g": 1, "b": 2}


def clamp_rgb(rgb_color):
    """Clamp a 3-channel RGB sequence to an ``(r, g, b)`` 0..255 int tuple."""
    channels = []
    for channel in rgb_color[:3]:
        try:
            fval = float(channel)
            if not math.isfinite(fval):
                fval = 0.0
        except (TypeError, ValueError):
            fval = 0.0
        channels.append(max(0, min(255, int(round(fval)))))
    while len(channels) < 3:
        channels.append(0)
    return (channels[0], channels[1], channels[2])


def hsv_color(h, s=0.9, v=1.0):
    """Convert normalized HSV ``(0..1)`` into an ``(r, g, b)`` 0..255 tuple."""
    if not (math.isfinite(h) and math.isfinite(s) and math.isfinite(v)):
        return (0, 0, 0)
    r, g, b = colorsys.hsv_to_rgb(
        h % 1.0, max(0.0, min(1.0, float(s))), max(0.0, min(1.0, float(v)))
    )
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def swap_colors(rgb_color, order="rgb"):
    """Reorder RGB color channels according to `order` (e.g. 'grb', 'bgr')."""
    return tuple(rgb_color[_INDEX_MAP[char]] for char in order)


def random_color():
    """Generate a random RGB color tuple with channels in [0, 255]."""
    return (random.randrange(256), random.randrange(256), random.randrange(256))


def get_color(name):
    """Resolve any standard CSS3 color name (or hex string) to an (r, g, b) tuple."""
    rgb = ImageColor.getrgb(name)
    return (rgb[0], rgb[1], rgb[2])


class _CssColorMap(Mapping):
    """Dict-like view over Pillow's CSS3 color names for backwards compatibility."""

    def __getitem__(self, key):
        try:
            return get_color(key)
        except ValueError as exc:
            raise KeyError(key) from exc

    def __iter__(self):
        return iter(ImageColor.colormap)

    def __len__(self):
        return len(ImageColor.colormap)

    def __contains__(self, key):
        return isinstance(key, str) and key.lower() in ImageColor.colormap


COLOR_MAP = _CssColorMap()


def parse_color(value, default=(255, 255, 255)):
    """Parse a hex string ('#rrggbb' / '#rgb'), CSS color name, or RGB sequence."""
    if isinstance(value, str):
        text = value.strip().lower()
        if text in COLOR_MAP:
            return COLOR_MAP[text]
        hex_str = text[1:] if text.startswith("#") else text
        if len(hex_str) == 3:
            hex_str = "".join(ch * 2 for ch in hex_str)
        if len(hex_str) == 6:
            try:
                return (
                    int(hex_str[0:2], 16),
                    int(hex_str[2:4], 16),
                    int(hex_str[4:6], 16),
                )
            except ValueError:
                return default
        return default

    if isinstance(value, (list, tuple)) and len(value) == 3:
        channels = []
        for c in value:
            if isinstance(c, bool):
                return default
            try:
                fval = float(c)
                if not math.isfinite(fval):
                    return default
                channels.append(max(0, min(255, int(round(fval)))))
            except (TypeError, ValueError, OverflowError):
                return default
        return tuple(channels)

    return default
