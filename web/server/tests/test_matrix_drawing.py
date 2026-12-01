"""Unit tests for the unified Matrix 2D drawing and color API."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

try:
    import cv2  # noqa: F401
    import numpy as np
    from PIL import Image  # noqa: F401

    HAS_GRAPHICS_DEPS = True
except ImportError:  # pragma: no cover - bare stdlib environment
    HAS_GRAPHICS_DEPS = False

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_DIR = str(REPO_ROOT / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)


@unittest.skipUnless(HAS_GRAPHICS_DEPS, "requires numpy, opencv-python, and Pillow")
class MatrixDrawingTestCase(unittest.TestCase):
    def setUp(self):
        import main as matrix_main  # pylint: disable=import-outside-toplevel

        self.matrix_main = matrix_main
        self.w = 128
        self.h = 72
        self.vm = object.__new__(matrix_main.VirtualMatrix)
        self.vm.frame = np.zeros((self.h, self.w, 3), dtype=np.uint8)

    def _new_live(self):
        lm = object.__new__(self.matrix_main.LiveMatrix)
        lm.frame = np.zeros((self.h, self.w, 3), dtype=np.uint8)
        return lm

    def test_hsv_color_gradient_and_decay(self):
        self.assertEqual(self.vm.hsv_color(0.0, 1.0, 1.0), (255, 0, 0))
        self.assertEqual(self.vm.hsv_color(1.0, 1.0, 1.0), (255, 0, 0))
        self.assertEqual(self.vm.hsv_color(float("nan"), 1.0, 1.0), (0, 0, 0))

        self.vm.gradient((10, 20, 30), (200, 100, 50), mid_rgb=(80, 90, 100), mid_pos=0.5)
        self.assertEqual(self.vm.frame.shape, (self.h, self.w, 3))
        self.assertEqual(tuple(self.vm.frame[0, 0]), (10, 20, 30))
        self.assertEqual(tuple(self.vm.frame[-1, 0]), (200, 100, 50))
        self.assertGreater(int(self.vm.frame[self.h // 2, 0, 0]), 60)

        self.vm.frame[:, :] = (100, 50, 20)
        self.vm.decay(0.5)
        self.assertEqual(tuple(self.vm.frame[0, 0]), (50, 25, 10))
        # Non-finite decay factor must be a safe no-op
        self.vm.decay(float("nan"))
        self.assertEqual(tuple(self.vm.frame[0, 0]), (50, 25, 10))

    def test_pixel_add_pixel_line_rect_and_circle(self):
        self.vm.pixel((5, 6), (10, 20, 30))
        self.vm.add_pixel((5, 6), (250, 10, 5))
        self.assertEqual(tuple(self.vm.frame[6, 5]), (255, 30, 35))

        # Out-of-bounds and NaN coordinates must be safely ignored
        self.vm.pixel((-5, 999), (255, 255, 255))
        self.vm.pixel((float("nan"), 10), (255, 255, 255))
        self.vm.add_pixel((-5, 999), (255, 255, 255))
        self.vm.add_pixel((float("nan"), 10), (255, 255, 255))

        self.vm.rectangle((10, 10), (18, 16), (40, 80, 120), -1)
        self.assertEqual(tuple(self.vm.frame[12, 12]), (40, 80, 120))

        self.vm.circle((64, 36), 6, (255, 120, 0), -1)
        self.assertEqual(tuple(self.vm.frame[36, 64]), (255, 120, 0))
        self.vm.circle((64, 36), -3, (0, 0, 0), -1)
        self.assertEqual(tuple(self.vm.frame[36, 64]), (255, 120, 0))

        self.vm.line((0, 0), (20, 0), (0, 255, 0), 1)
        self.assertEqual(tuple(self.vm.frame[0, 10]), (0, 255, 0))

    def test_ellipse_axis_aligned_rotated_and_guards(self):
        # Degenerate / non-finite calls must not draw pixels or raise
        self.vm.ellipse((64, 36), (0, 10), 0, (255, 0, 0), -1)
        self.vm.ellipse((64, 36), (-5, 10), 0, (255, 0, 0), -1)
        self.vm.ellipse((float("nan"), 36), (10, 5), 0, (255, 0, 0), -1)
        self.assertEqual(int((self.vm.frame.max(axis=2) > 0).sum()), 0)

        # Horizontal ellipse: wider along x than y
        self.vm.ellipse((64, 36), (16, 6), 0, (180, 90, 30), -1)
        self.assertEqual(tuple(self.vm.frame[36, 78]), (180, 90, 30))
        self.assertEqual(tuple(self.vm.frame[24, 64]), (0, 0, 0))

        # Rotated +45 deg clockwise (screen coords +x right, +y down)
        self.vm.frame[:] = 0
        self.vm.ellipse((64, 36), (18, 4), 45, (240, 200, 40), -1)
        # Point along +45 deg diagonal (+10, +10) should be filled; (-10, +10) should be empty
        self.assertEqual(tuple(self.vm.frame[46, 74]), (240, 200, 40))
        self.assertEqual(tuple(self.vm.frame[46, 54]), (0, 0, 0))

    def test_polyfill_and_polylines_formats_and_guards(self):
        # Degenerate inputs must not crash or draw
        self.vm.polyfill([(1, 1), (5, 5)], (255, 0, 0))
        self.vm.polyfill([None, (1, 1), (2, 2)], (255, 0, 0))
        self.assertEqual(int((self.vm.frame.max(axis=2) > 0).sum()), 0)

        # Flat list of (x, y) tuples
        self.vm.polyfill([(20, 10), (40, 10), (30, 30)], (255, 200, 0))
        self.assertEqual(tuple(self.vm.frame[16, 30]), (255, 200, 0))

        # Flat list of {"x", "y"} dicts
        self.vm.polyfill(
            [{"x": 80, "y": 20}, {"x": 100, "y": 20}, {"x": 90, "y": 40}],
            (0, 220, 180),
        )
        self.assertEqual(tuple(self.vm.frame[26, 90]), (0, 220, 180))

        # Legacy OpenCV list of NumPy int32 arrays
        legacy_tri = np.array([(5, 45), (25, 45), (15, 65)], dtype=np.int32)
        self.vm.polyfill([legacy_tri], (120, 80, 240))
        self.assertEqual(tuple(self.vm.frame[52, 15]), (120, 80, 240))

        # Polylines outline
        self.vm.polylines([(50, 50), (70, 50), (60, 65)], (255, 255, 255), 1)
        self.assertEqual(tuple(self.vm.frame[50, 60]), (255, 255, 255))

    def test_sprite_legacy_scaled_flipped_centered_and_clipped(self):
        # Legacy upper-left placement with 2D list
        self.vm.sprite([[" ", "x"], ["x", " "]], (2, 3), {"x": (255, 0, 128)})
        self.assertEqual(tuple(self.vm.frame[3, 3]), (255, 0, 128))
        self.assertEqual(tuple(self.vm.frame[4, 2]), (255, 0, 128))

        # Centered, scaled, flipped string sprite with '.' transparent
        self.vm.sprite(
            ["a..", "..."],
            (40, 20),
            {"a": (255, 255, 0)},
            scale=2,
            flip_x=True,
            centered=True,
        )
        # Flipped 'a' moves to right column of 3x2 grid (width 6, left=37 -> x=41..42, top=18 -> y=18..19)
        self.assertEqual(tuple(self.vm.frame[18, 41]), (255, 255, 0))
        self.assertEqual(tuple(self.vm.frame[18, 37]), (0, 0, 0))

        # Partially off-screen sprite must clip cleanly without error
        self.vm.sprite(["xx", "xx"], (-1, -1), {"x": (10, 20, 30)})
        self.assertEqual(tuple(self.vm.frame[0, 0]), (10, 20, 30))

    def test_bloom_and_neon_text(self):
        self.vm.circle((64, 36), 4, (255, 255, 255), -1)
        self.assertEqual(tuple(self.vm.frame[36, 70]), (0, 0, 0))
        self.vm.bloom(radius=2, strength=0.8, threshold=120.0)
        # Neighbor outside the original circle radius should now glow
        self.assertGreater(int(self.vm.frame[36, 70, 0]), 0)

        # TrueType neon_text
        self.vm.frame[:] = 0
        self.vm.neon_text("HI", y_center=36, rgb_color=(255, 255, 255), glow=(0, 220, 255))
        self.assertGreater(int(self.vm.frame.max()), 200)

        # Built-in pixel_5x7 neon_text
        self.vm.frame[:] = 0
        self.vm.neon_text(
            "OK",
            y_center=36,
            rgb_color=(255, 180, 0),
            glow=(255, 0, 120),
            font="pixel_5x7",
        )
        self.assertGreater(int(self.vm.frame.max()), 150)

    def test_live_matrix_applies_color_order_across_primitives(self):
        lm = self._new_live()
        prev_order = self.matrix_main.color_order
        prev_color = self.matrix_main.color
        prev_contrast = self.matrix_main.contrast
        displayed = []

        class _FakeBuf:
            def __init__(self):
                self.last = None

            def image(self, img):
                self.last = np.array(img)

            def display(self):
                displayed.append(self.last.copy())

        lm.buffers = [_FakeBuf()]
        lm.panel_width = self.w
        lm._last_mirror_time = 0.0
        try:
            self.matrix_main.color_order = "bgr"
            self.matrix_main.color = 1.0
            self.matrix_main.contrast = 1.0

            lm.gradient((10, 20, 30), (40, 50, 60))
            # Internal frame stays canonical RGB; show() swaps channels once at hardware output
            self.assertEqual(tuple(lm.frame[0, 0]), (10, 20, 30))
            lm.show(delay_ms=0)
            self.assertEqual(tuple(displayed[-1][0, 0]), (30, 20, 10))
            self.assertEqual(tuple(displayed[-1][-1, 0]), (60, 50, 40))

            lm.frame[:] = 0
            lm.ellipse((30, 15), (10, 5), 0, (10, 20, 30), -1)
            lm.add_pixel((30, 15), (5, 10, 15))
            lm.polyfill([(60, 10), (80, 10), (70, 30)], (100, 150, 200))
            lm.sprite(["x"], (2, 2), {"x": (11, 22, 33)})
            lm.show(delay_ms=0)
            self.assertEqual(tuple(displayed[-1][15, 30]), (45, 30, 15))
            self.assertEqual(tuple(displayed[-1][16, 70]), (200, 150, 100))
            self.assertEqual(tuple(displayed[-1][2, 2]), (33, 22, 11))

            lm.frame[:] = 0
            lm.neon_text("A", y_center=36, rgb_color=(255, 0, 0), glow=None, font="pixel_5x7")
            lm.show(delay_ms=0)
            # Red (255, 0, 0) swapped to bgr -> blue channel (index 2) is brightest on hardware
            self.assertEqual(int(displayed[-1][:, :, 0].max()), 0)
            self.assertEqual(int(displayed[-1][:, :, 2].max()), 255)
        finally:
            self.matrix_main.color_order = prev_order
            self.matrix_main.color = prev_color
            self.matrix_main.contrast = prev_contrast


if __name__ == "__main__":
    unittest.main()
