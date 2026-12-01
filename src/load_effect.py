import os
import re
import sys
import json
import inspect
from main import Matrix, pixel_height, pixel_width, color_order

EFFECT_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")

if len(sys.argv) < 2 or not EFFECT_NAME_RE.match(sys.argv[1]):
    print("Error: Invalid or missing effect name")
    sys.exit(1)

EFFECT = sys.argv[1]
EFFECT_MODULE = "effects/" + EFFECT
sys.path.append(EFFECT_MODULE)
effect_dir = os.path.realpath(
    os.path.abspath(
        os.path.join(
            os.path.split(inspect.getfile(inspect.currentframe()))[0], EFFECT_MODULE
        )
    )
)

sys.path.insert(0, effect_dir)
print(f"Starting: {EFFECT_MODULE}")

effect_config = {}  # pylint: disable=invalid-name
raw_config = sys.argv[2] if len(sys.argv) > 2 else ""
try:
    if raw_config != "":
        effect_config = json.loads(raw_config)
except json.JSONDecodeError:
    print("Error: Invalid effect config JSON")
    sys.exit(1)

print(f'Playlist JSON: {{"effect": "{EFFECT}", "config": {json.dumps(effect_config)}}}')
import effect  # pylint: disable=wrong-import-position, wrong-import-order

matrix = Matrix()


effect.run(
    matrix,
    {
        "pixel_height": pixel_height,
        "pixel_width": pixel_width,
        "color_order": color_order,
        "effect_dir": effect_dir,
        "effect": effect_config,
    },
)
