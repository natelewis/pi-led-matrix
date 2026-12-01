"""Live playback control and frame mirror routes."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Dict

if TYPE_CHECKING:
    from ..app import AppContext, MatrixRequestHandler
    from ..router import Router


def register_playback_routes(router: Router, ctx: AppContext) -> None:
    @router.get("/api/playback/status", require_auth=True)
    def playback_status(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        req.send_json(ctx.playback.get_status())

    @router.post("/api/playback/start", require_auth=True)
    def playback_start(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        try:
            status = ctx.playback.start(
                index=body.get("index"),
                effect=body.get("effect"),
                config=body.get("config"),
            )
        except (ValueError, RuntimeError) as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(status)

    @router.post("/api/playback/stop", require_auth=True)
    def playback_stop(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        try:
            status = ctx.playback.stop()
        except RuntimeError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(status)

    @router.post("/api/playback/next", require_auth=True)
    def playback_next(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        try:
            status = ctx.playback.skip_next()
        except RuntimeError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(status)

    @router.post("/api/playback/jump", require_auth=True)
    def playback_jump(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        try:
            status = ctx.playback.jump_to(body.get("index"))  # type: ignore[arg-type]
        except (ValueError, RuntimeError) as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(status)

    @router.post("/api/playback/play", require_auth=True)
    def playback_play_effect(
        req: MatrixRequestHandler, _params: Dict[str, str]
    ) -> None:
        body = req.read_json_body()
        if body is None:
            return
        try:
            status = ctx.playback.play_effect(
                body.get("effect", ""), body.get("config")
            )
        except (ValueError, RuntimeError) as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(status)

    @router.post("/api/playback/reload", require_auth=True)
    def playback_reload(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        ctx.playback.notify_config_updated()
        req.send_json(ctx.playback.get_status())

    @router.get("/api/playback/frame", require_auth=True)
    def playback_frame(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        snap = ctx.playback.read_frame_snapshot()
        if snap is None:
            req.send_response(int(HTTPStatus.NO_CONTENT))
            req._write_security_headers()
            req.send_header("Cache-Control", "no-store")
            req.end_headers()
            return
        width, height, rgb_bytes, mtime = snap
        req.send_response(int(HTTPStatus.OK))
        req._write_security_headers()
        req.send_header("Content-Type", "application/octet-stream")
        req.send_header("Cache-Control", "no-store")
        req.send_header("X-Matrix-Width", str(width))
        req.send_header("X-Matrix-Height", str(height))
        req.send_header("X-Frame-Timestamp", f"{mtime:.3f}")
        req.send_header("Content-Length", str(len(rgb_bytes)))
        req.end_headers()
        req.wfile.write(rgb_bytes)
