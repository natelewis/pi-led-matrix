"""CLI wrapper to run a single LED matrix effect (e.g. `make run effect=snow`)."""

import json
import sys

from load_playlist import EFFECT_NAME_RE, _run_effect_obj, build_single_effect


def main():
    if len(sys.argv) < 2 or not EFFECT_NAME_RE.match(sys.argv[1]):
        print("Error: Invalid or missing effect name", file=sys.stderr)
        sys.exit(1)

    effect_name = sys.argv[1]
    raw_config = sys.argv[2] if len(sys.argv) > 2 else ""
    effect_config = {}
    if raw_config != "":
        try:
            effect_config = json.loads(raw_config)
        except json.JSONDecodeError:
            print("Error: Invalid effect config JSON", file=sys.stderr)
            sys.exit(1)

    print(f"Starting: effects/{effect_name}")
    print(
        f'Playlist JSON: {{"effect": "{effect_name}", "config": {json.dumps(effect_config)}}}'
    )
    _run_effect_obj(build_single_effect(effect_name, effect_config))


if __name__ == "__main__":
    main()
