"""Unified playlist & single-effect runner for both physical Pi panels and virtual display."""

import argparse
import importlib
import json
import os
from pathlib import Path
import random
import re
import signal
import sys
import time

import main
from lib import runtime_ipc


EFFECT_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
SRC_DIR = Path(__file__).resolve().parent


def import_effect(name):
    if not isinstance(name, str) or not EFFECT_NAME_RE.match(name):
        raise ValueError(f"Invalid effect name: {name!r}")

    effects_root = (SRC_DIR / "effects").resolve()
    effect_path = (effects_root / name).resolve()
    try:
        effect_path.relative_to(effects_root)
    except ValueError as exc:
        raise ValueError(f"Invalid effect path: {name!r}") from exc

    if not (effect_path / "effect.py").is_file():
        raise FileNotFoundError(f"Unknown effect: {name}")

    return importlib.import_module("effects." + name + ".effect"), str(effect_path)


def build_effects(playlist_entries):
    loaded = []
    for e_data in playlist_entries:
        name = e_data["effect"]
        effect_module, e_dir = import_effect(name)
        loaded.append(
            {
                "name": name,
                "module": effect_module,
                "dir": e_dir,
                "effect": e_data.get("config", {}) or {},
            }
        )
    return loaded


def build_single_effect(name, effect_config=None):
    effect_module, e_dir = import_effect(name)
    return {
        "name": name,
        "module": effect_module,
        "dir": e_dir,
        "effect": effect_config if isinstance(effect_config, dict) else {},
    }


def _run_effect_obj(effect_obj, matrix=None):
    print("Starting " + effect_obj["name"], flush=True)
    owns_matrix = matrix is None
    if owns_matrix:
        matrix = main.Matrix()
    else:
        matrix.reset_timer()
        matrix.reset()
    try:
        effect_obj["module"].run(
            matrix,
            {
                "pixel_height": main.pixel_height,
                "pixel_width": main.pixel_width,
                "effect_dir": effect_obj["dir"],
                "color_order": main.color_order,
                "effect": effect_obj["effect"],
            },
        )
    finally:
        if owns_matrix:
            matrix.close()


def _pick_next_index(length, current_index):
    if length <= 0:
        return None
    if length == 1:
        return 0
    candidates = [i for i in range(length) if i != current_index]
    return random.choice(candidates)


def main_loop(*, daemon_mode=False):
    print(
        f"Starting playlist ({'daemon' if daemon_mode else 'interactive'}): CTRL-c to stop",
        flush=True,
    )

    shutdown_requested = False
    paused_idle = False

    def _handle_sigterm(_signum, _frame):
        nonlocal shutdown_requested
        shutdown_requested = True

    signal.signal(signal.SIGTERM, _handle_sigterm)

    effects = build_effects(main.playlist)
    last_config_mtime = runtime_ipc.get_active_config_mtime()

    # Track last handled IPC command ID; accept a recent startup command (e.g. start-at-index)
    initial_cmd = runtime_ipc.read_command()
    last_cmd_id = None
    pending_cmd = None
    if initial_cmd:
        last_cmd_id = initial_cmd.get("id")
        if (time.time() - float(initial_cmd.get("createdAt", 0))) < 30.0:
            if initial_cmd.get("action") in ("jump", "play_effect"):
                pending_cmd = initial_cmd

    current_index = None
    current_effect_name = None
    current_effect_config = {}
    current_mode = "playlist"
    effect_started_at = time.time()
    last_heartbeat = 0.0

    def publish_state(status="playing", mode=None):
        nonlocal last_heartbeat, current_mode
        if mode is not None:
            current_mode = mode
        last_heartbeat = time.time()
        runtime_ipc.write_state(
            {
                "pid": os.getpid(),
                "status": status,
                "mode": current_mode,
                "daemon": daemon_mode,
                "currentIndex": current_index if status == "playing" else None,
                "currentEffect": current_effect_name if status == "playing" else None,
                "currentConfig": current_effect_config if status == "playing" else None,
                "playlistLength": len(effects),
                "playlistDelay": main.playlist_delay,
                "startedAt": effect_started_at if status == "playing" else None,
                "configMtime": last_config_mtime,
                "virtual": main.VIRTUAL_ENV,
            }
        )

    def _apply_hot_reload(shared_matrix):
        """Reload config.json live; return True only if the current effect must restart."""
        nonlocal effects, last_config_mtime, pending_cmd
        last_config_mtime = runtime_ipc.get_active_config_mtime()
        try:
            info = main.reload_config()
            effects = build_effects(main.playlist)
            shared_matrix.apply_runtime_config(dims_changed=info["dims_changed"])

            if paused_idle:
                publish_state("stopped", "stopped")
                return False

            publish_state("playing")

            if info["dims_changed"]:
                if current_index is not None and 0 <= current_index < len(effects):
                    pending_cmd = {"action": "jump", "index": current_index}
                return True

            if current_mode == "playlist" and current_index is not None:
                if current_index >= len(effects):
                    return True
                updated_entry = effects[current_index]
                if (
                    updated_entry["name"] != current_effect_name
                    or updated_entry["effect"] != current_effect_config
                ):
                    pending_cmd = {"action": "jump", "index": current_index}
                    return True
        except Exception as exc:  # pylint: disable=broad-exception-caught
            print(f"Warning: failed to hot-reload config.json: {exc}", flush=True)
        return False

    def poll_control(shared_matrix):
        """Return True if the currently running effect should yield immediately."""
        nonlocal shutdown_requested, paused_idle, pending_cmd, last_cmd_id

        if shutdown_requested:
            return True

        # Keep heartbeat fresh while playing or idling in daemon mode
        if time.time() - last_heartbeat >= 2.0:
            if paused_idle:
                publish_state("stopped", "stopped")
            elif current_effect_name is not None:
                publish_state("playing")

        # 1. Check incoming Studio IPC commands
        cmd = runtime_ipc.read_command()
        if cmd and cmd.get("id") and cmd.get("id") != last_cmd_id:
            last_cmd_id = cmd["id"]
            action = cmd.get("action")
            if action == "stop":
                if daemon_mode:
                    paused_idle = True
                else:
                    shutdown_requested = True
                return True
            if action in ("resume", "start"):
                if paused_idle:
                    paused_idle = False
                    return True
                return False
            if action == "reload":
                return _apply_hot_reload(shared_matrix)
            if action in ("next", "jump", "play_effect"):
                paused_idle = False
                pending_cmd = cmd
                return True

        # 2. Check live config.json edits for seamless hot-reload
        current_mtime = runtime_ipc.get_active_config_mtime()
        if current_mtime != last_config_mtime:
            return _apply_hot_reload(shared_matrix)

        return False

    def choose_next_effect():
        nonlocal pending_cmd, current_index, current_effect_name, current_effect_config

        cmd = pending_cmd
        pending_cmd = None

        if cmd:
            action = cmd.get("action")
            if action == "play_effect":
                fx_name = cmd.get("effect")
                fx_cfg = cmd.get("config") or {}
                if isinstance(fx_name, str) and fx_name:
                    current_index = None
                    current_effect_name = fx_name
                    current_effect_config = fx_cfg if isinstance(fx_cfg, dict) else {}
                    return build_single_effect(fx_name, current_effect_config), "single"
            elif action == "jump":
                target_idx = cmd.get("index")
                if (
                    not isinstance(target_idx, bool)
                    and isinstance(target_idx, int)
                    and 0 <= target_idx < len(effects)
                ):
                    current_index = target_idx
                    chosen = effects[target_idx]
                    current_effect_name = chosen["name"]
                    current_effect_config = chosen["effect"]
                    return chosen, "playlist"

        if not effects:
            current_index = None
            current_effect_name = None
            current_effect_config = {}
            return None, "idle"

        next_idx = _pick_next_index(len(effects), current_index)
        current_index = next_idx
        chosen = effects[next_idx]
        current_effect_name = chosen["name"]
        current_effect_config = chosen["effect"]
        return chosen, "playlist"

    shared_matrix = main.Matrix()
    shared_matrix.set_interrupt_check(lambda: poll_control(shared_matrix))
    try:
        while not shutdown_requested:
            if paused_idle:
                # Daemon stays alive with LEDs blanked so Studio Start resumes instantly without sudo
                shared_matrix.reset()
                shared_matrix.show(delay_ms=0)
                runtime_ipc.clear_frame_snapshot()
                current_index = None
                current_effect_name = None
                current_effect_config = {}
                publish_state("stopped", "stopped")
                while paused_idle and not shutdown_requested:
                    shared_matrix.reset_timer()
                    shared_matrix.delay(150)
                    poll_control(shared_matrix)
                continue

            try:
                effect_obj, mode = choose_next_effect()
            except Exception as exc:  # pylint: disable=broad-exception-caught
                print(f"Error selecting next effect: {exc}", flush=True)
                time.sleep(0.5)
                continue

            if effect_obj is None:
                publish_state("idle", "idle")
                time.sleep(0.25)
                poll_control(shared_matrix)
                continue

            effect_started_at = time.time()
            publish_state("playing", mode)
            try:
                _run_effect_obj(effect_obj, shared_matrix)
            except SystemExit as exc:
                if exc.code in (None, 0):
                    shutdown_requested = True
                    break
                print(
                    f"Effect {effect_obj['name']} exited with error code {exc.code}",
                    flush=True,
                )
                time.sleep(0.5)
            except Exception as exc:  # pylint: disable=broad-exception-caught
                print(
                    f"Error running effect {effect_obj['name']}: {exc}",
                    flush=True,
                )
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        runtime_ipc.clear_frame_snapshot()
        daemon_mode = False
        publish_state("stopped", "stopped")
        shared_matrix.close()


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description="LED Matrix playlist & effect runner")
    parser.add_argument(
        "--daemon",
        action="store_true",
        default=os.environ.get("LED_MATRIX_DAEMON") == "1",
        help="Stay alive with LEDs off on IPC stop so Studio Start resumes without root.",
    )
    parser.add_argument(
        "--effect",
        default=None,
        help="Run a single effect instead of the playlist.",
    )
    parser.add_argument(
        "--config",
        default="",
        help="JSON config object for --effect.",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    if args.effect:
        effect_cfg = {}
        if args.config:
            try:
                effect_cfg = json.loads(args.config)
            except json.JSONDecodeError:
                print("Error: Invalid effect config JSON", file=sys.stderr)
                sys.exit(1)
        print(
            f'Playlist JSON: {{"effect": "{args.effect}", "config": {json.dumps(effect_cfg)}}}'
        )
        _run_effect_obj(build_single_effect(args.effect, effect_cfg))
    else:
        main_loop(daemon_mode=args.daemon)
