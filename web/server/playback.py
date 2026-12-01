"""Local playlist process controller & IPC bridge for LED Matrix Studio."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from src.lib import runtime_ipc

from .config_store import is_safe_relative_media_path
from .effects import discover_effects


LOG_FILENAME = "playlist.log"
HEARTBEAT_STALE_SECONDS = 12.0
FRAME_STALE_SECONDS = runtime_ipc.FRAME_STALE_SECONDS
MAX_MIRROR_DIMENSION = runtime_ipc.MAX_MIRROR_DIMENSION
MAX_MIRROR_BYTES = runtime_ipc.MAX_MIRROR_BYTES


def _pid_alive(pid: int, updated_at: float) -> bool:
    if pid <= 0:
        return False
    # Reject missing or stale state even if the OS recycled the PID or left a zombie
    if updated_at <= 0 or (time.time() - updated_at) > HEARTBEAT_STALE_SECONDS:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # e.g. `sudo make playlist` or root systemd service on Raspberry Pi
        return updated_at > 0 and (time.time() - updated_at) < HEARTBEAT_STALE_SECONDS
    except OSError:
        return False


class PlaybackController:
    """Thread-safe controller for the local playlist runner and shared runtime_ipc."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()
        self.runtime_dir = runtime_ipc.get_runtime_dir(self.repo_root)
        self.state_path = self.runtime_dir / runtime_ipc.STATE_FILENAME
        self.command_path = self.runtime_dir / runtime_ipc.COMMAND_FILENAME
        self.mirror_dir = runtime_ipc.get_mirror_dir(self.repo_root)
        self.frame_path = runtime_ipc.get_frame_path(self.repo_root)
        self.mirror_lease_path = runtime_ipc.get_mirror_lease_path(self.repo_root)
        self.log_path = self.runtime_dir / LOG_FILENAME
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._log_handle: Optional[Any] = None

    def _send_command_locked(self, action: str, **extra: Any) -> Dict[str, Any]:
        try:
            return runtime_ipc.write_command(action, repo_root=self.repo_root, **extra)
        except PermissionError as exc:
            raise RuntimeError(
                "Permission denied writing to _runtime/. If `make playlist` was started "
                "with sudo, ensure _runtime/ is writable by the web server user."
            ) from exc

    def _validate_effect_request(
        self, effect: Any, config: Any
    ) -> tuple[str, Dict[str, Any]]:
        if not isinstance(effect, str) or not effect.strip():
            raise ValueError("effect name is required.")
        effect_name = effect.strip()
        known = {e["id"] for e in discover_effects(self.repo_root)}
        if effect_name not in known:
            raise ValueError(f"Unknown effect '{effect_name}'.")
        if config is None:
            cfg: Dict[str, Any] = {}
        elif isinstance(config, dict):
            cfg = dict(config)
        else:
            raise ValueError("config must be a JSON object.")
        if effect_name in ("image", "video") and "file" in cfg:
            if not is_safe_relative_media_path(cfg["file"]):
                raise ValueError("Media file path must be a relative path without '..'.")
        return effect_name, cfg

    def _validate_index(self, index: Any) -> int:
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            raise ValueError("index must be a non-negative integer.")
        return index

    def _resolve_python_executable(self) -> str:
        for venv_name in (".venv", "venv"):
            venv_python = self.repo_root / venv_name / "bin" / "python"
            if venv_python.is_file() and os.access(venv_python, os.X_OK):
                return str(venv_python)
        return sys.executable

    def _cleanup_finished_proc_locked(self) -> None:
        if self._proc is not None and self._proc.poll() is not None:
            self._proc = None
            if self._log_handle is not None:
                try:
                    self._log_handle.close()
                except OSError:
                    pass
                self._log_handle = None

    def _read_last_log_line(self) -> Optional[str]:
        if not self.log_path.is_file():
            return None
        try:
            lines = [
                ln.strip()
                for ln in self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if ln.strip()
            ]
            return lines[-1] if lines else None
        except OSError:
            return None

    def _is_idle_daemon_alive_locked(self, state: Optional[Dict[str, Any]]) -> bool:
        if not state or not state.get("daemon"):
            return False
        state_pid = int(state.get("pid") or 0)
        updated_at = float(state.get("updatedAt") or 0.0)
        return state.get("status") == "stopped" and _pid_alive(state_pid, updated_at)

    def _get_status_locked(self) -> Dict[str, Any]:
        self._cleanup_finished_proc_locked()
        managed_running = self._proc is not None and self._proc.poll() is None
        managed_pid = self._proc.pid if managed_running and self._proc else None

        state = runtime_ipc.read_state(self.repo_root)
        state_active = False
        pid = managed_pid
        managed = managed_running

        if state and state.get("status") in ("playing", "idle"):
            state_pid = int(state.get("pid") or 0)
            updated_at = float(state.get("updatedAt") or 0.0)
            if _pid_alive(state_pid, updated_at):
                state_active = True
                pid = state_pid
                managed = managed_running and (managed_pid == state_pid)

        running = state_active or managed_running

        if not running:
            return {
                "running": False,
                "managed": False,
                "pid": None,
                "status": "stopped",
                "mode": "stopped",
                "currentIndex": None,
                "currentEffect": None,
                "currentConfig": None,
                "playlistLength": state.get("playlistLength") if state else None,
                "playlistDelay": state.get("playlistDelay") if state else None,
                "startedAt": None,
                "elapsedSeconds": 0,
                "virtual": state.get("virtual") if state else None,
            }

        # Managed process just spawned and hasn't published its first live state yet
        if not state_active or state is None:
            return {
                "running": True,
                "managed": True,
                "pid": managed_pid,
                "status": "starting",
                "mode": "playlist",
                "currentIndex": None,
                "currentEffect": None,
                "currentConfig": None,
                "playlistLength": None,
                "playlistDelay": None,
                "startedAt": None,
                "elapsedSeconds": 0,
                "virtual": None,
            }

        started_at = state.get("startedAt")
        elapsed = (
            max(0.0, round(time.time() - float(started_at), 1))
            if isinstance(started_at, (int, float))
            else 0.0
        )

        return {
            "running": True,
            "managed": managed,
            "pid": pid,
            "status": state.get("status") or "playing",
            "mode": state.get("mode") or "playlist",
            "currentIndex": state.get("currentIndex"),
            "currentEffect": state.get("currentEffect"),
            "currentConfig": state.get("currentConfig"),
            "playlistLength": state.get("playlistLength"),
            "playlistDelay": state.get("playlistDelay"),
            "startedAt": started_at,
            "elapsedSeconds": elapsed,
            "virtual": state.get("virtual"),
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return self._get_status_locked()

    def start(
        self,
        *,
        index: Optional[int] = None,
        effect: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        validated_effect: Optional[str] = None
        validated_config: Dict[str, Any] = {}
        validated_index: Optional[int] = None

        if effect is not None:
            validated_effect, validated_config = self._validate_effect_request(effect, config)
        elif index is not None:
            validated_index = self._validate_index(index)

        woke_daemon = False
        with self._lock:
            status = self._get_status_locked()
            if status["running"]:
                if validated_effect is not None:
                    self._send_command_locked(
                        "play_effect", effect=validated_effect, config=validated_config
                    )
                elif validated_index is not None:
                    self._send_command_locked("jump", index=validated_index)
                return self._get_status_locked()

            # If a systemd/root daemon is alive in idle-stopped state, wake it via IPC
            state = runtime_ipc.read_state(self.repo_root)
            if self._is_idle_daemon_alive_locked(state):
                if validated_effect is not None:
                    self._send_command_locked(
                        "play_effect", effect=validated_effect, config=validated_config
                    )
                elif validated_index is not None:
                    self._send_command_locked("jump", index=validated_index)
                else:
                    self._send_command_locked("resume")
                woke_daemon = True
            else:
                script_path = self.repo_root / "src" / "load_playlist.py"
                if not script_path.is_file():
                    raise RuntimeError("src/load_playlist.py not found in repository.")

                if validated_effect is not None:
                    self._send_command_locked(
                        "play_effect", effect=validated_effect, config=validated_config
                    )
                elif validated_index is not None:
                    self._send_command_locked("jump", index=validated_index)

                python_bin = self._resolve_python_executable()
                self.runtime_dir.mkdir(parents=True, exist_ok=True)
                self._cleanup_finished_proc_locked()
                self._log_handle = self.log_path.open("wb")
                env = dict(os.environ)
                env.setdefault("PYTHONUNBUFFERED", "1")
                proc = subprocess.Popen(
                    [python_bin, str(script_path)],
                    cwd=str(self.repo_root),
                    stdout=self._log_handle,
                    stderr=subprocess.STDOUT,
                    env=env,
                )
                self._proc = proc

        if woke_daemon:
            time.sleep(0.25)
            return self.get_status()

        # Briefly verify newly spawned process didn't immediately crash on import/startup
        time.sleep(0.25)
        with self._lock:
            if self._proc is proc and proc.poll() is not None:
                code = proc.returncode
                self._cleanup_finished_proc_locked()
                last_line = self._read_last_log_line()
                raise RuntimeError(
                    f"Playlist runner exited immediately (code {code})"
                    + (f": {last_line}" if last_line else ".")
                )
            return self._get_status_locked()

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self._send_command_locked("stop")
            proc = self._proc

        if proc is not None and proc.poll() is None:
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=1.0)
                    except subprocess.TimeoutExpired:
                        pass
            with self._lock:
                self._cleanup_finished_proc_locked()
        else:
            time.sleep(0.2)

        return self.get_status()

    def skip_next(self) -> Dict[str, Any]:
        with self._lock:
            if self._get_status_locked()["running"]:
                self._send_command_locked("next")
                return self._get_status_locked()
        return self.start()

    def jump_to(self, index: int) -> Dict[str, Any]:
        validated_index = self._validate_index(index)
        with self._lock:
            if self._get_status_locked()["running"]:
                self._send_command_locked("jump", index=validated_index)
                return self._get_status_locked()
        return self.start(index=validated_index)

    def play_effect(
        self, effect: str, config: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        validated_effect, validated_config = self._validate_effect_request(effect, config)
        with self._lock:
            if self._get_status_locked()["running"]:
                self._send_command_locked(
                    "play_effect", effect=validated_effect, config=validated_config
                )
                return self._get_status_locked()
        return self.start(effect=validated_effect, config=validated_config)

    def notify_config_updated(self) -> None:
        """Notify any live runner (including an idle daemon) of config.json changes."""
        with self._lock:
            status = self._get_status_locked()
            state = runtime_ipc.read_state(self.repo_root)
            if status["running"] or self._is_idle_daemon_alive_locked(state):
                try:
                    self._send_command_locked("reload")
                except RuntimeError:
                    pass

    def read_frame_snapshot(self) -> Optional[Tuple[int, int, bytes, float]]:
        """Touch the live-mirror lease and return (width, height, rgb_bytes, mtime) if fresh."""
        return runtime_ipc.read_frame_snapshot(
            self.repo_root,
            stale_seconds=FRAME_STALE_SECONDS,
            max_dimension=MAX_MIRROR_DIMENSION,
        )

    def close_log_handle(self) -> None:
        """Close the open playlist log file handle without terminating a running playlist."""
        with self._lock:
            if self._log_handle is not None:
                try:
                    self._log_handle.close()
                except OSError:
                    pass
                self._log_handle = None

    def shutdown(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            self.stop()
        self.close_log_handle()
