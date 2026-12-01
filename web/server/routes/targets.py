"""Local-only remote target management routes."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Dict

from ..targets import RemoteRequestError, RemoteUnreachableError

if TYPE_CHECKING:
    from ..app import AppContext, MatrixRequestHandler
    from ..router import Router


def register_target_routes(router: Router, ctx: AppContext) -> None:
    @router.get("/api/targets", require_auth=True)
    def list_targets(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        req.send_json(ctx.targets.list_targets())

    @router.post("/api/targets", require_auth=True)
    def add_target(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        try:
            created = ctx.targets.add_target(
                str(body.get("name", "")), str(body.get("url", ""))
            )
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        payload = ctx.targets.list_targets()
        payload["target"] = created
        req.send_json(payload, status=HTTPStatus.CREATED)

    @router.post("/api/targets/test", require_auth=True)
    def test_target_url(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        try:
            result = ctx.targets.test_url(str(body.get("url", "")))
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(result)

    @router.post("/api/targets/active", require_auth=True)
    def set_active_target(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        try:
            state = ctx.targets.set_active_target(str(body.get("targetId", "")))
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        req.send_json(state)

    @router.delete("/api/targets/:id", require_auth=True)
    def delete_target(req: MatrixRequestHandler, params: Dict[str, str]) -> None:
        try:
            deleted = ctx.targets.delete_target(params["id"])
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not deleted:
            req.send_json({"error": "Target not found."}, status=HTTPStatus.NOT_FOUND)
            return
        req.send_json(ctx.targets.list_targets())

    @router.post("/api/targets/:id/test", require_auth=True)
    def test_saved_target(req: MatrixRequestHandler, params: Dict[str, str]) -> None:
        entry = ctx.targets.get_target(params["id"])
        if not entry:
            req.send_json({"error": "Target not found."}, status=HTTPStatus.NOT_FOUND)
            return
        token = entry.get("sessionToken", "")
        result = ctx.targets.test_url(entry["url"], session_token=token)
        if result.get("reachable") and not result.get("authenticated") and token:
            ctx.targets.clear_target_session(entry["id"], expected_token=token)
        result["targetsState"] = ctx.targets.list_targets()
        req.send_json(result)

    @router.post("/api/targets/:id/login", require_auth=True)
    def login_remote_target(req: MatrixRequestHandler, params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        try:
            result = ctx.targets.authenticate_target(
                params["id"],
                str(body.get("password", "")),
                setup=bool(body.get("setup", False)),
            )
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        except RemoteUnreachableError as exc:
            req.send_json(
                {
                    "error": str(exc),
                    "remoteUnreachable": True,
                    "targetId": params["id"],
                },
                status=HTTPStatus.BAD_GATEWAY,
            )
            return
        except RemoteRequestError as exc:
            extra = (
                {"X-Remote-Auth-Required": "1"} if exc.remote_auth_required else None
            )
            req.send_json(
                {
                    "error": str(exc),
                    "remoteAuthRequired": exc.remote_auth_required,
                    "targetId": params["id"],
                },
                status=HTTPStatus(exc.status),
                extra_headers=extra,
            )
            return
        result["targetsState"] = ctx.targets.list_targets()
        req.send_json(result)

    @router.post("/api/targets/:id/logout", require_auth=True)
    def logout_remote_target(req: MatrixRequestHandler, params: Dict[str, str]) -> None:
        try:
            result = ctx.targets.logout_target(params["id"])
        except ValueError as exc:
            req.send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        result["targetsState"] = ctx.targets.list_targets()
        req.send_json(result)
