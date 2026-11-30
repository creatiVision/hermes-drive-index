"""
Hermes Agent plugin adapter and tool definitions.
Exposes strictly typed RPC tools wired directly to OrganizerSessionService and SyncMirrorService.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

import json
from typing import Any

from hermes_auto_organizer.application.use_cases.organizer_session import OrganizerSessionService
from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService


def _get_services() -> tuple[OrganizerSessionService, SyncMirrorService]:
    mirror = SyncMirrorService()
    organizer = OrganizerSessionService(sync_mirror_service=mirror)
    return organizer, mirror


def register_tools(registry: Any) -> None:
    """Register all KISS auto-organizer and sync-mirror tools with Hermes Agent."""

    @registry.tool(
        name="auto_organizer_evaluate_folder",
        description=(
            "Profile an existing folder tree, run the mandatory KISS Pre-Sort Logic Check "
            "(redundant siblings, Russian-doll chains, depth > 4, mixed axes, empty folders), "
            "and build a transparent ChangeManifest with full host paths."
        ),
        parameters={
            "type": "object",
            "properties": {
                "host_path": {"type": "string", "description": "Full host directory path to evaluate"},
                "apply_logic_fixes": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional KISS logic issue keys to include as cleanup fixes",
                    "default": [],
                },
            },
            "required": ["host_path"],
        },
    )
    async def evaluate_folder(host_path: str, apply_logic_fixes: list[str] | None = None) -> str:
        organizer, _ = _get_services()
        res = organizer.evaluate_folder(host_path, apply_logic_fixes=apply_logic_fixes)
        return json.dumps(res, ensure_ascii=False)

    @registry.tool(
        name="auto_organizer_execute_manifest",
        description=(
            "Execute ONLY explicitly approved action_ids from a previously evaluated ChangeManifest "
            "using AtomicExecutionRunner (SHA-256 verified, LIFO rollback, post-run evaluation)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "manifest_id": {"type": "string", "description": "Manifest ID returned by evaluate_folder"},
                "selected_action_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Explicitly approved action IDs to execute",
                },
            },
            "required": ["manifest_id", "selected_action_ids"],
        },
    )
    async def execute_manifest(manifest_id: str, selected_action_ids: list[str]) -> str:
        organizer, _ = _get_services()
        res = organizer.execute_manifest(manifest_id, selected_action_ids)
        return json.dumps(res, ensure_ascii=False)

    @registry.tool(
        name="auto_organizer_rollback_batch",
        description="Revert an executed batch in LIFO order with SHA-256 verification.",
        parameters={
            "type": "object",
            "properties": {
                "batch_id": {"type": "string", "description": "Batch UUID to roll back"},
            },
            "required": ["batch_id"],
        },
    )
    async def rollback_batch(batch_id: str) -> str:
        organizer, _ = _get_services()
        res = organizer.rollback_batch(batch_id)
        return json.dumps(res, ensure_ascii=False)

    @registry.tool(
        name="auto_organizer_verify_mirror",
        description="Run a 3-way Google Drive Mirror integrity check (or list all mirror mappings & Syncthing overlaps).",
        parameters={
            "type": "object",
            "properties": {
                "mapping_id": {
                    "type": "string",
                    "description": "Optional mirror mapping ID or name; omit to list all mappings & Syncthing status",
                },
            },
        },
    )
    async def verify_mirror(mapping_id: str | None = None) -> str:
        _, mirror = _get_services()
        if mapping_id:
            return json.dumps(mirror.verify_and_plan(mapping_id), ensure_ascii=False)
        return json.dumps(
            {
                "ok": True,
                "mappings": mirror.list_mappings(),
                "syncthing": mirror.get_syncthing_overview(),
            },
            ensure_ascii=False,
        )


def register(ctx: Any) -> None:
    """Plugin entry point recognized by Hermes Agent."""
    if hasattr(ctx, "tools"):
        register_tools(ctx.tools)
