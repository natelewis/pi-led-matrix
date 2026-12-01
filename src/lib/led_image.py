from collections.abc import Mapping
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageEnhance


def reset(rgb_color, pixel_height, pixel_width):
    """
    Resets the image with the specified RGB color.

    Args:
            rgb_color (tuple): A tuple containing the RGB values of the color.
            pixel_height (int): The height of the image in pixels.
            pixel_width (int): The width of the image in pixels.

    Returns:
            numpy.ndarray: A numpy array representing the reset image.
    """
    r, g, b = rgb_color
    return np.full([pixel_height, pixel_width, 3], [r, g, b], np.uint8)


def enhance(image, color, contrast):
    """Adjust saturation (`color`) and `contrast` on an RGB uint8 numpy frame."""
    if color == 1.0 and contrast == 1.0:
        return image
    rgb_image = Image.fromarray(image, mode="RGB")
    if color != 1.0:
        rgb_image = ImageEnhance.Color(rgb_image).enhance(color)
    if contrast != 1.0:
        rgb_image = ImageEnhance.Contrast(rgb_image).enhance(contrast)
    return np.array(rgb_image)


def gradient(pixel_height, pixel_width, top_rgb, bottom_rgb, mid_rgb=None, mid_pos=0.55):
    """Build a vertical 2-stop or 3-stop RGB gradient frame."""
    h = max(1, int(pixel_height))
    w = max(1, int(pixel_width))
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    top = np.array(top_rgb[:3], dtype=np.float32)
    bot = np.array(bottom_rgb[:3], dtype=np.float32)
    if mid_rgb is not None:
        mid = np.array(mid_rgb[:3], dtype=np.float32)
        mp_val = float(mid_pos) if math.isfinite(mid_pos) else 0.55
        mp = max(0.05, min(0.95, mp_val))
        t1 = np.clip(ys / mp, 0.0, 1.0)
        t2 = np.clip((ys - mp) / (1.0 - mp), 0.0, 1.0)
        grad = np.where(ys < mp, top + (mid - top) * t1, mid + (bot - mid) * t2)
    else:
        grad = top + (bot - top) * ys
    frame = np.empty((h, w, 3), dtype=np.uint8)
    frame[:, :, :] = np.clip(np.rint(grad[:, None, :]), 0, 255).astype(np.uint8)
    return frame


def decay(frame, factor=0.85):
    """Multiply every pixel in ``frame`` by ``factor`` in-place for smooth motion trails."""
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or not math.isfinite(factor):
        return
    scale = max(0.0, float(factor))
    faded = np.clip(frame.astype(np.float32) * scale, 0.0, 255.0)
    frame[:] = faded.astype(np.uint8)


def add_pixel(frame, pos, rgb_color):
    """Additively blend ``rgb_color`` into a single pixel on ``frame`` (clamped to 255)."""
    if not isinstance(frame, np.ndarray) or frame.ndim != 3 or not pos or len(pos) < 2:
        return
    x, y = pos[0], pos[1]
    if not (math.isfinite(x) and math.isfinite(y)):
        return
    h, w = frame.shape[:2]
    ix, iy = int(round(x)), int(round(y))
    if 0 <= ix < w and 0 <= iy < h:
        for ch in range(3):
            val = int(frame[iy, ix, ch]) + int(rgb_color[ch])
            frame[iy, ix, ch] = max(0, min(255, val))


def bloom(frame, radius=2, strength=0.45, threshold=130.0):
    """Apply a fast Gaussian bright-pass bloom directly onto ``frame`` in-place."""
    if (
        not isinstance(frame, np.ndarray)
        or frame.ndim != 3
        or not (math.isfinite(radius) and math.isfinite(strength) and math.isfinite(threshold))
    ):
        return
    clamped_strength = max(0.0, min(2.0, float(strength)))
    if clamped_strength <= 0.0:
        return
    k = max(3, int(radius) * 2 + 1)
    buf = frame.astype(np.float32)
    bright = np.maximum(buf - float(threshold), 0.0)
    glow = cv2.GaussianBlur(bright, (k, k), 0)
    frame[:] = np.clip(buf + glow * clamped_strength, 0.0, 255.0).astype(np.uint8)


def _is_number(value):
    return isinstance(value, (int, float, np.number)) and not isinstance(value, bool)


def _is_single_point(item):
    if isinstance(item, Mapping):
        return "x" in item and "y" in item
    if isinstance(item, np.ndarray):
        return item.ndim == 1 and item.size == 2
    if isinstance(item, (list, tuple)) and len(item) == 2:
        return _is_number(item[0]) and _is_number(item[1])
    return False


def _clean_polygon(raw_points, min_vertices):
    if isinstance(raw_points, np.ndarray):
        arr = raw_points
        if arr.ndim == 3 and arr.shape[1] == 1 and arr.shape[2] == 2:
            arr = arr.reshape(-1, 2)
        if arr.ndim != 2 or arr.shape[1] < 2:
            return None
        iterable = arr
    elif isinstance(raw_points, (list, tuple)):
        iterable = raw_points
    else:
        return None

    clean_pts = []
    for pt in iterable:
        if isinstance(pt, Mapping) and "x" in pt and "y" in pt:
            try:
                px, py = float(pt["x"]), float(pt["y"])
            except (TypeError, ValueError):
                continue
        elif isinstance(pt, (list, tuple, np.ndarray)) and len(pt) >= 2:
            try:
                px, py = float(pt[0]), float(pt[1])
            except (TypeError, ValueError):
                continue
        else:
            continue
        if math.isfinite(px) and math.isfinite(py):
            clean_pts.append([int(round(px)), int(round(py))])

    if len(clean_pts) < min_vertices:
        return None
    return np.array(clean_pts, dtype=np.int32)


def normalize_polygons(points, min_vertices=3):
    """Normalize polygon input into a list of OpenCV ``int32`` vertex arrays.

    Accepts a single polygon as ``[(x, y), ...]``, ``[{"x": x, "y": y}, ...]``, or a 2D
    NumPy array, as well as a list of multiple polygons (including ``[np.array(...)]``).
    """
    if points is None:
        return []

    if isinstance(points, np.ndarray):
        if points.ndim == 3 and points.shape[1] != 1 and points.shape[2] == 2:
            raw_polys = [points[i] for i in range(points.shape[0])]
        else:
            raw_polys = [points]
    elif isinstance(points, (list, tuple)):
        non_null = [item for item in points if item is not None]
        if not non_null:
            return []
        if _is_single_point(non_null[0]):
            raw_polys = [points]
        else:
            raw_polys = non_null
    else:
        return []

    result = []
    for raw_poly in raw_polys:
        cleaned = _clean_polygon(raw_poly, min_vertices=min_vertices)
        if cleaned is not None:
            result.append(cleaned)
    return result


def sprite(self, sprite_map, start, color_map, scale=1, flip_x=False, centered=False):
    """
    Renders a sprite on the LED matrix.

    Args:
            sprite_map (list): A 2D list or sequence of strings representing the sprite.
            start (tuple): The upper-left position (or center when ``centered=True``).
            color_map (dict): A dictionary mapping pixel characters to RGB colors.
            scale (int): Integer pixel scale factor (default ``1``).
            flip_x (bool): Mirror the sprite horizontally when ``True``.
            centered (bool): Treat ``start`` as the sprite center instead of upper-left.

    Returns:
            None
    """
    if not sprite_map or not color_map or not start or len(start) < 2:
        return
    start_x, start_y = start[0], start[1]
    if not (math.isfinite(start_x) and math.isfinite(start_y)):
        return
    sc = max(1, int(scale))
    sh = len(sprite_map)
    sw = max((len(row) for row in sprite_map), default=0)
    if centered:
        left = int(round(start_x - (sw * sc) / 2.0))
        top = int(round(start_y - (sh * sc) / 2.0))
    else:
        left = int(round(start_x))
        top = int(round(start_y))

    frame = getattr(self, "frame", None)
    use_frame = isinstance(frame, np.ndarray) and frame.ndim == 3
    h, w = frame.shape[:2] if use_frame else (0, 0)
    map_color = getattr(self, "_map_color", lambda c: c)

    for ry, row in enumerate(sprite_map):
        iter_row = row[::-1] if flip_x else row
        y0, y1 = top + ry * sc, top + (ry + 1) * sc
        if use_frame and (y1 <= 0 or y0 >= h):
            continue
        for rx, ch in enumerate(iter_row):
            if ch == " " or ch not in color_map:
                continue
            col = color_map[ch]
            x0, x1 = left + rx * sc, left + (rx + 1) * sc
            if use_frame:
                if x1 <= 0 or x0 >= w:
                    continue
                frame[max(0, y0) : min(h, y1), max(0, x0) : min(w, x1)] = map_color(col)
            else:
                for py in range(y0, y1):
                    for px in range(x0, x1):
                        self.pixel((px, py), col)


def scale_sprite(sprite_map, scale):
    """Scale a 2D sprite (list of strings or char lists) by an integer factor."""
    if scale <= 1:
        return sprite_map
    return [
        [cell for cell in row for _ in range(scale)]
        for row in sprite_map
        for _ in range(scale)
    ]


def resolve_effect_asset(effect_dir, raw_file, label="Media"):
    """Validate that `raw_file` resolves to an existing file inside `effect_dir`."""
    if not isinstance(raw_file, str) or not raw_file.strip():
        raise ValueError(f"Missing {label.lower()} file in effect config.")
    base_dir = Path(effect_dir).resolve()
    candidate = (base_dir / raw_file.strip()).resolve()
    try:
        candidate.relative_to(base_dir)
    except ValueError as exc:
        raise ValueError(
            f"{label} path must reside inside the {label.lower()} effect directory."
        ) from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"{label} file not found: {raw_file}")
    return candidate
