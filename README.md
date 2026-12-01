# Raspberry Pi LED Matrix

This is a LED matrix library that simplifies driving a LED matrix of any size created with WS2812B and WS2811 LED strips.  It also is a virtual LED matrix simulator you can use to help create effects, and animations without the need for a physical matrix.  When running effects you can execute them individually, or in a random playlist.

### Virtual Environment Simulator 60x30 Example

<https://user-images.githubusercontent.com/1588877/177685586-e4cb158d-c840-4b89-855e-5bfd087991b5.mp4>

### Physical LED Matrix 60x30 Example

<https://user-images.githubusercontent.com/1588877/177685583-cab5ac70-1f26-48f9-ab31-55bf0a61bf8d.mp4>

## LED Matrix Studio (Web UI & Remote Control)

You don't need to hand-edit `config.json`, run `ffmpeg` resize commands by hand, or SSH into your Raspberry Pi every time you want to tweak your display. **LED Matrix Studio** gives you a modern web interface that makes running and customizing your matrix effortless:

![LED Matrix Studio Overview](web/docs/screenshots/overview.png)

- **Visual config & live playback**: Build and reorder playlists, tune brightness/color/pins, click **Play Now** or **Skip** in real time, and hot-reload `config.json` changes without restarting.
- **Drop-in image & video uploads**: Upload photos or clips right from your browser — Studio smart-crops, trims, and transcodes them to match your exact LED matrix dimensions automatically.
- **Control a Raspberry Pi from another room**: Run Studio on your laptop and connect to one or more headless Raspberry Pis over your local network, watch a **Live Matrix Mirror** of what's playing, and pull new updates with one-click **Pull & Restart**.
- **Zero extra Python dependencies on the Pi**: The Studio backend uses only Python 3's standard library.

```bash
make web-build   # build the React UI once (only needed on the machine serving the UI)
make web         # open http://localhost:8080
```

See [web/README.md](web/README.md) for full Studio documentation and screenshots, and [deploy/systemd/README.md](deploy/systemd/README.md) to auto-start the server headlessly on Raspberry Pi boot.

## Virtual Environment Quick Start

```bash
git clone git@github.com:natelewis/pi-led-matrix.git
cd pi-led-matrix
make bootstrap
make run effect=rgb_test
# Red, green, blue... in a 600x300 window
# ctl-c (or q / Esc) to stop script
```

To run the virtual display on a Raspberry Pi monitor or TV (even when the adafruit packages are installed), set `"virtual": true` in `config.json` (or run with `VIRTUAL_MATRIX=1`).

Virtual display options in `config.json`:
* `virtual` - force virtual monitor mode (`false` by default; auto-enabled when adafruit libs are not installed)
* `virtual_fullscreen` - open fullscreen and hide the cursor (`false` by default)
* `virtual_led_dots` - render pixels as round LED dots instead of solid squares (`true` by default)

Controls while running in virtual mode: `f` toggles fullscreen, `d` toggles LED dots, `Space` / `Right` / `n` skips to the next playlist effect, and `q` / `Esc` quits.

## LED Matrix Hardware

High level construction details of a LED matrix panel.

Shopping List:

* WS281x LED strips
* 5V power supply
* Raspberry Pi 4
* A few extra meters of 3 pin wire @ 22AWG
* Male/Female JST SM 3 Pin Connectors to create an extension cable from where your panel is to your Pi/PSU
* Curtain rod or other hangable rod you can attach your strips to
* Hobby wood/bamboo @ 3/8" wide to stick on the back of the LED strips to keep them straight
* A bit of patience -- Takes about 4-5 hours to put it all together

In this example I built a 60x30 array with 5V 300W 60A power supply, which is plenty of power for this size matrix.

1. Collect a 60 count of 30 LED per meter 1M strips
2. Build the matrix in a chain pattern:

    ```text
    _   _   _   _ ...
    | | | | | |
    | | | | | |
    | | | | | |
    | | | | | |
    | | | | | |
    |_| |_| |_|
    ```

3. Attach 5V power from the PSU to top of each strip in parallel ( every other one )

4. Connect GPIO 18 (pin 12) of the RPi4 to the green LED wire

5. Connect GND pin of the RPi4 to COM of the power supply

6. Hang the LED strips to the curtain rod or other mount with your adhesive of choice

## Raspberry Pi setup

1. Install RPi OS 32 bit

2. Get your Pi on your network, running headless and pull down this repo

3. Execute the following to globally install libraries and dependencies:

    ```bash
    sudo apt update
    sudo apt install -y pkg-config
    sudo apt install -y ffmpeg libopenblas-dev libavformat-dev libavcodec-dev libswscale-dev

    git clone https://github.com/natelewis/pi-led-matrix.git
    cd pi-led-matrix
    make bootstrap
    cp default_config.json config.json
    ```

4. Update the `config.json` to adjust sizes or values if anything is different.

## Testing your LED matrix

Running the test script will cycle between R..., G..., B... (repeat)...
Depending on what version of the strips you have, it might be possible the RGB colors are swapped around.   You can fix this by changing the `color_order` value in your config file.

```bash
make run effect=rgb_test
# ctl-c to stop script
```

## Turning of your LEDs

LEDs will maintain their currently lit state when you cancel your script.  You can use the off effect to turn them off:

```bash
make off
# alias to: make run effect=off
```

## Effects

Custom effects are organized in the `effects` directory with the following structure:

```bash
> src > effects > effect_name > effects.py
```

They can be displayed with:

```bash
make run effect=effect_name
```

Some that support options can be passed a config:

```bash
make run effect=effect_name config='{"some_json": "config settings"}'
```

[View the effects list and usage details](src/effects/README.md)

## Playlist

Run a slide show of effects that run in random order with a delay between effects.   When ever running
a single effect, the playlist json will be display on execution, use this to build your custom playlist.

```bash
make playlist
```

You can choose what effects are in the playlist and the delay in the `config.py`.

# API

When emulating the LED array locally, it detects you do not have any of the adafruit modules installed (or has `"virtual": true` in `config.json`) and fails over to virtual mode.  To synchronously pause your event loop when animating use the `matrix.delay()` function.  This will ensure your rendering window stays open while waiting.

If you want to use this outside of the effects directory, import the `Matrix` class.  If you are building inside an [effect](src/effects/README.md), this has already been done for you and passed to your `run()` function.

```python
# import matrix if not in an effect run()
import sys

sys.path.append("./src")
from main import Matrix

matrix = Matrix()

# draw some random things to show how this works
matrix.reset()  # black background (0, 0, 0)
matrix.line((0, 0), (60, 30), (255, 0, 0), 1)  # diagonal red line
matrix.rectangle((5, 5), (55, 25), (0, 255, 0), 1)  # green rectangle
matrix.circle((30, 15), 10, (0, 0, 255), 2)  # blue circle
matrix.show()
matrix.delay(10000)  # delay 10 seconds before shutting virtual window down
```

```
./.venv/bin/python test.py
```

<img width="450" alt="Screen Shot 2022-07-07 at 12 03 23 AM" src="https://user-images.githubusercontent.com/1588877/177688122-57a522d4-5d3d-4401-ae9d-464fef425688.png">

A simple effect:

```python
def run(matrix, _):
    """flash rapidly between red and blue"""
    while matrix.ready():
        matrix.reset(matrix.color("red"))
        matrix.show()
        matrix.reset(matrix.color("blue"))
        matrix.show()
```

### Quick Reference

| Category | Methods |
| --- | --- |
| **Lifecycle & Frame** | `matrix.ready()`, `matrix.reset()`, `matrix.gradient()`, `matrix.image()`, `matrix.show()`, `matrix.delay()`, `matrix.frame` |
| **Colors** | `matrix.color()`, `matrix.parse_color()`, `matrix.hsv_color()`, `matrix.random_color()` |
| **Pixels & 2D Shapes** | `matrix.pixel()`, `matrix.add_pixel()`, `matrix.line()`, `matrix.rectangle()`, `matrix.circle()`, `matrix.ellipse()`, `matrix.polyfill()`, `matrix.polylines()` |
| **Post-Processing** | `matrix.decay()`, `matrix.bloom()` |
| **Sprites & Text** | `matrix.sprite()`, `matrix.text()`, `matrix.neon_text()` |

<br/>

`matrix.add_pixel((x, y), (r, g, b))`

---

Additively blend an RGB color into a single pixel (clamped to `255` per channel). Out-of-bounds or non-finite coordinates are safely ignored.

```python
matrix.add_pixel((30, 15), (100, 40, 0))
matrix.add_pixel((30, 15), (100, 40, 0))  # now (200, 80, 0)
matrix.show()
```

<br/>

`matrix.bloom(radius=2, strength=0.45, threshold=130.0)`

---

Apply a fast Gaussian bright-pass bloom directly onto the current frame. Pixels brighter than `threshold` bleed softly into neighboring pixels.

```python
matrix.reset()
matrix.circle((30, 15), 6, (255, 220, 120), -1)
matrix.bloom(radius=2, strength=0.5, threshold=140.0)
matrix.show()
```

<br/>

`matrix.circle((x, y), radius, (r, g, b), width=-1)`

---

Draw a circle from its center point with a given radius. Pass `width=-1` (the default) to fill the circle, or a positive integer for an outline.

```python
matrix.circle((30, 15), 10, (0, 0, 255), 3)  # blue circle outline
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.color(css_color_name)`

---

Return the RGB tuple for any standard [CSS color name](https://www.w3.org/wiki/CSS/Properties/color/keywords).

```python
matrix.reset(matrix.color("fuchsia"))  # paint LEDs fuchsia (255, 0, 255)
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.decay(factor=0.85)`

---

Multiply every pixel in the current frame by `factor` to fade previous frames into smooth motion trails.

```python
matrix.decay(0.85)  # fade existing pixels by 15%
matrix.pixel((30, 15), (0, 255, 255))
matrix.show()
```

<br/>

`matrix.delay(ms)`

---

Sleep for `ms` milliseconds while keeping the virtual display window responsive.

```python
matrix.delay(1000)       # 1 second
matrix.delay(1000 * 60)  # 1 minute
```

<br/>

`matrix.ellipse((cx, cy), (rx, ry), angle_deg, (r, g, b), width=-1, start_angle=0, end_angle=360)`

---

Draw an axis-aligned or rotated ellipse centered at `(cx, cy)` with semi-axes `(rx, ry)` rotated clockwise by `angle_deg` degrees. Pass `width=-1` (the default) for a filled ellipse, or a positive integer for an outline.

```python
matrix.ellipse((30, 15), (14, 7), 25, (255, 140, 0), -1)  # filled rotated orange oval
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.frame`

---

Direct access to the `(height, width, 3)` `uint8` NumPy array holding the current frame.

```python
import numpy as np

def is_it_off():
    # check if all values are 0
    return np.all(matrix.frame == 0)
```

<br/>

`matrix.gradient(top_rgb, bottom_rgb, mid_rgb=None, mid_pos=0.55)`

---

Fill the frame with a smooth vertical 2-stop or 3-stop RGB gradient. When `mid_rgb` is supplied, the color transitions through it at fractional vertical position `mid_pos` (`0.05`–`0.95`).

```python
matrix.gradient((18, 12, 40), (60, 24, 12), mid_rgb=(90, 30, 80), mid_pos=0.55)
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.hsv_color(h, s=0.9, v=1.0)`

---

Convert normalized HSV values (`0.0`–`1.0`, with hue wrapping around `1.0`) into an `(r, g, b)` tuple (`0`–`255`).

```python
rgb = matrix.hsv_color(0.33, s=1.0, v=1.0)  # bright green
matrix.reset(rgb)
matrix.show()
```

<br/>

`matrix.image(Image)`

---

Display an image using the Python Imaging Library (Pillow). Images are automatically resized to the matrix dimensions if needed.

```python
from PIL import Image

image = Image.open(image_file)
matrix.image(image)
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.line((x0, y0), (x1, y1), (r, g, b), width=1)`

---

Draw a line segment from `(x0, y0)` to `(x1, y1)` with the given line width.

```python
matrix.line((0, 0), (60, 30), (255, 0, 0), 1)  # diagonal red line
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.neon_text(message, y_center, rgb_color=(255, 255, 255), glow=(0, 220, 255), font="dosis.ttf", font_size=None)`

---

Draw horizontally centered text at vertical center `y_center` with an optional soft Gaussian glow. Pass `glow=None` to disable the glow. Supports any font in `./fonts/` as well as the built-in `"pixel_5x7"` bitmap font.

```python
matrix.reset()
matrix.neon_text("HELLO", y_center=15, rgb_color=(255, 255, 255), glow=(0, 220, 255))
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.parse_color(value, default=(255, 255, 255))`

---

Parse a hex string (`"#rrggbb"` or `"#rgb"`), CSS color name, or 3-element RGB sequence into an `(r, g, b)` tuple, falling back to `default` if invalid.

```python
rgb = matrix.parse_color("#00e5ff")
matrix.reset(rgb)
matrix.show()
```

<br/>

`matrix.pixel((x, y), (r, g, b))`

---

Set a single pixel at `(x, y)` to the given RGB color.

```python
matrix.pixel((30, 15), (255, 0, 0))  # single red pixel
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.polyfill(points, (r, g, b))`

---

Draw one or more filled polygons. `points` can be a list of `(x, y)` tuples, a list of `{"x": x, "y": y}` dicts, or a list of NumPy `int32` vertex arrays (for multiple polygons).

```python
# single polygon from (x, y) tuples
matrix.polyfill([(30, 2), (10, 27), (50, 27)], (0, 255, 0))  # filled green triangle
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.polylines(points, (r, g, b), width=1)`

---

Draw the closed outline of one or more polygons with the given line width. Accepts the same vertex formats as `matrix.polyfill`.

```python
matrix.polylines([(30, 2), (10, 27), (50, 27)], (255, 0, 0), 1)  # red triangle outline
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.random_color()`

---

Return a random `(r, g, b)` color tuple.

```python
matrix.line((0, 0), (60, 30), matrix.random_color(), 1)  # random colored line
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.rectangle((x0, y0), (x1, y1), (r, g, b), width=-1)`

---

Draw a rectangle from opposite corners `(x0, y0)` to `(x1, y1)`. Pass `width=-1` (the default) to fill the rectangle, or a positive integer for an outline.

```python
matrix.rectangle((5, 5), (55, 25), (255, 0, 0), 1)  # red rectangle outline
matrix.show()
matrix.delay(5000)
```

<br/>

`matrix.reset(rgb_color=(0, 0, 0))`

---

Fill all pixels on the matrix with `rgb_color`. Defaults to black `(0, 0, 0)`.

```python
matrix.reset((255, 0, 0))  # all LEDs red
matrix.show()
matrix.delay(5000)
matrix.reset()             # turn off all LEDs
matrix.show()
```

<br/>

`matrix.show(delay_ms=None)`

---

Push the current frame to the LEDs (or virtual display window). Optionally wait `delay_ms` milliseconds after rendering.

```python
matrix.reset((0, 0, 255))
matrix.show()  # turn all LEDs blue
matrix.delay(1000)
matrix.reset()
matrix.show()  # turn off all LEDs
```

<br/>

`matrix.sprite(sprite_map, start, color_map, scale=1, flip_x=False, centered=False)`

---

Draw a character-grid sprite of any size on the matrix. Spaces (`" "`) and any characters not present in `color_map` are transparent. By default, `start` is the upper-left corner; pass `centered=True` to center the sprite at `start`, `scale` to enlarge each sprite pixel, and `flip_x=True` to mirror horizontally.

```python
# smiley face with a blue nose, green eyes, and red smile in the upper-left corner
matrix.sprite(
    [
        "     ",
        "11 11",
        "11 11",
        "     ",
        "  o  ",
        "  o  ",
        "x   x",
        " xxx ",
        "     ",
    ],
    (0, 0),
    {
        "1": (0, 255, 0),  # 1's are green
        "x": (255, 0, 0),  # x's are red
        "o": (0, 0, 255),  # o's are blue
    },
)
matrix.show()
matrix.delay(10000)
```

<br/>

`matrix.text(message, start, font_size, (r, g, b), font="dosis.ttf")`

---

Draw text with its upper-left corner at `start`. Custom font files should be placed in the `./fonts/` directory (or pass `"pixel_5x7"` for the built-in 5×7 pixel font).

```python
matrix.text("hello", (10, 20), 16, (255, 0, 0))
matrix.show()
matrix.delay(5000)
matrix.text("hello", (10, 20), 16, (255, 0, 0), "custom.ttf")
matrix.show()
matrix.delay(5000)
```

<br/>

## Contributing

Checkout [CONTRIBUTING.md](CONTRIBUTING.md)

---

Created by [@natelewis](https://github.com/natelewis). Released under the MIT license.
