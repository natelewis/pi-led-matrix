# Simple test to confirm color
# Red... Green... Blue... (Repeat)

from lib.led_text import centered_pos, fit_font_size

FONT_FILE = "dosis.ttf"
LABELS = [
    ("R E D", (255, 0, 0)),
    ("G R E E N", (0, 255, 0)),
    ("B L U E", (0, 0, 255)),
]


def run(matrix, config):
    """red, green, blue, repeat"""
    width = config["pixel_width"]
    height = config["pixel_height"]
    font_size = fit_font_size(
        "G R E E N", int(width * 0.9), int(height * 0.8), FONT_FILE, min_size=6
    )
    positions = [
        (label, color, centered_pos(label, font_size, width, height, FONT_FILE))
        for label, color in LABELS
    ]

    while matrix.ready():
        for label, color, pos in positions:
            if not matrix.ready():
                break
            matrix.reset()
            matrix.text(label, pos, font_size, color, FONT_FILE)
            matrix.show()
            matrix.delay(1000)
