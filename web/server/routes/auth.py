"""Health and authentication routes."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Dict

from ..auth import RATE_LIMIT_ERROR

if TYPE_CHECKING:
    from ..app import AppContext, MatrixRequestHandler
    from ..router import Router


def register_auth_routes(router: Router, ctx: AppContext) -> None:
    @router.get("/api/health", require_auth=False)
    def health(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        req.send_json({"status": "ok"})

    @router.get("/api/auth/status", require_auth=False)
    def auth_status(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        session = ctx.auth.extract_session_from_cookie_header(
            req.headers.get("Cookie")
        )
        req.send_json(
            {
                "initialized": ctx.auth.is_initialized,
                "authenticated": session is not None,
                "envManaged": ctx.auth.is_env_managed,
                "expiresAt": session.get("exp") if session else None,
            }
        )

    @router.post("/api/auth/setup", require_auth=False)
    def auth_setup(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        password = str(body.get("password", ""))
        ok, err = ctx.auth.setup_password(password)
        if not ok:
            req.send_json({"error": err}, status=HTTPStatus.BAD_REQUEST)
            return
        token = ctx.auth.create_session_token()
        cookie = ctx.auth.build_set_cookie_header(
            token, secure=req.is_https_request()
        )
        req.send_json(
            {
                "initialized": True,
                "authenticated": True,
                "envManaged": ctx.auth.is_env_managed,
            },
            extra_headers={"Set-Cookie": cookie},
        )

    @router.post("/api/auth/login", require_auth=False)
    def auth_login(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        body = req.read_json_body()
        if body is None:
            return
        password = str(body.get("password", ""))
        client_ip = req.client_address[0] if req.client_address else "unknown"
        ok, err = ctx.auth.authenticate(password, client_ip)
        if not ok:
            status = (
                HTTPStatus.TOO_MANY_REQUESTS
                if err == RATE_LIMIT_ERROR
                else HTTPStatus.UNAUTHORIZED
            )
            req.send_json({"error": err}, status=status)
            return
        token = ctx.auth.create_session_token()
        cookie = ctx.auth.build_set_cookie_header(
            token, secure=req.is_https_request()
        )
        req.send_json(
            {
                "initialized": True,
                "authenticated": True,
                "envManaged": ctx.auth.is_env_managed,
            },
            extra_headers={"Set-Cookie": cookie},
        )

    @router.post("/api/auth/logout", require_auth=False)
    def auth_logout(req: MatrixRequestHandler, _params: Dict[str, str]) -> None:
        req.send_json(
            {"authenticated": False},
            extra_headers={
                "Set-Cookie": ctx.auth.build_clear_cookie_header(
                    secure=req.is_https_request()
                )
            },
        )

    @router.post("/api/auth/change-password", require_auth=True)
    def auth_change_password(
        req: MatrixRequestHandler, _params: Dict[str, str]
    ) -> None:
        body = req.read_json_body()
        if body is None:
            return
        current_password = str(body.get("currentPassword", ""))
        new_password = str(body.get("newPassword", ""))
        ok, err = ctx.auth.change_password(current_password, new_password)
        if not ok:
            req.send_json({"error": err}, status=HTTPStatus.BAD_REQUEST)
            return
        token = ctx.auth.create_session_token()
        cookie = ctx.auth.build_set_cookie_header(
            token, secure=req.is_https_request()
        )
        req.send_json(
            {"ok": True},
            extra_headers={"Set-Cookie": cookie},
        )
