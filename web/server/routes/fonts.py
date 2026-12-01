"""Font catalog, upload, download, and deletion routes."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Dict
from urllib.parse import parse_qs, urlparse

if TYPE_CHECKING:
    from ..app import AppContext, MatrixRequestHandler
    from ..router import Router


def register_font_routes(router: Router, ctx: AppContext) -> None:
    @router.get("/api/fonts", require_auth=True)
    def list_fonts(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        req.send_json({"fonts": ctx.font_store.list_fonts()})

    @router.get("/api/fonts/file", require_auth=True)
    def get_font_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        query = parse_qs(urlparse(req.path).query)
        rel_file = (query.get("file") or [""])[0]
        try:
            target = ctx.font_store.resolve_font_path(rel_file)
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        except FileNotFoundError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.NOT_FOUND)
            return
        ext = target.suffix.lower()
        content_type = "font/otf" if ext == ".otf" else "font/ttf"
        data = target.read_bytes()
        req.send_response(int(HTTPStatus.OK))
        req._write_security_headers()
        req.send_header("Content-Type", content_type)
        req.send_header("Cache-Control", "private, max-age=86400")
        req.send_header("Content-Length", str(len(data)))
        req.end_headers()
        req.wfile.write(data)

    @router.post("/api/fonts/upload", require_auth=True)
    def upload_font_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        filename = str(body.get("filename", "custom.ttf"))
        data_base64 = body.get("dataBase64")
        if not isinstance(data_base64, str) or not data_base64:
            req.send_json(
                {"error": "Missing dataBase64 payload."},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        try:
            saved = ctx.font_store.save_uploaded_font(filename, data_base64)
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(
            {"font": saved, "fonts": ctx.font_store.list_fonts()},
            status=HTTPStatus.CREATED,
        )

    @router.delete("/api/fonts/file", require_auth=True)
    def delete_font_file(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        query = parse_qs(urlparse(req.path).query)
        rel_file = (query.get("file") or [""])[0]
        try:
            deleted = ctx.font_store.delete_uploaded_font(rel_file)
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not deleted:
            req.send_json(
                {"error": "Uploaded font not found."}, status=HTTPStatus.NOT_FOUND
            )
            return
        req.send_json({"deleted": rel_file, "fonts": ctx.font_store.list_fonts()})
