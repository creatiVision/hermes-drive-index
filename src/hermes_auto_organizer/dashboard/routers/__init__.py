"""Modular FastAPI routers for the KISS Hermes Auto-Organizer dashboard."""

from __future__ import annotations

from hermes_auto_organizer.dashboard.routers.mirror_router import (
    get_sync_mirror_service,
    router as mirror_router,
)
from hermes_auto_organizer.dashboard.routers.organizer_router import (
    get_organizer_session_service,
    router as organizer_router,
)
from hermes_auto_organizer.dashboard.routers.system_router import router as system_router

__all__ = [
    "get_organizer_session_service",
    "get_sync_mirror_service",
    "mirror_router",
    "organizer_router",
    "system_router",
]
