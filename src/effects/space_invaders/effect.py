#
# Space Invaders
#

from lib.led_image import scale_sprite

_SQUID_1X = [
    "   aa   ",
    "  aaaa  ",
    " aaaaaa ",
    "aa aa aa",
    "aaaaaaaa",
    " bcbbcb ",
    "bc cc cb",
    "cbc  cbc",
]

_CRAB_ROWS = [
    "    aa        aa    ",
    "      aa    aa      ",
    "cc  aaaaaaaaaaaa  cc",
    "ccaaa  aaaaaa  aaacc",
    "aaaaaaaaaaaaaaaaaaaa",
    "bb  aaaaaaaaaaaa  bb",
    "bb  aa        aa  bb",
    "  cc  bbb  bbb  cc  ",
]

_OCTOPUS_ROWS = [
    "       aaaaaa       ",
    "  aaaaaaaaaaaaaaaa  ",
    "aaaaaaaaaaaaaaaaaaaa",
    "aaaaa   aaaa   aaaaa",
    "aaaaaaaaaaaaaaaaaaaa",
    "     aaa    aaa     ",
    "   aaa  aaaa  aaa   ",
    "bbb ccc      ccc bbb",
]

squid = scale_sprite(_SQUID_1X, 2)
crab = [row for row in _CRAB_ROWS for _ in range(2)]
octopus = [row for row in _OCTOPUS_ROWS for _ in range(2)]


def build_formation(max_x, max_y):
    """compute formation columns and march bounds for the matrix size"""
    col_spacing = 24
    row_spacing = 20
    cols = max(1, (max_x - 10) // col_spacing)
    formation_w = (cols - 1) * col_spacing + len(crab[0])
    return {
        "cols": cols,
        "col_spacing": col_spacing,
        "row_spacing": row_spacing,
        "formation_h": row_spacing * 2 + len(octopus),
        "x_max": max(0, max_x - formation_w),
        "y_step": max(2, max_y // 12),
    }


def run(matrix, config):
    """space invaders"""
    alien_color = matrix.color("white")
    background_color = matrix.color("black")
    color_key = [
        {"a": alien_color, "b": alien_color, "c": background_color},
        {"a": alien_color, "b": background_color, "c": alien_color},
    ]

    max_y = config["pixel_height"]
    grid = build_formation(config["pixel_width"], max_y)
    animate_frame = 0
    x = 0
    y = 2
    direction = 1

    while matrix.ready():
        matrix.reset(background_color)

        for col in range(grid["cols"]):
            col_x = x + col * grid["col_spacing"]
            matrix.sprite(squid, (col_x + 2, y), color_key[animate_frame])
            matrix.sprite(
                crab, (col_x, y + grid["row_spacing"]), color_key[animate_frame]
            )
            matrix.sprite(
                octopus, (col_x, y + grid["row_spacing"] * 2), color_key[animate_frame]
            )

        matrix.show()
        matrix.delay(10)
        animate_frame = 1 - animate_frame

        if grid["x_max"] > 0:
            x += direction
            if x >= grid["x_max"] or x <= 0:
                x = max(0, min(grid["x_max"], x))
                y += grid["y_step"]
                direction *= -1
        else:
            y += grid["y_step"]

        if y >= max_y:
            y = -grid["formation_h"]
