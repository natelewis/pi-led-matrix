from PIL import Image

from lib.led_image import resolve_effect_asset

USAGE = 'Usage: make run effect=image config=\'{"file": "image-name.png"}\''


def _load_rgb_image(image_file):
    """Load any RGB/RGBA/palette image composited onto black for LED output."""
    with Image.open(image_file) as raw:
        rgba = raw.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")


def run(matrix, config):
    """show an image for the configured playlist duration"""
    effect_dir = config["effect_dir"]
    effect_cfg = config.get("effect") or {}
    if not isinstance(effect_cfg, dict):
        print("Error: invalid image effect config")
        print(USAGE)
        raise ValueError("Invalid image effect config")

    image_path = resolve_effect_asset(effect_dir, effect_cfg.get("file"), label="Image")

    image = _load_rgb_image(image_path)
    target_size = (config["pixel_width"], config["pixel_height"])
    if image.size != target_size:
        image = image.resize(target_size, Image.LANCZOS)

    matrix.image(image)
    matrix.show(delay_ms=0)

    # Hold the image until playlist_delay elapses (or interrupted)
    while matrix.ready():
        matrix.delay(50)
