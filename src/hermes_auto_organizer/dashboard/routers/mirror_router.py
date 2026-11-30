"""
FastAPI Router for Program Area 2: Sync & Mirror (Google Drive Mirror Active + Syncthing LAN Read-Only).

Completely independent of File Organizer taxonomy or acceptance gates.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService

router = APIRouter(prefix="/mirror", tags=["sync-mirror"])

_mirror_service: Optional[SyncMirrorService] = None


def get_sync_mirror_service() -> SyncMirrorService:
    global _mirror_service
    if _mirror_service is None:
        _mirror_service = SyncMirrorService()
    return _mirror_service


class MirrorMappingUpsertRequest(BaseModel):
    id: Optional[str] = None
    name: str
    local_path: str
    drive_folder_path: str
    drive_folder_id: Optional[str] = None
    direction: str = "bidirectional"
    include_patterns: List[str] = Field(default_factory=list)
    exclude_patterns: List[str] = Field(default_factory=list)
    is_active: bool = True
    deletion_guard: bool = True


class MirrorMappingToggleRequest(BaseModel):
    id: str
    is_active: bool


class MirrorExecuteRequest(BaseModel):
    approved_relative_paths: Optional[List[str]] = None
    conflict_resolutions: Dict[str, str] = Field(default_factory=dict)
    allow_deletions: bool = False


@router.get("/mappings")
async def list_mirror_mappings() -> Dict[str, Any]:
    svc = get_sync_mirror_service()
    mappings = svc.list_mappings()
    return {"ok": True, "total": len(mappings), "mappings": mappings}


@router.post("/mappings")
async def upsert_mirror_mapping(req: MirrorMappingUpsertRequest) -> Dict[str, Any]:
    svc = get_sync_mirror_service()
    try:
        mapping = svc.upsert_mapping(
            mapping_id=req.id,
            name=req.name,
            local_path=req.local_path,
            drive_folder_path=req.drive_folder_path,
            drive_folder_id=req.drive_folder_id,
            direction=req.direction,
            include_patterns=req.include_patterns,
            exclude_patterns=req.exclude_patterns,
            is_active=req.is_active,
            deletion_guard=req.deletion_guard,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "mapping": mapping}


@router.post("/mappings/toggle")
async def toggle_mirror_mapping(req: MirrorMappingToggleRequest) -> Dict[str, Any]:
    svc = get_sync_mirror_service()
    updated = svc.toggle_mapping(req.id, req.is_active)
    if not updated:
        raise HTTPException(status_code=404, detail="Mirror-Mapping nicht gefunden")
    return {"ok": True, "id": req.id, "is_active": req.is_active}


@router.delete("/mappings/{mapping_id}")
async def delete_mirror_mapping(mapping_id: str) -> Dict[str, Any]:
    svc = get_sync_mirror_service()
    deleted = svc.delete_mapping(mapping_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Mirror-Mapping nicht gefunden")
    return {"ok": True, "deleted": mapping_id}


@router.post("/{mapping_id}/verify")
async def verify_mirror_mapping(mapping_id: str) -> Dict[str, Any]:
    """Run real 3-way integrity verification and produce a full-host-path SyncPlan."""
    svc = get_sync_mirror_service()
    res = svc.verify_and_plan(mapping_id)
    if not res.get("ok"):
        raise HTTPException(status_code=404 if "nicht gefunden" in res.get("error", "") else 400, detail=res.get("error"))
    return res


@router.post("/{mapping_id}/execute")
async def execute_mirror_mapping(mapping_id: str, req: MirrorExecuteRequest) -> Dict[str, Any]:
    """Execute verified sync actions with explicit conflict resolutions and Deletion-Guard."""
    svc = get_sync_mirror_service()
    res = svc.execute_sync(
        mapping_id,
        approved_relative_paths=req.approved_relative_paths,
        conflict_resolutions=req.conflict_resolutions,
        allow_deletions=req.allow_deletions,
    )
    if not res.get("ok") and not res.get("drive_connected", True):
        raise HTTPException(status_code=503, detail=res.get("error", "Google Drive nicht verbunden"))
    return res


@router.get("/history")
async def get_mirror_history(mapping_name: Optional[str] = None, limit: int = 50) -> Dict[str, Any]:
    svc = get_sync_mirror_service()
    history = svc.get_sync_history(mapping_name=mapping_name, limit=max(1, min(limit, 200)))
    return {"ok": True, "total": len(history), "history": history}


@router.get("/syncthing")
async def get_syncthing_status() -> Dict[str, Any]:
    """Read-only Syncthing LAN mesh overview with GDrive overlap warnings."""
    svc = get_sync_mirror_service()
    return svc.get_syncthing_overview()
