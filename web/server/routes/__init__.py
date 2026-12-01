"""Route registration package for LED Matrix Studio HTTP API."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .auth import register_auth_routes
from .config import register_config_routes
from .fonts import register_font_routes
from .media import register_media_routes
from .playback import register_playback_routes
from .system import register_system_routes
from .targets import register_target_routes

if TYPE_CHECKING:
    from ..app import AppContext
    from ..router import Router


def register_all_routes(router: Router, ctx: AppContext) -> None:
    register_auth_routes(router, ctx)
    register_config_routes(router, ctx)
    register_font_routes(router, ctx)
    register_media_routes(router, ctx)
    register_playback_routes(router, ctx)
    register_target_routes(router, ctx)
    register_system_routes(router, ctx)
