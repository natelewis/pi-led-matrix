"""HTTP server entry point for the pi-led-matrix web configurator.

Runs with Python 3 standard library only so it works effortlessly on Raspberry Pi
and macOS without compiling native dependencies.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import posixpath
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import parse_qs, urlparse

from .auth import AuthManager
from .config_store import ConfigStore
from .fonts import FontStore
from .git_ops import GitRepoUpdater
from .media import ImageMediaStore, VideoMediaStore
from .playback import PlaybackController
from .router import Router
from .routes import register_all_routes
from .targets import TargetManager


MAX_BODY_BYTES = 10_485_760  # 10 MiB
MAX_CONCURRENT_REQUESTS = 64
KEEP_ALIVE_IDLE_TIMEOUT = 15.0
LOCAL_ONLY_PREFIXES = ("/api/health", "/api/auth/", "/api/targets")


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant not allowed: {token}")


class AppContext:
    """Shared application state injected into every HTTP request handler."""

    def __init__(
        self,
        repo_root: Path,
        *,
        static_dir: Optional[Path] = None,
        auth_file: Optional[Path] = None,
        targets_file: Optional[Path] = None,
        env_password: Optional[str] = None,
        restart_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.web_root = self.repo_root / "web"
        self.static_dir = (
            static_dir.resolve()
            if static_dir is not None
            else (self.web_root / "client" / "dist").resolve()
        )
        self.auth = AuthManager(
            auth_file if auth_file is not None else self.web_root / ".auth.json",
            env_password=env_password,
        )
        self.targets = TargetManager(
            targets_file if targets_file is not None else self.web_root / ".targets.json"
        )
        self.config_store = ConfigStore(self.repo_root)
        self.font_store = FontStore(self.repo_root)
        self.media_store = ImageMediaStore(self.repo_root)
        self.video_store = VideoMediaStore(self.repo_root)
        self.playback = PlaybackController(self.repo_root)
        self.git_updater = GitRepoUpdater(self.repo_root)
        self.restart_callback = restart_callback
        self.router = self._build_router()

    def _build_router(self) -> Router:
        router = Router()
        register_all_routes(router, self)
        return router


class MatrixRequestHandler(BaseHTTPRequestHandler):
    """Handles API routes and serves the built React SPA."""

    server_version = "PiLEDMatrixWeb/1.0"
    protocol_version = "HTTP/1.1"
    timeout = KEEP_ALIVE_IDLE_TIMEOUT

    @property
    def ctx(self) -> AppContext:
        return self.server.app_ctx  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        if os.environ.get("LED_MATRIX_WEB_QUIET") == "1":
            return
        super().log_message(format, *args)

    def log_error(self, format: str, *args: Any) -> None:  # noqa: A002
        if args and isinstance(args[0], TimeoutError):
            return
        super().log_error(format, *args)

    def is_https_request(self) -> bool:
        proto = self.headers.get("X-Forwarded-Proto", "")
        return proto.lower() == "https"

    def _is_csrf_safe(self) -> bool:
        """Verify same-origin Origin / Sec-Fetch-Site headers on mutating API calls."""
        sec_fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_fetch_site in ("cross-site", "same-site"):
            return False

        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            host = (self.headers.get("Host") or "").strip().lower()
            parsed = urlparse(origin)
            origin_host = (parsed.netloc or "").lower()
            if not host or origin_host != host:
                return False

        return True

    def _write_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "same-origin")

    def send_json(
        self,
        payload: Any,
        *,
        status: HTTPStatus = HTTPStatus.OK,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        encoded = json.dumps(payload, allow_nan=False).encode("utf-8")
        self.send_response(int(status))
        self._write_security_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(encoded)))
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(encoded)

    def send_file_with_range(self, file_path: Path) -> None:
        """Stream a media file with HTTP Range (206 Partial Content) support for video players."""
        file_size = file_path.stat().st_size
        content_type, _ = mimetypes.guess_type(str(file_path))
        content_type = content_type or "application/octet-stream"
        range_header = self.headers.get("Range")

        start = 0
        end = file_size - 1
        status = HTTPStatus.OK

        if range_header and range_header.startswith("bytes="):
            spec = range_header.replace("bytes=", "", 1).split(",", 1)[0].strip()
            parts = spec.split("-", 1)
            if len(parts) != 2 or (not parts[0] and not parts[1]):
                self.send_response(int(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE))
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            try:
                if parts[0]:
                    start = int(parts[0])
                if parts[1]:
                    end = int(parts[1])
                if not parts[0] and parts[1]:
                    suffix = int(parts[1])
                    if suffix <= 0:
                        raise ValueError("Invalid suffix range")
                    start = max(0, file_size - suffix)
                    end = file_size - 1
            except ValueError:
                self.send_response(int(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE))
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if file_size == 0 or start < 0 or start >= file_size or end < start:
                self.send_response(int(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE))
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            end = min(end, file_size - 1)
            status = HTTPStatus.PARTIAL_CONTENT

        length = max(0, end - start + 1) if file_size > 0 else 0
        self.send_response(int(status))
        self._write_security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, max-age=3600")
        self.send_header("Content-Length", str(length))
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        try:
            with file_path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def read_json_body(self) -> Optional[Dict[str, Any]]:
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if content_type and content_type != "application/json":
            self.send_json(
                {"error": "Content-Type must be application/json."},
                status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            )
            return None

        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self.send_json(
                {"error": "Missing Content-Length header."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return None
        try:
            length = int(raw_len)
        except ValueError:
            self.send_json(
                {"error": "Invalid Content-Length header."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return None
        if length < 0 or length > MAX_BODY_BYTES:
            self.send_json(
                {"error": "Request body too large."},
                status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
            return None
        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        self._body_consumed = True
        try:
            parsed = json.loads(
                raw_body.decode("utf-8"),
                parse_constant=_reject_json_constant,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            self.send_json(
                {"error": "Request body must be valid JSON."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return None
        if not isinstance(parsed, dict):
            self.send_json(
                {"error": "JSON body must be an object."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return None
        return parsed

    def _drain_or_close_unconsumed_body(self) -> None:
        """Keep HTTP/1.1 keep-alive streams synchronized if a route did not read the request body."""
        if getattr(self, "_body_consumed", False):
            return
        raw_len = self.headers.get("Content-Length")
        if not raw_len:
            return
        try:
            length = int(raw_len)
        except ValueError:
            self.close_connection = True
            return
        if length <= 0:
            return
        if length <= 65536:
            try:
                self.rfile.read(length)
                self._body_consumed = True
                return
            except OSError:
                pass
        self.close_connection = True

    def _dispatch(self, method: str) -> None:
        self._body_consumed = False
        try:
            self._dispatch_inner(method)
        finally:
            self._drain_or_close_unconsumed_body()

    def _dispatch_inner(self, method: str) -> None:
        parsed_url = urlparse(self.path)
        path = parsed_url.path

        if path.startswith("/api/"):
            matched = self.ctx.router.match(method, path)
            if not matched:
                self.send_json(
                    {"error": f"Endpoint not found: {method} {path}"},
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            route, params = matched
            if method in ("POST", "PUT", "DELETE") and not self._is_csrf_safe():
                self.send_json(
                    {"error": "Cross-origin request blocked."},
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            if route.require_auth:
                session = self.ctx.auth.extract_session_from_cookie_header(
                    self.headers.get("Cookie")
                )
                if session is None:
                    self.send_json(
                        {"error": "Authentication required."},
                        status=HTTPStatus.UNAUTHORIZED,
                    )
                    return

            # Transparently proxy target-scoped APIs to the selected remote Pi (loop-safe)
            is_local_only = any(
                path == prefix or path.startswith(prefix)
                for prefix in LOCAL_ONLY_PREFIXES
            )
            if not is_local_only and self.headers.get("X-Led-Matrix-Proxy") != "1":
                requested_target = self.headers.get("X-Matrix-Target")
                if not requested_target and method == "GET" and parsed_url.query:
                    qs_target = parse_qs(parsed_url.query).get("_target", [""])[0].strip()
                    if qs_target:
                        requested_target = qs_target
                try:
                    active_remote = self.ctx.targets.resolve_remote_for_request(
                        requested_target
                    )
                except ValueError as exc:
                    self.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return
                if active_remote is not None:
                    self.ctx.targets.proxy_request(
                        active_remote,
                        method,
                        self.path,
                        self.headers,
                        self.rfile,
                        self,
                    )
                    return

            try:
                route.handler(self, params)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:  # pragma: no cover - defensive fallback
                print(f"[web-server] Unhandled error on {method} {path}: {exc}", file=sys.stderr)
                try:
                    self.send_json(
                        {"error": "Internal server error."},
                        status=HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                except (BrokenPipeError, ConnectionResetError):
                    pass
            return

        if method in ("GET", "HEAD"):
            self._serve_static(path, head_only=(method == "HEAD"))
        else:
            self.send_json(
                {"error": "Method not allowed."},
                status=HTTPStatus.METHOD_NOT_ALLOWED,
            )

    def _serve_static(self, raw_path: str, *, head_only: bool = False) -> None:
        static_dir = self.ctx.static_dir
        if not static_dir.is_dir():
            message = (
                "Frontend build not found. Run `make web-build` (or `cd web/client && "
                "npm install && npm run build`) first, or run Vite dev server with `make web-dev`."
            ).encode("utf-8")
            self.send_response(int(HTTPStatus.SERVICE_UNAVAILABLE))
            self._write_security_headers()
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(message)))
            self.end_headers()
            if not head_only:
                self.wfile.write(message)
            return

        normalized = posixpath.normpath(raw_path).lstrip("/")
        if normalized in ("", "."):
            candidate = static_dir / "index.html"
        else:
            candidate = (static_dir / normalized).resolve()
            try:
                candidate.relative_to(static_dir)
            except ValueError:
                self.send_error(int(HTTPStatus.FORBIDDEN), "Forbidden")
                return
            if not candidate.is_file():
                candidate = static_dir / "index.html"

        if not candidate.is_file():
            self.send_error(int(HTTPStatus.NOT_FOUND), "Not Found")
            return

        content_type, _ = mimetypes.guess_type(str(candidate))
        if not content_type:
            content_type = "application/octet-stream"
        data = candidate.read_bytes()

        self.send_response(int(HTTPStatus.OK))
        self._write_security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if candidate.name == "index.html":
            self.send_header("Cache-Control", "no-cache")
        elif "assets" in candidate.relative_to(static_dir).parts:
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        else:
            self.send_header("Cache-Control", "public, max-age=3600")
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")


class MatrixHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer with bounded concurrency and HTTP/1.1 keep-alive support."""

    daemon_threads = True

    def __init__(self, server_address: Any, handler_cls: Any, max_workers: int = MAX_CONCURRENT_REQUESTS) -> None:
        self._worker_sem = threading.BoundedSemaphore(max_workers)
        super().__init__(server_address, handler_cls)

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        with self._worker_sem:
            super().process_request_thread(request, client_address)

    def server_close(self) -> None:
        app_ctx = getattr(self, "app_ctx", None)
        if app_ctx is not None:
            app_ctx.targets.close()
        super().server_close()


def create_server(
    host: str,
    port: int,
    *,
    repo_root: Path,
    static_dir: Optional[Path] = None,
    auth_file: Optional[Path] = None,
    targets_file: Optional[Path] = None,
    env_password: Optional[str] = None,
    restart_callback: Optional[Callable[[], None]] = None,
) -> ThreadingHTTPServer:
    httpd = MatrixHTTPServer((host, port), MatrixRequestHandler)
    httpd.app_ctx = AppContext(  # type: ignore[attr-defined]
        repo_root=repo_root,
        static_dir=static_dir,
        auth_file=auth_file,
        targets_file=targets_file,
        env_password=env_password,
        restart_callback=restart_callback,
    )
    return httpd


def _snapshot_server_mtimes(server_dir: Path) -> Dict[Path, float]:
    return {
        p: p.stat().st_mtime
        for p in server_dir.rglob("*.py")
        if p.is_file() and "__pycache__" not in p.parts
    }


def _run_with_reloader(raw_args: list[str]) -> None:
    server_dir = Path(__file__).resolve().parent
    child_args = [arg for arg in raw_args if arg != "--reload"]
    cmd = [sys.executable, "-m", "web.server.app", *child_args]

    mtimes = _snapshot_server_mtimes(server_dir)
    proc = subprocess.Popen(cmd)
    try:
        while True:
            time.sleep(0.5)
            current = _snapshot_server_mtimes(server_dir)
            if current != mtimes:
                print("\nDetected server code change — reloading web server...")
                mtimes = current
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1)
                proc = subprocess.Popen(cmd)
            elif proc.poll() is not None:
                break
    except KeyboardInterrupt:
        pass
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1)


def main() -> None:
    default_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Web configuration server for pi-led-matrix."
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("LED_MATRIX_WEB_HOST", "0.0.0.0"),
        help="Bind address (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("LED_MATRIX_WEB_PORT", "8080")),
        help="Port to listen on (default: 8080)",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(os.environ.get("LED_MATRIX_REPO_ROOT", str(default_root))),
        help="Path to the pi-led-matrix repository root",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Auto-restart the server when Python files in web/server/ change",
    )
    args = parser.parse_args()

    if args.reload:
        _run_with_reloader(sys.argv[1:])
        return

    restart_requested = threading.Event()
    httpd_holder: list[ThreadingHTTPServer] = []

    def _request_restart() -> None:
        if restart_requested.is_set():
            return
        restart_requested.set()

        def _trigger_shutdown() -> None:
            time.sleep(0.35)
            if httpd_holder:
                httpd_holder[0].shutdown()

        threading.Thread(target=_trigger_shutdown, daemon=True).start()

    httpd = create_server(
        args.host,
        args.port,
        repo_root=args.repo_root,
        restart_callback=_request_restart,
    )
    httpd_holder.append(httpd)
    print(f"LED Matrix Web Server listening on http://{args.host}:{args.port}")
    print(f"Repository root: {args.repo_root.resolve()}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down web server...")
    finally:
        if restart_requested.is_set():
            print("\nRestarting web server to load updated code...")
            sys.stdout.flush()
            sys.stderr.flush()
            httpd.app_ctx.playback.close_log_handle()  # type: ignore[attr-defined]
            httpd.server_close()
            os.execv(
                sys.executable,
                [sys.executable, "-m", "web.server.app", *sys.argv[1:]],
            )
        else:
            httpd.app_ctx.playback.shutdown()  # type: ignore[attr-defined]
            httpd.server_close()


if __name__ == "__main__":
    main()
