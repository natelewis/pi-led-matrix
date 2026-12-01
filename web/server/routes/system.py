"""System git-update and restart routes."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Dict
from urllib.parse import parse_qs, urlparse

from ..git_ops import GitOperationError

if TYPE_CHECKING:
    from ..app import AppContext, MatrixRequestHandler
    from ..router import Router


def register_system_routes(router: Router, ctx: AppContext) -> None:
    @router.get("/api/system/git-status", require_auth=True)
    def system_git_status(
        req: MatrixRequestHandler, _params: Dict[str, str]
    ) -> None:
        parsed = urlparse(req.path)
        qs = parse_qs(parsed.query)
        do_fetch = (qs.get("fetch", ["0"])[0] or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        try:
            status = ctx.git_updater.get_status(fetch=do_fetch)
        except GitOperationError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus(exc.status))
            return
        status["canRestart"] = ctx.restart_callback is not None
        req.send_json(status)

    @router.post("/api/system/git-pull", require_auth=True)
    def system_git_pull(
        req: MatrixRequestHandler, _params: Dict[str, str]
    ) -> None:
        body = req.read_json_body()
        if body is None:
            return
        auto_rebuild = bool(body.get("autoRebuild", True))
        try:
            result = ctx.git_updater.pull(auto_rebuild=auto_rebuild)
        except GitOperationError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus(exc.status))
            return
        result["canRestart"] = ctx.restart_callback is not None
        req.send_json(result)

    @router.post("/api/system/restart", require_auth=True)
    def system_restart(
        req: MatrixRequestHandler, _params: Dict[str, str]
    ) -> None:
        if ctx.restart_callback is None:
            req.send_json(
                {"error": "Server restart is not enabled in this runtime."},
                status=HTTPStatus.NOT_IMPLEMENTED,
            )
            return
        req.send_json({"restarting": True})
        ctx.restart_callback()
