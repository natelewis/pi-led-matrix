import json
import math
import os
from pathlib import Path
import sys
import time
import warnings

from PIL import Image
import numpy as np
import cv2


from lib import led_color, led_image, led_time, led_text, runtime_ipc

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "default_config.json"
CUSTOM_CONFIG_PATH = REPO_ROOT / "config.json"

FRAME_MIRROR_INTERVAL_SEC = 0.12  # ~8 FPS max snapshot rate for Studio live mirror
VIRTUAL_SIZE_MULTIPLIER = 10
_CHANNEL_INDEX = {"r": 0, "g": 1, "b": 2}


def _load_merged_config():
    """Load default_config.json merged with config.json (if present) relative to repo root."""
    defaults = {}
    if DEFAULT_CONFIG_PATH.is_file():
        with DEFAULT_CONFIG_PATH.open(mode="r", encoding="utf8") as handle:
            defaults = json.load(handle)

    is_custom = CUSTOM_CONFIG_PATH.is_file()
    active_path = CUSTOM_CONFIG_PATH if is_custom else DEFAULT_CONFIG_PATH
    if is_custom:
        with CUSTOM_CONFIG_PATH.open(mode="r", encoding="utf8") as handle:
            merged = {**defaults, **json.load(handle)}
    else:
        merged = dict(defaults)
    return is_custom, active_path, merged


CUSTOM_CONFIG, _ACTIVE_CONFIG_PATH, cfg = _load_merged_config()
CONFIG = str(_ACTIVE_CONFIG_PATH)

print(f'Using {"custom" if CUSTOM_CONFIG else "default"} config file: {CONFIG}')

pixel_pins = []
pixel_width = 0
pixel_height = 0
brightness = 0.2
contrast = 1.0
color = 1.0
alternating = True
virtual_framerate = 75
virtual_mode = False
virtual_fullscreen = False
virtual_led_dots = True
playlist = []
playlist_delay = 60
color_order = "rgb"

VIRTUAL_ENV = bool(cfg.get("virtual", False)) or os.environ.get("VIRTUAL_MATRIX") == "1"

if not VIRTUAL_ENV:
    try:
        # live env
        import board  # type: ignore[import-not-found]
        import neopixel  # type: ignore[import-not-found]
        from adafruit_pixel_framebuf import (  # type: ignore[import-not-found]
            VERTICAL,
            PixelFramebuffer,
        )
    except ImportError:
        VIRTUAL_ENV = True


def _apply_config_globals(new_cfg):
    global cfg, pixel_pins, pixel_width, pixel_height
    global brightness, contrast, color, alternating
    global virtual_framerate, virtual_mode, virtual_fullscreen, virtual_led_dots
    global playlist, playlist_delay, color_order

    cfg = new_cfg
    pixel_pins = cfg["pixel_pins"]
    pixel_width = cfg["pixel_width"]
    pixel_height = cfg["pixel_height"]
    brightness = cfg["brightness"]
    contrast = cfg["contrast"]
    color = cfg["color"]
    alternating = cfg["alternating"]
    virtual_framerate = cfg["virtual_framerate"]
    virtual_mode = bool(cfg.get("virtual", False)) or os.environ.get("VIRTUAL_MATRIX") == "1"
    virtual_fullscreen = cfg.get("virtual_fullscreen", False)
    virtual_led_dots = cfg.get("virtual_led_dots", True)
    playlist = cfg["playlist"]
    playlist_delay = cfg["playlist_delay"]
    raw_order = str(cfg.get("color_order", "rgb")).lower()
    if len(raw_order) != 3 or set(raw_order) != {"r", "g", "b"}:
        raw_order = "rgb"
    color_order = "rgb" if VIRTUAL_ENV else raw_order


_apply_config_globals(cfg)


def reload_config():
    """Reload config.json (or default_config.json) into module globals at runtime."""
    global CUSTOM_CONFIG, CONFIG

    prev_dims = (pixel_width, pixel_height)
    CUSTOM_CONFIG, active_path, new_cfg = _load_merged_config()
    CONFIG = str(active_path)
    _apply_config_globals(new_cfg)

    return {
        "dims_changed": prev_dims != (pixel_width, pixel_height),
        "cfg": cfg,
    }


class _BaseMatrix:
    """Shared 2D drawing and color API inherited by VirtualMatrix and LiveMatrix."""

    def _map_color(self, rgb_color):
        return led_color.clamp_rgb(rgb_color)

    def color(self, color_name):
        return led_color.COLOR_MAP[color_name]

    def parse_color(self, value, default=(255, 255, 255)):
        return led_color.parse_color(value, default)

    def random_color(self):
        return led_color.random_color()

    def hsv_color(self, h, s=0.9, v=1.0):
        return led_color.hsv_color(h, s, v)

    def swap_colors(self, rgb_color, swapped_color_order):
        return led_color.swap_colors(rgb_color, swapped_color_order)

    def image(self, img):
        rgb_image = img.convert("RGB")
        if rgb_image.size != (pixel_width, pixel_height):
            rgb_image = rgb_image.resize((pixel_width, pixel_height), Image.NEAREST)
        self.frame = np.array(rgb_image)

    def gradient(self, top_rgb, bottom_rgb, mid_rgb=None, mid_pos=0.55):
        frame = getattr(self, "frame", None)
        if isinstance(frame, np.ndarray) and frame.ndim == 3:
            h, w = frame.shape[:2]
        else:
            h, w = pixel_height, pixel_width
        mapped_mid = self._map_color(mid_rgb) if mid_rgb is not None else None
        self.frame = led_image.gradient(
            h,
            w,
            self._map_color(top_rgb),
            self._map_color(bottom_rgb),
            mapped_mid,
            mid_pos,
        )

    def decay(self, factor=0.85):
        led_image.decay(self.frame, factor)

    def bloom(self, radius=2, strength=0.45, threshold=130.0):
        led_image.bloom(self.frame, radius, strength, threshold)

    def line(self, start, end, rgb_color, width=1):
        if not (
            math.isfinite(start[0])
            and math.isfinite(start[1])
            and math.isfinite(end[0])
            and math.isfinite(end[1])
        ):
            return
        cv2.line(
            self.frame,
            (int(round(start[0])), int(round(start[1]))),
            (int(round(end[0])), int(round(end[1]))),
            self._map_color(rgb_color),
            max(1, int(width)),
        )

    def pixel(self, start, rgb_color):
        if not (math.isfinite(start[0]) and math.isfinite(start[1])):
            return
        pt = (int(round(start[0])), int(round(start[1])))
        cv2.line(self.frame, pt, pt, self._map_color(rgb_color), 1)

    def add_pixel(self, pos, rgb_color):
        led_image.add_pixel(self.frame, pos, self._map_color(rgb_color))

    def rectangle(self, start, end, rgb_color, width=-1):
        if not (
            math.isfinite(start[0])
            and math.isfinite(start[1])
            and math.isfinite(end[0])
            and math.isfinite(end[1])
        ):
            return
        cv2.rectangle(
            self.frame,
            (int(round(start[0])), int(round(start[1]))),
            (int(round(end[0])), int(round(end[1]))),
            self._map_color(rgb_color),
            int(width),
        )

    def circle(self, center, radius, rgb_color, width=-1):
        if not (math.isfinite(center[0]) and math.isfinite(center[1]) and math.isfinite(radius)):
            return
        r = int(round(radius))
        if r < 0:
            return
        cv2.circle(
            self.frame,
            (int(round(center[0])), int(round(center[1]))),
            r,
            self._map_color(rgb_color),
            int(width),
        )

    def ellipse(self, center, axes, angle, rgb_color, width=-1, start_angle=0, end_angle=360):
        if not (
            math.isfinite(center[0])
            and math.isfinite(center[1])
            and math.isfinite(axes[0])
            and math.isfinite(axes[1])
            and math.isfinite(angle)
            and math.isfinite(start_angle)
            and math.isfinite(end_angle)
        ):
            return
        rx, ry = int(round(axes[0])), int(round(axes[1]))
        if rx <= 0 or ry <= 0:
            return
        cv2.ellipse(
            self.frame,
            (int(round(center[0])), int(round(center[1]))),
            (rx, ry),
            float(angle),
            float(start_angle),
            float(end_angle),
            self._map_color(rgb_color),
            int(width),
        )

    def polylines(self, points, rgb_color, width=1):
        polys = led_image.normalize_polygons(points, min_vertices=2)
        if not polys:
            return
        cv2.polylines(
            self.frame, polys, True, self._map_color(rgb_color), max(1, int(width))
        )

    def polyfill(self, points, rgb_color):
        polys = led_image.normalize_polygons(points, min_vertices=3)
        if not polys:
            return
        cv2.fillPoly(self.frame, polys, self._map_color(rgb_color))

    def text(self, message, start, font_size, rgb_color, font="dosis.ttf"):
        led_text.text(self, message, start, font_size, self._map_color(rgb_color), font)

    def neon_text(
        self,
        message,
        y_center,
        rgb_color=(255, 255, 255),
        glow=(0, 220, 255),
        font="dosis.ttf",
        font_size=None,
    ):
        mapped_glow = self._map_color(glow) if glow is not None else None
        led_text.neon_text(
            self,
            message,
            y_center,
            self._map_color(rgb_color),
            mapped_glow,
            font,
            font_size=font_size,
        )

    def sprite(self, sprite_map, start, color_map, scale=1, flip_x=False, centered=False):
        led_image.sprite(
            self,
            sprite_map,
            start,
            color_map,
            scale=scale,
            flip_x=flip_x,
            centered=centered,
        )


class VirtualMatrix(_BaseMatrix):
    def __init__(self):
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        if (
            sys.platform.startswith("linux")
            and not os.environ.get("DISPLAY")
            and not os.environ.get("WAYLAND_DISPLAY")
        ):
            os.environ["DISPLAY"] = ":0"

        # Prefer native Wayland over XWayland when WAYLAND_DISPLAY is present to avoid
        # X11 RandR BadRROutput crashes on HDMI blanking/hotplug; fall back if unavailable.
        auto_wayland = (
            sys.platform.startswith("linux")
            and bool(os.environ.get("WAYLAND_DISPLAY"))
            and not os.environ.get("SDL_VIDEODRIVER")
        )
        if auto_wayland:
            os.environ["SDL_VIDEODRIVER"] = "wayland"

        warnings.filterwarnings(
            "ignore", message=".*neon capable.*", category=RuntimeWarning
        )
        import pygame  # pylint: disable=import-outside-toplevel

        self.pygame = pygame
        self.pygame.init()
        if auto_wayland and not self.pygame.display.get_init():
            os.environ.pop("SDL_VIDEODRIVER", None)
            self.pygame.init()

        self.frame = []
        self.fullscreen = virtual_fullscreen
        self.led_dots = virtual_led_dots
        self.screen = None
        self.layout = {}

        self._init_display()
        self.reset()
        self.start_time = led_time.get_start_time()
        self._last_show_time = None
        self._last_mirror_time = 0.0
        self._interrupt_check = None
        self._last_interrupt_poll = 0.0
        self._interrupted = False

    def set_interrupt_check(self, fn):
        self._interrupt_check = fn

    def apply_runtime_config(self, dims_changed=False):
        needs_reinit = dims_changed or (self.fullscreen != virtual_fullscreen)
        dots_changed = self.led_dots != virtual_led_dots
        self.fullscreen = virtual_fullscreen
        self.led_dots = virtual_led_dots
        if needs_reinit:
            self._init_display()
            self.reset()
        elif dots_changed:
            self._update_layout()

    def _check_interrupt(self):
        if self._interrupted:
            return True
        if self._interrupt_check is None:
            return False
        now = time.monotonic()
        if now - self._last_interrupt_poll >= 0.08:
            self._last_interrupt_poll = now
            if self._interrupt_check():
                self._interrupted = True
                self.start_time = 0
                return True
        return False

    def _init_display(self):
        if self.fullscreen:
            self.screen = self.pygame.display.set_mode((0, 0), self.pygame.FULLSCREEN)
            self.pygame.mouse.set_visible(False)
        else:
            self.screen = self.pygame.display.set_mode(
                (
                    pixel_width * VIRTUAL_SIZE_MULTIPLIER,
                    pixel_height * VIRTUAL_SIZE_MULTIPLIER,
                ),
                self.pygame.RESIZABLE,
            )
            self.pygame.mouse.set_visible(True)
        self.pygame.display.set_caption("LED Matrix")
        self._update_layout()

    @staticmethod
    def _build_dot_mask(draw_w, draw_h):
        step_x = draw_w / pixel_width
        step_y = draw_h / pixel_height
        x_idx = np.arange(draw_w, dtype=np.int64)
        y_idx = np.arange(draw_h, dtype=np.int64)
        dx = (x_idx + 0.5) - (((x_idx * pixel_width) // draw_w) + 0.5) * step_x
        dy = (y_idx + 0.5) - (((y_idx * pixel_height) // draw_h) + 0.5) * step_y
        radius = min(step_x, step_y) * 0.42
        mask = (
            ((dx[np.newaxis, :] ** 2 + dy[:, np.newaxis] ** 2) <= radius * radius)
            .astype(np.uint8)
            * 255
        )
        return np.repeat(mask[:, :, np.newaxis], 3, axis=2)

    def _update_layout(self):
        raw_w, raw_h = self.screen.get_size()
        win_w = max(1, raw_w)
        win_h = max(1, raw_h)
        scale = min(win_w / pixel_width, win_h / pixel_height)
        draw_w = max(1, min(win_w, int(round(pixel_width * scale))))
        draw_h = max(1, min(win_h, int(round(pixel_height * scale))))

        dot_mask = None
        if self.led_dots and scale >= 4:
            dot_mask = self._build_dot_mask(draw_w, draw_h)

        self.layout = {
            "win_w": raw_w,
            "win_h": raw_h,
            "draw_w": draw_w,
            "draw_h": draw_h,
            "offset_x": (win_w - draw_w) // 2,
            "offset_y": (win_h - draw_h) // 2,
            "dot_mask": dot_mask,
        }

    def _poll_events(self):
        resize_events = (self.pygame.VIDEORESIZE,)
        win_size_changed = getattr(self.pygame, "WINDOWSIZECHANGED", None)
        if win_size_changed is not None:
            resize_events = (self.pygame.VIDEORESIZE, win_size_changed)

        for event in self.pygame.event.get():
            if event.type == self.pygame.QUIT:
                self.pygame.quit()
                sys.exit(0)
            if event.type in resize_events:
                if self.screen.get_size() != (
                    self.layout.get("win_w"),
                    self.layout.get("win_h"),
                ):
                    self._update_layout()
            if event.type == self.pygame.KEYDOWN:
                if event.key in (self.pygame.K_ESCAPE, self.pygame.K_q):
                    self.pygame.quit()
                    sys.exit(0)
                if event.key == self.pygame.K_f:
                    self.fullscreen = not self.fullscreen
                    self._init_display()
                if event.key == self.pygame.K_d:
                    self.led_dots = not self.led_dots
                    self._update_layout()
                if event.key in (
                    self.pygame.K_n,
                    self.pygame.K_SPACE,
                    self.pygame.K_RIGHT,
                ):
                    self.start_time = 0

    def close(self):
        self.pygame.quit()

    def reset_timer(self):
        self.start_time = led_time.get_start_time()
        self._last_show_time = None
        self._interrupted = False

    def ready(self):
        if self._check_interrupt():
            return False
        return led_time.ready(self.start_time, playlist_delay)

    def show(self, delay_ms=None):
        self._poll_events()

        # Frame-budgeted pacing BEFORE building the surface so any runtime
        # layout changes triggered during delay() apply to this frame cleanly.
        if delay_ms is None:
            if self._last_show_time is not None and virtual_framerate > 0:
                elapsed_ms = (time.monotonic() - self._last_show_time) * 1000.0
                remaining_ms = int(round(virtual_framerate - elapsed_ms))
                if remaining_ms > 0:
                    self.delay(remaining_ms)
        elif delay_ms > 0:
            self.delay(delay_ms)

        enhanced = led_image.enhance(self.frame, color, contrast)
        scaled = cv2.resize(
            enhanced,
            (self.layout["draw_w"], self.layout["draw_h"]),
            interpolation=cv2.INTER_NEAREST,
        )
        if self.layout["dot_mask"] is not None:
            cv2.bitwise_and(scaled, self.layout["dot_mask"], dst=scaled)

        surface = self.pygame.image.frombuffer(
            scaled,
            (self.layout["draw_w"], self.layout["draw_h"]),
            "RGB",
        )

        self.screen.fill((0, 0, 0))
        self.screen.blit(surface, (self.layout["offset_x"], self.layout["offset_y"]))
        self.pygame.display.flip()
        now = time.monotonic()
        self._last_show_time = now
        if now - self._last_mirror_time >= FRAME_MIRROR_INTERVAL_SEC:
            self._last_mirror_time = now
            runtime_ipc.write_frame_snapshot(enhanced)

    def reset(self, rgb_color=(0, 0, 0)):
        self.frame = np.full([pixel_height, pixel_width, 3], rgb_color, np.uint8)

    def delay(self, ms):
        remaining = int(ms)
        while remaining > 0 and self.start_time != 0:
            self._poll_events()
            if self._check_interrupt():
                break
            step = min(remaining, 25)
            self.pygame.time.wait(step)
            remaining -= step


class LiveMatrix(_BaseMatrix):
    """Physical Raspberry Pi WS281x LED matrix driver using canonical RGB internally."""

    def __init__(self):
        self.frame = None
        self.reset()
        self.start_time = led_time.get_start_time()
        self._last_mirror_time = 0.0
        self._interrupt_check = None
        self._last_interrupt_poll = 0.0
        self._interrupted = False
        self._neopixels = []
        self.buffers = []
        self.panel_width = 0
        self._hw_signature = None
        self._init_buffers()

    def _current_hw_signature(self):
        return (tuple(pixel_pins), pixel_width, pixel_height, brightness, alternating)

    def _init_buffers(self):
        if not pixel_pins:
            raise ValueError("pixel_pins must contain at least one GPIO pin.")
        if pixel_width % len(pixel_pins) != 0:
            raise ValueError(
                f"pixel_width ({pixel_width}) must be divisible by len(pixel_pins) ({len(pixel_pins)})."
            )
        self._deinit_buffers()
        self.panel_width = pixel_width // len(pixel_pins)
        self._neopixels = []
        self.buffers = []
        for pin_name in pixel_pins:
            pin = getattr(board, pin_name)
            strip = neopixel.NeoPixel(
                pin,
                self.panel_width * pixel_height,
                brightness=brightness,
                auto_write=False,
            )
            self._neopixels.append(strip)
            self.buffers.append(
                PixelFramebuffer(
                    strip,
                    self.panel_width,
                    pixel_height,
                    orientation=VERTICAL,
                    alternating=alternating,
                )
            )
        self._hw_signature = self._current_hw_signature()

    def _deinit_buffers(self):
        for strip in self._neopixels:
            try:
                strip.deinit()
            except Exception:  # pylint: disable=broad-exception-caught
                pass
        self._neopixels = []
        self.buffers = []

    def set_interrupt_check(self, fn):
        self._interrupt_check = fn

    def _check_interrupt(self):
        if self._interrupted:
            return True
        if self._interrupt_check is None:
            return False
        now = time.monotonic()
        if now - self._last_interrupt_poll >= 0.08:
            self._last_interrupt_poll = now
            if self._interrupt_check():
                self._interrupted = True
                self.start_time = 0
                return True
        return False

    def reset_timer(self):
        self.start_time = led_time.get_start_time()
        self._interrupted = False

    def apply_runtime_config(self, dims_changed=False):
        if dims_changed:
            self.reset()
        if self._current_hw_signature() != self._hw_signature:
            self._init_buffers()

    def ready(self):
        if self._check_interrupt():
            return False
        return led_time.ready(self.start_time, playlist_delay)

    def reset(self, rgb_color=(0, 0, 0)):
        self.frame = led_image.reset(led_color.clamp_rgb(rgb_color), pixel_height, pixel_width)

    def delay(self, ms):
        remaining = int(ms)
        while remaining > 0 and self.start_time != 0:
            if self._check_interrupt():
                break
            step = min(remaining, 25)
            time.sleep(step / 1000.0)
            remaining -= step

    def show(self, delay_ms=None):
        enhanced_rgb = led_image.enhance(self.frame, color, contrast)

        now = time.monotonic()
        if (
            now - self._last_mirror_time >= FRAME_MIRROR_INTERVAL_SEC
            and runtime_ipc.is_mirror_active()
        ):
            self._last_mirror_time = now
            runtime_ipc.write_frame_snapshot(enhanced_rgb)

        # Permute RGB channels once at the hardware output boundary
        if color_order != "rgb":
            channel_idx = [_CHANNEL_INDEX[ch] for ch in color_order]
            hw_frame = enhanced_rgb[:, :, channel_idx]
        else:
            hw_frame = enhanced_rgb

        for index, buf in enumerate(self.buffers):
            start_x = index * self.panel_width
            end_x = start_x + self.panel_width
            buf.image(Image.fromarray(hw_frame[:, start_x:end_x], mode="RGB"))

        for buf in self.buffers:
            buf.display()

        if delay_ms is not None and delay_ms > 0:
            self.delay(delay_ms)

    def close(self):
        """Blank all LEDs and release NeoPixel hardware resources."""
        try:
            self.reset()
            self.show(delay_ms=0)
        except Exception:  # pylint: disable=broad-exception-caught
            pass
        self._deinit_buffers()


# return the class for your env
def Matrix():  # pylint: disable=invalid-name
    if not VIRTUAL_ENV:
        return LiveMatrix()
    return VirtualMatrix()
