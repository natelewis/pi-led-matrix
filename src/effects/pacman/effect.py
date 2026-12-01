#
# pacman
# 19 July 2022 add ghost with movement
# 18 July 2022 start with pacman movement
#

from lib.led_image import scale_sprite

color_yellow = (255, 255, 0)
color_black = (0, 0, 0)
color_red = (255, 0, 0)
color_blue = (0, 0, 255)
color_white = (255, 255, 255)

pacman_color_key = [
    {"a": color_yellow, "b": color_yellow, "c": color_yellow},
    {"a": color_yellow, "b": color_yellow, "c": color_black},
    {"a": color_yellow, "b": color_black, "c": color_black},
    {"a": color_yellow, "b": color_yellow, "c": color_black},
]

pacman_right = [
    "    aaaaa    ",
    "  aaaaaaabb  ",
    " aaaaaaabbbb ",
    " aaaaaabbbbb ",
    "aaaaaabbbbccc",
    "aaaaabbcccccc",
    "aaaaccccccccc",
    "aaaaabbcccccc",
    "aaaaaabbbbccc",
    " aaaaaabbbbb ",
    " aaaaaaabbbb ",
    "  aaaaaaabb  ",
    "    aaaaa    ",
]

ghost_color_key = [
    {
        "a": color_red,
        "b": color_white,
        "c": color_blue,
        "d": color_black,
        "e": color_black,
        "f": color_red,
        "g": color_black,
        "h": color_blue,
    },
    {
        "a": color_red,
        "b": color_white,
        "c": color_blue,
        "d": color_black,
        "e": color_red,
        "f": color_black,
        "g": color_blue,
        "h": color_black,
    },
]

ghost_agro = [
    "     aaaa     ",
    "   aaaaaaaa   ",
    "  aaaaaaaaaa  ",
    " aaabbaaaabba ",
    " aabbbbaabbbb ",
    " aabbccaabbcc ",
    "aaabbccaabbcca",
    "aaaabbaaaabbaa",
    "aaaaaaaaaaaaaa",
    "aaaaaaaaaaaaaa",
    "aaaaaaaaaaaaaa",
    "aaaaaaaaaaaaaa",
    "aaeafaeeafaeaa",
    "feedffeeffdeef",
]

ghost_scared = [
    "     cccc     ",
    "   cccccccc   ",
    "  cccccccccc  ",
    " cccccccccccc ",
    " cccccccccccc ",
    " ccbbccccbbcc ",
    "cccbbccccbbccc",
    "cccccccccccccc",
    "cccccccccccccc",
    "ccbbccbbccbbcc",
    "cbccbbccbbccbc",
    "cccccccccccccc",
    "ccgchcggchcgcc",
    "hggdhhgghhdggh",
]

pacman_left = [line[::-1] for line in pacman_right]


def build_sprites(width, height):
    """build scaled sprites and layout metrics for the matrix size"""
    scale = max(1, min(height // 24, width // 45))
    sprites = {
        "pac_right": scale_sprite(pacman_right, scale),
        "pac_left": scale_sprite(pacman_left, scale),
        "agro": scale_sprite(ghost_agro, scale),
        "scared": scale_sprite(ghost_scared, scale),
    }
    sprite_h = max(len(sprites["pac_right"]), len(sprites["agro"]))
    return {
        "scale": scale,
        "sprites": sprites,
        "pac_w": len(sprites["pac_right"][0]),
        "ghost_offset": len(sprites["agro"][0]) + 4 * scale,
        "y": max(0, (height - sprite_h) // 2),
    }


def run(matrix, config):
    """pacman"""
    width = config["pixel_width"]
    layout = build_sprites(width, config["pixel_height"])
    sprites = layout["sprites"]
    scale = layout["scale"]

    animate_frame = 0
    x = -layout["pac_w"]
    pacman_face = sprites["pac_right"]
    pacman_direction = scale
    ghost_body = sprites["agro"]

    while matrix.ready():
        matrix.reset()
        matrix.sprite(
            pacman_face,
            (x, layout["y"]),
            pacman_color_key[animate_frame % len(pacman_color_key)],
        )
        matrix.sprite(
            ghost_body,
            (x - layout["ghost_offset"], layout["y"]),
            ghost_color_key[animate_frame % len(ghost_color_key)],
        )
        matrix.show()
        animate_frame += 1
        x += pacman_direction

        if pacman_direction > 0 and x - layout["ghost_offset"] >= width:
            pacman_direction = -scale
            pacman_face = sprites["pac_left"]
            ghost_body = sprites["scared"]
        elif pacman_direction < 0 and x + layout["pac_w"] <= 0:
            pacman_direction = scale
            pacman_face = sprites["pac_right"]
            ghost_body = sprites["agro"]
