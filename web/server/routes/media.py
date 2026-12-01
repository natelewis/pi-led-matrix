"""Effects catalog and image/video media library routes."""

from __future__ import annotations

import math
import mimetypes
from http import HTTPStatus
from typing import TYPE_CHECKING, Dict
from urllib.parse import parse_qs, urlparse

from ..effects import discover_effects
from ..media import MAX_PNG_UPLOAD_BYTES
from ..preview import render_effect_preview

if TYPE_CHECKING:
    from ..app import AppContext, MatrixRequestHandler
    from ..router import Router


def register_media_routes(router: Router, ctx: AppContext) -> None:
    @router.get("/api/effects", require_auth=True)
    def get_effects(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        font_catalog = ctx.font_store.list_fonts()
        req.send_json(
            {
                "effects": discover_effects(ctx.repo_root),
                "fonts": [item["id"] for item in font_catalog],
                "fontCatalog": font_catalog,
            }
        )

    @router.post("/api/effects/:name/preview", require_auth=True)
    def preview_effect(req: MatrixRequestHandler, params: Dict[str, str]) -> None:
        effect_name = params.get("name", "")
        body = req.read_json_body()
        if body is None:
            return
        cfg_data = ctx.config_store.load()["config"]
        raw_w = body.get("width", cfg_data.get("pixel_width", 128))
        raw_h = body.get("height", cfg_data.get("pixel_height", 72))
        try:
            width = int(raw_w)
            height = int(raw_h)
        except (TypeError, ValueError):
            req.send_json(
                {"error": "width and height must be integers."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        effect_cfg = body.get("config")
        if effect_cfg is not None and not isinstance(effect_cfg, dict):
            req.send_json(
                {"error": "config must be a JSON object."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        try:
            payload = render_effect_preview(
                ctx.repo_root, effect_name, effect_cfg or {}, width, height
            )
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        except FileNotFoundError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.NOT_FOUND)
            return
        except NotImplementedError as exc:
            req.send_json(
                {"error": str(exc)}, status=HTTPStatus.NOT_IMPLEMENTED
            )
            return
        except Exception as exc:  # pylint: disable=broad-exception-caught
            req.send_json(
                {"error": f"Preview failed: {exc}"},
                status=HTTPStatus.UNPROCESSABLE_ENTITY,
            )
            return
        req.send_json(payload)

    @router.get("/api/effects/image/files", require_auth=True)
    def list_image_files(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        req.send_json({"files": ctx.media_store.list_images()})

    @router.post("/api/effects/image/upload", require_auth=True)
    def upload_image_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        content_type = (req.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type == "image/png":
            raw_len = req.headers.get("Content-Length")
            try:
                content_length = int(raw_len) if raw_len is not None else -1
            except ValueError:
                content_length = -1
            if content_length <= 0 or content_length > MAX_PNG_UPLOAD_BYTES:
                req.send_json(
                    {"error": "PNG upload is empty or exceeds maximum allowed size."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            query = parse_qs(urlparse(req.path).query)
            filename = (query.get("filename") or ["image.png"])[0]
            png_bytes = req.rfile.read(content_length)
            req._body_consumed = True
            try:
                saved = ctx.media_store.save_uploaded_png(
                    filename=filename,
                    png_bytes=png_bytes,
                )
            except ValueError as exc:
                req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            req.send_json(
                {"image": saved, "files": ctx.media_store.list_images()},
                status=HTTPStatus.CREATED,
            )
            return

        body = req.read_json_body()
        if body is None:
            return
        filename = str(body.get("filename", "image.png"))
        rgba_base64 = body.get("rgbaBase64")
        width = body.get("width")
        height = body.get("height")
        if not isinstance(rgba_base64, str) or not rgba_base64:
            req.send_json(
                {"error": "Missing rgbaBase64 payload."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        try:
            saved = ctx.media_store.save_uploaded_rgba(
                filename=filename,
                width=width,
                height=height,
                rgba_base64=rgba_base64,
            )
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(
            {"image": saved, "files": ctx.media_store.list_images()},
            status=HTTPStatus.CREATED,
        )

    @router.get("/api/effects/image/file", require_auth=True)
    def get_image_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        query = parse_qs(urlparse(req.path).query)
        rel_file = (query.get("file") or [""])[0]
        try:
            target = ctx.media_store.resolve_image_path(rel_file)
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not target.is_file():
            req.send_json({"error": "Image file not found."}, status=HTTPStatus.NOT_FOUND)
            return
        content_type, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        req.send_response(int(HTTPStatus.OK))
        req._write_security_headers()
        req.send_header("Content-Type", content_type or "application/octet-stream")
        req.send_header("Cache-Control", "private, max-age=3600")
        req.send_header("Content-Length", str(len(data)))
        req.end_headers()
        req.wfile.write(data)

    @router.delete("/api/effects/image/file", require_auth=True)
    def delete_image_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        query = parse_qs(urlparse(req.path).query)
        rel_file = (query.get("file") or [""])[0]
        try:
            deleted = ctx.media_store.delete_upload(rel_file)
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not deleted:
            req.send_json({"error": "Uploaded image not found."}, status=HTTPStatus.NOT_FOUND)
            return
        req.send_json({"deleted": rel_file, "files": ctx.media_store.list_images()})

    @router.get("/api/effects/video/files", require_auth=True)
    def list_video_files(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        req.send_json({"files": ctx.video_store.list_videos()})

    @router.post("/api/effects/video/upload", require_auth=True)
    def upload_video_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        raw_len = req.headers.get("Content-Length")
        try:
            content_length = int(raw_len) if raw_len is not None else -1
        except ValueError:
            content_length = -1
        if content_length <= 0:
            req.send_json(
                {"error": "Missing or invalid Content-Length header."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        query = parse_qs(urlparse(req.path).query)
        filename = (query.get("filename") or ["video.mp4"])[0]
        fit_mode = (query.get("fitMode") or ["crop"])[0]

        try:
            width = int((query.get("width") or ["0"])[0])
            height = int((query.get("height") or ["0"])[0])
        except ValueError:
            req.send_json(
                {"error": "width and height must be integers."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        crop_rect = None
        if all(k in query for k in ("cropX", "cropY", "cropW", "cropH")):
            try:
                raw_vals = [float(query[k][0]) for k in ("cropX", "cropY", "cropW", "cropH")]
                if not all(math.isfinite(v) for v in raw_vals):
                    raise ValueError("Crop coordinates must be finite numbers.")
                crop_rect = (
                    int(round(raw_vals[0])),
                    int(round(raw_vals[1])),
                    int(round(raw_vals[2])),
                    int(round(raw_vals[3])),
                )
            except (ValueError, OverflowError):
                req.send_json(
                    {"error": "Invalid crop parameters."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return

        start_sec = None
        end_sec = None
        try:
            if "startSec" in query and query["startSec"][0] != "":
                start_sec = float(query["startSec"][0])
                if not math.isfinite(start_sec):
                    raise ValueError("startSec must be finite")
            if "endSec" in query and query["endSec"][0] != "":
                end_sec = float(query["endSec"][0])
                if not math.isfinite(end_sec):
                    raise ValueError("endSec must be finite")
        except (ValueError, OverflowError):
            req.send_json(
                {"error": "Invalid trim startSec/endSec parameters."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return

        try:
            saved = ctx.video_store.save_uploaded_stream(
                req.rfile,
                content_length,
                filename=filename,
                width=width,
                height=height,
                fit_mode=fit_mode,
                crop_rect=crop_rect,
                start_sec=start_sec,
                end_sec=end_sec,
            )
            req._body_consumed = True
        except ValueError as exc:
            req._body_consumed = True
            req.close_connection = True
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        except RuntimeError as exc:
            req._body_consumed = True
            req.close_connection = True
            req.send_json(
                {"error": str(exc)}, status=HTTPStatus.UNPROCESSABLE_ENTITY
            )
            return

        req.send_json(
            {"video": saved, "files": ctx.video_store.list_videos()},
            status=HTTPStatus.CREATED,
        )

    @router.get("/api/effects/video/file", require_auth=True)
    def get_video_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        query = parse_qs(urlparse(req.path).query)
        rel_file = (query.get("file") or [""])[0]
        try:
            target = ctx.video_store.resolve_video_path(rel_file)
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not target.is_file():
            req.send_json(
                {"error": "Video file not found."}, status=HTTPStatus.NOT_FOUND
            )
            return
        req.send_file_with_range(target)

    @router.delete("/api/effects/video/file", require_auth=True)
    def delete_video_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        query = parse_qs(urlparse(req.path).query)
        rel_file = (query.get("file") or [""])[0]
        try:
            deleted = ctx.video_store.delete_upload(rel_file)
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not deleted:
            req.send_json(
                {"error": "Uploaded video not found."}, status=HTTPStatus.NOT_FOUND
            )
            return
        req.send_json({"deleted": rel_file, "files": ctx.video_store.list_videos()})
