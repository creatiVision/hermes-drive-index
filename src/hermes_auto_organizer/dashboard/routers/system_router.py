"""
FastAPI Router for System & Diagnostics (Mounts, Path Validator, Drive Index Status).

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter
from pydantic import BaseModel

from hermes_auto_organizer.infrastructure.storage.docker_mounts import docker_mount_service

router = APIRouter(prefix="/system", tags=["system"])


class PathCheckRequest(BaseModel):
    path: str


@router.get("/overview")
async def get_system_overview() -> Dict[str, Any]:
    """Return real mount list (full host paths), container status, and local Drive index presence."""
    mounts = docker_mount_service.get_mounts()
    drive_db = Path.home() / ".hermes" / "drive_index" / "personal_files" / "index.db"
    return {
        "ok": True,
        "in_container": docker_mount_service.is_in_container(),
        "mounts": [
            {
                "host_path": m["host_path"],
                "label": m["label"],
                "category": m["category"],
                "description": m["description"],
                "accessible": m["accessible"],
                "is_writable": m["is_writable"],
                "total_gb": m["total_gb"],
                "free_gb": m["free_gb"],
                "used_percent": m["used_percent"],
            }
            for m in mounts
        ],
        "drive_index_db_exists": drive_db.exists(),
        "drive_index_db_path": str(drive_db),
    }


@router.post("/check-path")
async def check_host_path(req: PathCheckRequest) -> Dict[str, Any]:
    """Validate whether a host path is mounted and writable."""
    res = docker_mount_service.validate_destination_path(req.path)
    return {
        "ok": True,
        "valid": res["valid"],
        "is_mounted": res["is_mounted"],
        "is_writable": res["is_writable"],
        "host_path": res["host_path"],
        "message": res["message"],
    }
