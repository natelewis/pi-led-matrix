"""Configuration read/write/reset routes."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Dict

from ..config_store import ConfigValidationError

if TYPE_CHECKING:
    from ..app import AppContext, MatrixRequestHandler
    from ..router import Router


def register_config_routes(router: Router, ctx: AppContext) -> None:
    @router.get("/api/config", require_auth=True)
    def get_config(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        data = ctx.config_store.load()
        data["schema"] = ctx.config_store.get_schema_metadata()
        req.send_json(data)

    @router.put("/api/config", require_auth=True)
    def put_config(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        candidate = body.get("config", body) if isinstance(body, dict) else body
        try:
            saved = ctx.config_store.save(candidate)
        except ConfigValidationError as exc:
            req.send_json(
                {"error": "Validation failed", "fields": exc.errors},
                status=HTTPStatus.UNPROCESSABLE_ENTITY,
            )
            return
        saved["schema"] = ctx.config_store.get_schema_metadata()
        ctx.playback.notify_config_updated()
        req.send_json(saved)

    @router.post("/api/config/reset", require_auth=True)
    def reset_config(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        reset_data = ctx.config_store.reset_to_defaults()
        reset_data["schema"] = ctx.config_store.get_schema_metadata()
        ctx.playback.notify_config_updated()
        req.send_json(reset_data)

    @router.get("/api/config/defaults", require_auth=True)
    def get_default_config(
        req: MatrixRequestHandler, _params: Dict[str, str]
    ) -> None:
        req.send_json({"config": ctx.config_store.load_default_config()})
