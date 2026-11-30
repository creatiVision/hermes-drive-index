"""
Dedicated Sync & Mirror Service (Google Drive Mirror Active + Syncthing LAN Read-Only).

Completely independent of the File Organizer workflow/taxonomy gating.
Persists mirror mappings and 3-way sync state in local SQLite (so it works
reliably even when PostgreSQL is offline), computes real 3-way diffs against
local files + Drive index/API, detects Syncthing/GDrive overlaps, and exposes
the SyncGuard hook for Organizer change manifests.

Zero fake/mock items in production.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
from typing import Any, Callable, Sequence
from uuid import uuid4

from hermes_auto_organizer.domain.policies import DiskCleaningPolicy
from hermes_auto_organizer.infrastructure.storage.docker_mounts import docker_mount_service
from hermes_auto_organizer.infrastructure.storage.lan_mesh_scanner import LanMeshScanner
from hermes_drive_index.core.local_scanner import scan_local_directory
from hermes_drive_index.core.models import DriveFile
from hermes_drive_index.core.sync import (
    SyncItem,
    SyncMapping,
    SyncPlan,
    apply_selective_sync,
    plan_selective_sync,
)
from hermes_drive_index.core.sync_state import FileSyncRecord, init_sync_db

logger = logging.getLogger("hermes_auto_organizer.use_cases.sync_mirror")


def _default_state_dir() -> Path:
    base = Path(os.getenv("HERMES_MIRROR_STATE_DIR", str(Path.home() / ".hermes" / "drive_index")))
    base.mkdir(parents=True, exist_ok=True)
    return base


class SyncMirrorService:
    """Manages GDrive Mirror mappings, 3-way integrity verification, and Syncthing overlap monitoring."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        drive_index_db_path: Path | str | None = None,
        syncthing_scanner: LanMeshScanner | None = None,
        drive_files_provider: Callable[[str], Sequence[DriveFile]] | None = None,
        drive_service_factory: Callable[[], tuple[Any, str, str]] | None = None,
    ) -> None:
        self._db_path = Path(db_path) if db_path else _default_state_dir() / "mirror_sync.db"
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._drive_index_db_path = (
            Path(drive_index_db_path)
            if drive_index_db_path
            else Path.home() / ".hermes" / "drive_index" / "personal_files" / "index.db"
        )
        self._syncthing_scanner = syncthing_scanner or LanMeshScanner()
        self._drive_files_provider = drive_files_provider
        self._drive_service_factory = drive_service_factory
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = init_sync_db(self._db_path)
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        con = self._connect()
        try:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS mirror_mappings (
                    id TEXT PRIMARY KEY,
                    name TEXT UNIQUE NOT NULL,
                    local_host_path TEXT NOT NULL,
                    drive_folder_path TEXT NOT NULL,
                    drive_folder_id TEXT,
                    direction TEXT NOT NULL DEFAULT 'bidirectional',
                    include_patterns TEXT NOT NULL DEFAULT '[]',
                    exclude_patterns TEXT NOT NULL DEFAULT '[]',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    deletion_guard INTEGER NOT NULL DEFAULT 1,
                    last_sync_at TEXT,
                    last_verify_at TEXT,
                    last_health TEXT DEFAULT 'unknown',
                    updated_at TEXT NOT NULL
                );
                """
            )
            con.commit()
        finally:
            con.close()

    def _to_host_path(self, raw_path: str) -> str:
        translated = docker_mount_service.translate_to_host_path(raw_path)
        return translated or raw_path

    def _to_active_path(self, host_path: str) -> Path:
        if docker_mount_service.is_in_container():
            cpath = docker_mount_service.translate_to_container_path(host_path)
            if cpath:
                return Path(cpath)
        return Path(host_path)

    def _row_to_mapping_dict(self, row: sqlite3.Row, syncthing_folders: Sequence[dict[str, Any]]) -> dict[str, Any]:
        host_path = self._to_host_path(row["local_host_path"])
        mount_res = docker_mount_service.validate_destination_path(host_path)
        overlaps = self._find_syncthing_overlaps(host_path, syncthing_folders)
        return {
            "id": row["id"],
            "name": row["name"],
            "local_path": host_path,
            "local_host_path": host_path,
            "drive_folder_path": row["drive_folder_path"],
            "drive_folder_id": row["drive_folder_id"],
            "direction": row["direction"],
            "include_patterns": json.loads(row["include_patterns"] or "[]"),
            "exclude_patterns": json.loads(row["exclude_patterns"] or "[]"),
            "is_active": bool(row["is_active"]),
            "deletion_guard": bool(row["deletion_guard"]),
            "last_sync_at": row["last_sync_at"],
            "last_verify_at": row["last_verify_at"],
            "last_health": row["last_health"] or "unknown",
            "syncthing_overlaps": overlaps,
            "has_syncthing_overlap": bool(overlaps),
            "mount_check": {
                "valid": mount_res.get("valid", False),
                "in_container": docker_mount_service.is_in_container(),
                "matched_mount": (mount_res.get("mount") or {}).get("label"),
                "read_only": not mount_res.get("is_writable", True),
                "warning": None if mount_res.get("valid") else mount_res.get("message"),
            },
        }

    @staticmethod
    def _paths_overlap(path_a: str, path_b: str) -> bool:
        a = DiskCleaningPolicy.normalize_path(path_a)
        b = DiskCleaningPolicy.normalize_path(path_b)
        if not a or not b:
            return False
        return (
            a == b
            or DiskCleaningPolicy.is_path_inside(a, b)
            or DiskCleaningPolicy.is_path_inside(b, a)
        )

    def _find_syncthing_overlaps(
        self,
        host_path: str,
        syncthing_folders: Sequence[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        matches: list[dict[str, Any]] = []
        for sf in syncthing_folders:
            st_path = sf.get("path", "")
            if st_path and self._paths_overlap(host_path, st_path):
                matches.append(
                    {
                        "folder_id": sf.get("id", ""),
                        "label": sf.get("label", ""),
                        "path": st_path,
                        "peers": list(sf.get("peers", [])),
                        "warning_de": (
                            f"Ordner überschneidet sich mit Syncthing '{sf.get('label', st_path)}' "
                            f"(Peers: {', '.join(sf.get('peers', []))}). "
                            "GDrive-Sync nur auf EINEM Master-Host ausführen, um Doppel-Sync zu vermeiden."
                        ),
                    }
                )
        return matches

    def list_mappings(self) -> list[dict[str, Any]]:
        syncthing_folders = self._syncthing_scanner.get_syncthing_folders()
        con = self._connect()
        try:
            rows = con.execute("SELECT * FROM mirror_mappings ORDER BY name ASC;").fetchall()
            return [self._row_to_mapping_dict(r, syncthing_folders) for r in rows]
        finally:
            con.close()

    def get_mapping(self, mapping_id_or_name: str) -> dict[str, Any] | None:
        syncthing_folders = self._syncthing_scanner.get_syncthing_folders()
        con = self._connect()
        try:
            row = con.execute(
                "SELECT * FROM mirror_mappings WHERE id = ? OR name = ?;",
                (mapping_id_or_name, mapping_id_or_name),
            ).fetchone()
            return self._row_to_mapping_dict(row, syncthing_folders) if row else None
        finally:
            con.close()

    def upsert_mapping(
        self,
        *,
        name: str,
        local_path: str,
        drive_folder_path: str,
        direction: str = "bidirectional",
        drive_folder_id: str | None = None,
        include_patterns: Sequence[str] = (),
        exclude_patterns: Sequence[str] = (),
        is_active: bool = True,
        deletion_guard: bool = True,
        mapping_id: str | None = None,
    ) -> dict[str, Any]:
        clean_name = name.strip()
        clean_local = self._to_host_path(local_path.strip())
        clean_drive = drive_folder_path.strip()
        if not clean_name or not clean_local or not clean_drive:
            raise ValueError("Name, lokaler Host-Pfad und Google-Drive-Pfad sind Pflichtfelder.")

        valid_dir = direction if direction in {"bidirectional", "push", "pull"} else "bidirectional"
        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            existing = con.execute(
                "SELECT id FROM mirror_mappings WHERE id = ? OR name = ?;",
                (mapping_id or "", clean_name),
            ).fetchone()
            mid = existing["id"] if existing else (mapping_id or str(uuid4()))
            con.execute(
                """
                INSERT INTO mirror_mappings (
                    id, name, local_host_path, drive_folder_path, drive_folder_id,
                    direction, include_patterns, exclude_patterns, is_active,
                    deletion_guard, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    local_host_path = excluded.local_host_path,
                    drive_folder_path = excluded.drive_folder_path,
                    drive_folder_id = excluded.drive_folder_id,
                    direction = excluded.direction,
                    include_patterns = excluded.include_patterns,
                    exclude_patterns = excluded.exclude_patterns,
                    is_active = excluded.is_active,
                    deletion_guard = excluded.deletion_guard,
                    updated_at = excluded.updated_at;
                """,
                (
                    mid,
                    clean_name,
                    clean_local,
                    clean_drive,
                    drive_folder_id,
                    valid_dir,
                    json.dumps(list(include_patterns)),
                    json.dumps(list(exclude_patterns)),
                    1 if is_active else 0,
                    1 if deletion_guard else 0,
                    now,
                ),
            )
            con.commit()
        finally:
            con.close()
        res = self.get_mapping(mid)
        assert res is not None
        return res

    def toggle_mapping(self, mapping_id_or_name: str, is_active: bool) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            cur = con.execute(
                "UPDATE mirror_mappings SET is_active = ?, updated_at = ? WHERE id = ? OR name = ?;",
                (1 if is_active else 0, now, mapping_id_or_name, mapping_id_or_name),
            )
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()

    def delete_mapping(self, mapping_id_or_name: str) -> bool:
        con = self._connect()
        try:
            cur = con.execute(
                "DELETE FROM mirror_mappings WHERE id = ? OR name = ?;",
                (mapping_id_or_name, mapping_id_or_name),
            )
            con.commit()
            return cur.rowcount > 0
        finally:
            con.close()

    def get_syncthing_overview(self) -> dict[str, Any]:
        """Return read-only Syncthing LAN folders/peers enriched with GDrive overlap warnings."""
        folders = self._syncthing_scanner.get_syncthing_folders()
        devices = self._syncthing_scanner.get_devices()
        mappings = self.list_mappings()

        enriched_folders: list[dict[str, Any]] = []
        overlap_count = 0
        for sf in folders:
            st_path = sf.get("path", "")
            overlapping_mirrors = [
                m["name"]
                for m in mappings
                if m.get("is_active") and st_path and self._paths_overlap(st_path, m["local_host_path"])
            ]
            if overlapping_mirrors:
                overlap_count += 1
            enriched_folders.append(
                {
                    **sf,
                    "overlapping_gdrive_mirrors": overlapping_mirrors,
                    "has_gdrive_overlap": bool(overlapping_mirrors),
                }
            )

        return {
            "ok": True,
            "mode": "read_only_monitor",
            "devices": devices,
            "folders": enriched_folders,
            "total_folders": len(enriched_folders),
            "overlap_warnings_count": overlap_count,
        }

    def get_sync_badges_for_path(self, host_path: str) -> list[str]:
        """SyncGuard hook: returns UI warning badges if a path is inside a GDrive mirror or Syncthing folder."""
        badges: list[str] = []
        for m in self.list_mappings():
            if m.get("is_active") and self._paths_overlap(host_path, m["local_host_path"]):
                badges.append(f"☁️ GDrive-Mirror: {m['name']}")

        for sf in self._syncthing_scanner.get_syncthing_folders():
            st_path = sf.get("path", "")
            if st_path and self._paths_overlap(host_path, st_path):
                peers = [p for p in sf.get("peers", []) if p.lower() != "laptop"]
                peer_label = ", ".join(peers[:2]) if peers else "LAN"
                badges.append(f"🔄 Syncthing: {peer_label}")

        return badges

    def _load_sync_records(self, mapping_name: str) -> dict[str, FileSyncRecord]:
        con = self._connect()
        try:
            rows = con.execute(
                "SELECT * FROM sync_records WHERE mapping_name = ?;",
                (mapping_name,),
            ).fetchall()
            out: dict[str, FileSyncRecord] = {}
            for row in rows:
                out[row["relative_path"]] = FileSyncRecord(
                    mapping_name=row["mapping_name"],
                    relative_path=row["relative_path"],
                    local_mtime=row["local_mtime"],
                    local_sha256=row["local_sha256"],
                    local_size=row["local_size"] or 0,
                    cloud_file_id=row["cloud_file_id"],
                    cloud_mtime=row["cloud_mtime"],
                    cloud_md5=row["cloud_md5"],
                    cloud_size=row["cloud_size"] or 0,
                    sync_status=row["sync_status"],
                    last_synced_at=row["last_synced_at"],
                )
            return out
        finally:
            con.close()

    def _load_drive_files(self, drive_folder_path: str) -> tuple[list[DriveFile] | None, str]:
        """Load Drive files from injected provider or local SQLite Drive index. Never invents fake items."""
        if self._drive_files_provider is not None:
            return list(self._drive_files_provider(drive_folder_path)), "provider"

        if self._drive_index_db_path.exists():
            con = sqlite3.connect(str(self._drive_index_db_path))
            con.row_factory = sqlite3.Row
            try:
                rows = con.execute(
                    """
                    SELECT file_id, name, mime_type, path, size, modified_time, md5_checksum, web_view_link
                    FROM files
                    WHERE status != 'deleted';
                    """
                ).fetchall()
                files = [
                    DriveFile(
                        id=r["file_id"],
                        name=r["name"],
                        mime_type=r["mime_type"] or "",
                        path=r["path"] or "",
                        size=int(r["size"] or 0),
                        modified_time=r["modified_time"],
                        md5_checksum=r["md5_checksum"],
                        web_view_link=r["web_view_link"],
                    )
                    for r in rows
                ]
                return files, "sqlite_drive_index"
            except sqlite3.Error as exc:
                logger.warning("Failed reading local Drive index DB %s: %s", self._drive_index_db_path, exc)
            finally:
                con.close()

        return None, "disconnected"

    def verify_and_plan(self, mapping_id_or_name: str) -> dict[str, Any]:
        """Run a real 3-way integrity verification and produce a full-host-path SyncPlan."""
        mapping_dict = self.get_mapping(mapping_id_or_name)
        if not mapping_dict:
            return {"ok": False, "error": f"Mirror-Mapping '{mapping_id_or_name}' nicht gefunden."}

        host_root = mapping_dict["local_host_path"]
        active_root = self._to_active_path(host_root)

        if not active_root.exists() or not active_root.is_dir():
            return {
                "ok": False,
                "mapping_id": mapping_dict["id"],
                "mapping_name": mapping_dict["name"],
                "local_host_path": host_root,
                "drive_connected": False,
                "error": f"Lokaler Ordner existiert nicht oder ist nicht erreichbar: {host_root}",
            }

        try:
            local_files = scan_local_directory(active_root, recursive=True, compute_hashes=True)
        except OSError as exc:
            logger.warning("Failed to read local filesystem for mirror verify %s: %s", active_root, exc)
            return {
                "ok": False,
                "mapping_id": mapping_dict["id"],
                "local_host_path": host_root,
                "error": f"Dateisystem-Lesefehler: {exc}",
            }

        drive_files, source_kind = self._load_drive_files(mapping_dict["drive_folder_path"])
        if drive_files is None:
            return {
                "ok": True,
                "drive_connected": False,
                "source": "disconnected",
                "mapping_id": mapping_dict["id"],
                "mapping_name": mapping_dict["name"],
                "direction": mapping_dict["direction"],
                "local_root": host_root,
                "drive_root": mapping_dict["drive_folder_path"],
                "local_files_scanned": len(local_files),
                "deletion_guard": mapping_dict["deletion_guard"],
                "health": "disconnected",
                "message_de": (
                    "Google Drive Index/API ist aktuell nicht verbunden — keine erfundenen Demo-Daten. "
                    "Bitte zuerst 'hermes-drive-index build' ausführen oder OAuth verbinden."
                ),
                "summary": {
                    "to_upload": 0,
                    "to_download": 0,
                    "in_sync": 0,
                    "conflicts": 0,
                    "local_deleted": 0,
                    "remote_deleted": 0,
                    "integrity_mismatches": 0,
                    "total_items": 0,
                },
                "items": [],
            }

        sync_mapping = SyncMapping(
            name=mapping_dict["name"],
            local_path=active_root,
            drive_folder_path=mapping_dict["drive_folder_path"],
            drive_folder_id=mapping_dict.get("drive_folder_id"),
            direction=mapping_dict["direction"],
            include_patterns=tuple(mapping_dict.get("include_patterns") or ()),
            exclude_patterns=tuple(mapping_dict.get("exclude_patterns") or ()),
        )
        records = self._load_sync_records(mapping_dict["name"])
        plan = plan_selective_sync(sync_mapping, local_files, drive_files, sync_records=records)

        if plan.conflicts or plan.integrity_mismatches:
            health = "conflict"
        elif plan.to_upload or plan.to_download or plan.local_deleted or plan.remote_deleted:
            health = "drift"
        else:
            health = "in_sync"

        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            con.execute(
                "UPDATE mirror_mappings SET last_verify_at = ?, last_health = ? WHERE id = ?;",
                (now, health, mapping_dict["id"]),
            )
            con.commit()
        finally:
            con.close()

        items_out: list[dict[str, Any]] = []
        for item in plan.items:
            full_host = str(Path(host_root) / item.relative_path)
            loc_info = item.local_file or {}
            drv_info = item.drive_file or {}
            items_out.append(
                {
                    "relative_path": item.relative_path,
                    "local_host_path": full_host,
                    "drive_path": drv_info.get("path") or f"{mapping_dict['drive_folder_path'].rstrip('/')}/{item.relative_path}",
                    "action": item.action,
                    "reason": item.reason,
                    "local_size": loc_info.get("size"),
                    "drive_size": drv_info.get("size"),
                    "local_md5": loc_info.get("md5_checksum"),
                    "drive_md5": drv_info.get("md5_checksum"),
                    "local_mtime": loc_info.get("modified_time"),
                    "drive_mtime": drv_info.get("modified_time"),
                    "drive_file_id": drv_info.get("id"),
                }
            )

        return {
            "ok": True,
            "drive_connected": True,
            "source": source_kind,
            "mapping_id": mapping_dict["id"],
            "mapping_name": mapping_dict["name"],
            "direction": mapping_dict["direction"],
            "local_root": host_root,
            "drive_root": mapping_dict["drive_folder_path"],
            "deletion_guard": mapping_dict["deletion_guard"],
            "has_syncthing_overlap": mapping_dict["has_syncthing_overlap"],
            "syncthing_overlaps": mapping_dict["syncthing_overlaps"],
            "health": health,
            "verified_at": now,
            "summary": {
                "to_upload": len(plan.to_upload),
                "to_download": len(plan.to_download),
                "in_sync": len(plan.in_sync),
                "conflicts": len(plan.conflicts),
                "local_deleted": len(plan.local_deleted),
                "remote_deleted": len(plan.remote_deleted),
                "integrity_mismatches": len(plan.integrity_mismatches),
                "total_items": len(items_out),
            },
            "items": items_out,
        }

    def execute_sync(
        self,
        mapping_id_or_name: str,
        *,
        approved_relative_paths: Sequence[str] | None = None,
        conflict_resolutions: dict[str, str] | None = None,
        allow_deletions: bool = False,
    ) -> dict[str, Any]:
        """Execute verified sync actions against Google Drive API (never fakes success when disconnected)."""
        mapping_dict = self.get_mapping(mapping_id_or_name)
        if not mapping_dict:
            return {"ok": False, "error": f"Mirror-Mapping '{mapping_id_or_name}' nicht gefunden."}

        if self._drive_service_factory is None:
            return {
                "ok": False,
                "drive_connected": False,
                "mapping_id": mapping_dict["id"],
                "error": (
                    "Google Drive API-Client nicht initialisiert — kein echter Upload/Download möglich. "
                    "Bitte OAuth-Credentials konfigurieren."
                ),
            }

        service, root_id, root_name = self._drive_service_factory()
        host_root = mapping_dict["local_host_path"]
        active_root = self._to_active_path(host_root)
        local_files = scan_local_directory(active_root, recursive=True, compute_hashes=True)
        drive_files, _ = self._load_drive_files(mapping_dict["drive_folder_path"])
        if drive_files is None:
            return {"ok": False, "drive_connected": False, "error": "Drive-Dateiliste nicht verfügbar."}

        sync_mapping = SyncMapping(
            name=mapping_dict["name"],
            local_path=active_root,
            drive_folder_path=mapping_dict["drive_folder_path"],
            drive_folder_id=mapping_dict.get("drive_folder_id"),
            direction=mapping_dict["direction"],
            include_patterns=tuple(mapping_dict.get("include_patterns") or ()),
            exclude_patterns=tuple(mapping_dict.get("exclude_patterns") or ()),
        )
        records = self._load_sync_records(mapping_dict["name"])
        full_plan = plan_selective_sync(sync_mapping, local_files, drive_files, sync_records=records)

        # Apply user conflict resolutions ("keep_local" | "keep_remote" | "rename_both")
        resolutions = conflict_resolutions or {}
        approved_set = set(approved_relative_paths) if approved_relative_paths is not None else None

        filtered_plan = SyncPlan(
            mapping_name=full_plan.mapping_name,
            local_root=full_plan.local_root,
            drive_root=full_plan.drive_root,
            direction=full_plan.direction,
        )

        def _allowed(rel: str) -> bool:
            return approved_set is None or rel in approved_set

        for item in full_plan.to_upload:
            if _allowed(item.relative_path):
                filtered_plan.to_upload.append(item)
        for item in full_plan.to_download:
            if _allowed(item.relative_path):
                filtered_plan.to_download.append(item)
        for item in full_plan.conflicts:
            strategy = resolutions.get(item.relative_path)
            if strategy == "keep_local":
                filtered_plan.to_upload.append(
                    SyncItem(item.relative_path, "upload", item.local_file, item.drive_file, "Konflikt: Lokal behalten")
                )
            elif strategy == "keep_remote":
                filtered_plan.to_download.append(
                    SyncItem(item.relative_path, "download", item.local_file, item.drive_file, "Konflikt: Cloud behalten")
                )
            elif strategy == "rename_both":
                # Keep local as conflict copy and download remote cleanly
                local_file = active_root / Path(item.relative_path)
                if local_file.exists():
                    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
                    backup = local_file.with_name(f"{local_file.stem}_local_conflict_{ts}{local_file.suffix}")
                    backup.write_bytes(local_file.read_bytes())
                filtered_plan.to_download.append(
                    SyncItem(item.relative_path, "download", item.local_file, item.drive_file, "Konflikt: Beide behalten")
                )
            else:
                filtered_plan.conflicts.append(item)

        if allow_deletions and not mapping_dict["deletion_guard"]:
            filtered_plan.local_deleted = [i for i in full_plan.local_deleted if _allowed(i.relative_path)]
            filtered_plan.remote_deleted = [i for i in full_plan.remote_deleted if _allowed(i.relative_path)]

        con = self._connect()
        try:
            result = apply_selective_sync(
                service,
                root_id,
                root_name,
                sync_mapping,
                filtered_plan,
                dry_run=False,
                allow_deletions=allow_deletions and not mapping_dict["deletion_guard"],
                sync_con=con,
            )
            now = datetime.now(timezone.utc).isoformat()
            con.execute(
                "UPDATE mirror_mappings SET last_sync_at = ?, last_health = ? WHERE id = ?;",
                (now, "in_sync" if result.get("success") else "drift", mapping_dict["id"]),
            )
            con.commit()
            return {"ok": bool(result.get("success")), "mapping_id": mapping_dict["id"], "synced_at": now, **result}
        finally:
            con.close()

    def get_sync_history(self, mapping_name: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        con = self._connect()
        try:
            if mapping_name:
                rows = con.execute(
                    "SELECT * FROM sync_history WHERE mapping_name = ? ORDER BY id DESC LIMIT ?;",
                    (mapping_name, limit),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM sync_history ORDER BY id DESC LIMIT ?;",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            con.close()
