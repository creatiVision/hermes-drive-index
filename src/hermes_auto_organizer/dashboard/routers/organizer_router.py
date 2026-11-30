"""
FastAPI Router for Program Area 1: File Organization (Tree-First, KISS Logic Check, Atomic Rollback).

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from hermes_auto_organizer.application.use_cases.multimodal_inspector import MultimodalMediaInspector
from hermes_auto_organizer.application.use_cases.organizer_session import OrganizerSessionService
from hermes_auto_organizer.application.use_cases.system_concept_service import SystemConceptService
from hermes_auto_organizer.dashboard.routers.mirror_router import get_sync_mirror_service

router = APIRouter(prefix="/organizer", tags=["organizer"])

_session_service: Optional[OrganizerSessionService] = None


def get_organizer_session_service() -> OrganizerSessionService:
    global _session_service
    if _session_service is None:
        sync_svc = get_sync_mirror_service()
        concept_svc = SystemConceptService(sync_mirror_service=sync_svc)
        mm_inspector = MultimodalMediaInspector()
        _session_service = OrganizerSessionService(
            sync_mirror_service=sync_svc,
            system_concept_service=concept_svc,
            multimodal_inspector=mm_inspector,
        )
    return _session_service


class EvaluateFolderRequest(BaseModel):
    host_path: str
    apply_logic_fixes: List[str] = Field(default_factory=list)
    granularity: str = "stage_2_fine"  # "stage_1_coarse" | "stage_2_fine"


class DriveRoleRequest(BaseModel):
    host_path: str
    role: str  # "dumpzone" | "target_drive" | "protected"


class GlobalIgnoreIssueRequest(BaseModel):
    issue_key: str


class InspectMediaRequest(BaseModel):
    manifest_id: str
    action_ids: Optional[List[str]] = None
    max_files: int = 10
    force_refresh: bool = False


class ExecuteManifestRequest(BaseModel):
    manifest_id: str
    selected_action_ids: List[str] = Field(default_factory=list)
    custom_targets: Dict[str, str] = Field(default_factory=dict)


class RollbackBatchRequest(BaseModel):
    batch_id: str


class PinPathRequest(BaseModel):
    root_host_path: str
    path: str
    pinned: bool = True


class IgnoreLogicIssueRequest(BaseModel):
    root_host_path: str
    issue_key: str


class ConfirmConceptRequest(BaseModel):
    root_host_path: str
    confirmed: bool = True


class WorkflowModeRequest(BaseModel):
    root_host_path: str
    mode: str  # "manual_review" | "auto_sort"


@router.get("/system-concept")
async def get_system_concept_endpoint() -> Dict[str, Any]:
    """Dynamically discover all drives, roles, Level-1/2 structures, Sync metadata & Hermes AI models."""
    svc = get_organizer_session_service()
    return await asyncio.to_thread(svc.get_system_concept)


@router.post("/drive-role")
async def set_drive_role_endpoint(req: DriveRoleRequest) -> Dict[str, Any]:
    """Persist a user override for a drive's storage role (dumpzone | target_drive | protected)."""
    if req.role not in {"dumpzone", "target_drive", "protected"}:
        raise HTTPException(
            status_code=400,
            detail="Ungültige Laufwerksrolle. Erlaubt: dumpzone, target_drive, protected",
        )
    svc = get_organizer_session_service()
    return await asyncio.to_thread(svc.set_drive_role, req.host_path, req.role)


@router.post("/global-logic-issues/ignore")
async def ignore_global_logic_issue_endpoint(req: GlobalIgnoreIssueRequest) -> Dict[str, Any]:
    """Mark a cross-drive global KISS logic warning as intentional."""
    svc = get_organizer_session_service()
    return await asyncio.to_thread(svc.ignore_global_logic_issue, req.issue_key)


@router.post("/inspect-media")
async def inspect_media_endpoint(req: InspectMediaRequest) -> Dict[str, Any]:
    """Run multimodal Hermes-profile AI inspection on unclear media/document files and refresh manifest."""
    svc = get_organizer_session_service()
    res = await asyncio.to_thread(
        svc.inspect_manifest_media,
        req.manifest_id,
        action_ids=req.action_ids,
        max_files=req.max_files,
        force_refresh=req.force_refresh,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "KI-Medienprüfung fehlgeschlagen"))
    return res


@router.post("/evaluate")
async def evaluate_folder_endpoint(req: EvaluateFolderRequest) -> Dict[str, Any]:
    """Profile directory tree, run KISS Pre-Sort Logic Check, and return transparent ChangeManifest."""
    if req.granularity not in {"stage_1_coarse", "stage_2_fine"}:
        raise HTTPException(
            status_code=400,
            detail="Ungültige Granularität. Erlaubt: stage_1_coarse, stage_2_fine",
        )
    svc = get_organizer_session_service()
    res = await asyncio.to_thread(
        svc.evaluate_folder,
        req.host_path,
        apply_logic_fixes=req.apply_logic_fixes,
        granularity=req.granularity,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Evaluierung fehlgeschlagen"))
    return res


@router.post("/execute")
async def execute_manifest_endpoint(req: ExecuteManifestRequest) -> Dict[str, Any]:
    """Execute ONLY selected actions via AtomicExecutionRunner and run Post-Run Re-Evaluation."""
    svc = get_organizer_session_service()
    res = await asyncio.to_thread(
        svc.execute_manifest,
        req.manifest_id,
        req.selected_action_ids,
        custom_targets=req.custom_targets,
    )
    if not res.get("ok") and res.get("executed_count", 0) == 0 and "error" in res:
        raise HTTPException(status_code=404, detail=res["error"])
    return res


@router.post("/rollback")
async def rollback_batch_endpoint(req: RollbackBatchRequest) -> Dict[str, Any]:
    """Perform SHA-256 verified LIFO rollback of a batch and downgrade workflow mode to MANUAL_REVIEW."""
    svc = get_organizer_session_service()
    res = await asyncio.to_thread(svc.rollback_batch, req.batch_id)
    if not res.get("ok") and "error" in res:
        raise HTTPException(status_code=404, detail=res["error"])
    return res


@router.get("/batches")
async def list_batches_endpoint(root_host_path: Optional[str] = None, limit: int = 20) -> Dict[str, Any]:
    """Return recent execution batches with full host paths and rollback availability."""
    svc = get_organizer_session_service()
    batches = svc.list_batches(root_host_path=root_host_path, limit=max(1, min(limit, 100)))
    return {"ok": True, "total": len(batches), "batches": batches}


@router.post("/pin")
async def set_pin_endpoint(req: PinPathRequest) -> Dict[str, Any]:
    """Pin or unpin a file/folder in the top directory so it is permanently untouched."""
    svc = get_organizer_session_service()
    return svc.set_pin(req.root_host_path, req.path, pinned=req.pinned)


@router.post("/logic-issues/ignore")
async def ignore_logic_issue_endpoint(req: IgnoreLogicIssueRequest) -> Dict[str, Any]:
    """Mark a KISS structure logic warning as intentional for this drive/root."""
    svc = get_organizer_session_service()
    return svc.ignore_logic_issue(req.root_host_path, req.issue_key)


@router.post("/concept/confirm")
async def confirm_concept_endpoint(req: ConfirmConceptRequest) -> Dict[str, Any]:
    """Record explicit user confirmation of the detected per-drive live sorting concept."""
    svc = get_organizer_session_service()
    return svc.confirm_concept(req.root_host_path, confirmed=req.confirmed)


@router.post("/mode")
async def set_workflow_mode_endpoint(req: WorkflowModeRequest) -> Dict[str, Any]:
    """Toggle between manual_review and auto_sort (enforces >= 1 accepted run gate)."""
    if req.mode not in {"manual_review", "auto_sort"}:
        raise HTTPException(status_code=400, detail="Ungültiger Modus. Erlaubt: manual_review, auto_sort")
    svc = get_organizer_session_service()
    res = svc.set_workflow_mode(req.root_host_path, req.mode)
    if not res.get("ok"):
        raise HTTPException(status_code=409, detail=res.get("error", "Auto-Sort ist gesperrt"))
    return res
