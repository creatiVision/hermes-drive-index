"""Selective sync and 3-way mirror integrity engine between local folders and Google Drive.

Allows users to configure specific local folders to synchronize with specific
Google Drive paths, while leaving all other local and remote folders untouched.
Supports 3-way diffing (local <-> last sync snapshot <-> Google Drive),
duplicate-free Drive updates, and a strict Deletion-Guard.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import fnmatch
import os
from pathlib import Path
import sqlite3
from typing import Any, Mapping, Sequence

from .crawler import download_or_export
from .local_scanner import LocalFile, safe_trash
from .models import DriveFile
from .organize import ensure_folder_path
from .sync_state import FileSyncRecord, record_sync_success, remove_sync_record


@dataclass
class SyncMapping:
    """Configured selective sync mapping between a local directory and a Drive path."""

    name: str
    local_path: Path
    drive_folder_path: str
    drive_folder_id: str | None = None
    direction: str = "bidirectional"  # "bidirectional", "push", "pull"
    include_patterns: tuple[str, ...] = ()
    exclude_patterns: tuple[str, ...] = ()


@dataclass
class SyncItem:
    relative_path: str
    action: str  # "upload", "download", "conflict", "in_sync", "local_deleted", "remote_deleted", "integrity_mismatch", "skip"
    local_file: dict | None = None
    drive_file: dict | None = None
    reason: str = ""


@dataclass
class SyncPlan:
    mapping_name: str
    local_root: str
    drive_root: str
    direction: str
    items: list[SyncItem] = field(default_factory=list)
    to_upload: list[SyncItem] = field(default_factory=list)
    to_download: list[SyncItem] = field(default_factory=list)
    conflicts: list[SyncItem] = field(default_factory=list)
    in_sync: list[SyncItem] = field(default_factory=list)
    local_deleted: list[SyncItem] = field(default_factory=list)
    remote_deleted: list[SyncItem] = field(default_factory=list)
    integrity_mismatches: list[SyncItem] = field(default_factory=list)


def file_matches_filters(
    rel_path: str,
    include_patterns: Sequence[str] = (),
    exclude_patterns: Sequence[str] = (),
) -> bool:
    """Check if relative path matches include/exclude glob filters."""
    if exclude_patterns:
        for pat in exclude_patterns:
            if fnmatch.fnmatch(rel_path, pat):
                return False
    if include_patterns:
        return any(fnmatch.fnmatch(rel_path, pat) for pat in include_patterns)
    return True


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _drive_dict(drv: DriveFile) -> dict[str, Any]:
    return {
        "id": drv.id,
        "name": drv.name,
        "path": drv.path,
        "size": drv.size,
        "mime_type": drv.mime_type,
        "modified_time": drv.modified_time,
        "md5_checksum": drv.md5_checksum,
    }


def plan_selective_sync(
    mapping: SyncMapping,
    local_files: Sequence[LocalFile],
    drive_files: Sequence[DriveFile],
    sync_records: Mapping[str, FileSyncRecord] | None = None,
) -> SyncPlan:
    """Compare local directory, optional last-synced snapshot, and Drive folder."""
    plan = SyncPlan(
        mapping_name=mapping.name,
        local_root=str(mapping.local_path),
        drive_root=mapping.drive_folder_path,
        direction=mapping.direction,
    )
    records = sync_records or {}

    local_str = str(mapping.local_path)
    local_prefix = local_str if local_str.endswith(os.sep) else local_str + os.sep

    local_by_rel: dict[str, LocalFile] = {}
    for lf in local_files:
        if lf.is_dir:
            continue
        rel = lf.relative_path or (
            lf.path[len(local_prefix):]
            if lf.path.startswith(local_prefix)
            else os.path.relpath(lf.path, local_str)
        )
        if file_matches_filters(rel, mapping.include_patterns, mapping.exclude_patterns):
            local_by_rel[rel] = lf

    drive_by_rel: dict[str, DriveFile] = {}
    prefix = mapping.drive_folder_path.strip("/")
    prefix_slash = (prefix + "/") if prefix else ""
    prefix_len = len(prefix_slash)
    for df in drive_files:
        df_path = df.path.strip("/")
        if prefix and df_path == prefix:
            continue
        if not prefix:
            rel = df_path
        elif df_path.startswith(prefix_slash):
            rel = df_path[prefix_len:]
        else:
            continue
        if rel and file_matches_filters(rel, mapping.include_patterns, mapping.exclude_patterns):
            drive_by_rel[rel] = df

    all_rel_paths = sorted(set(local_by_rel.keys()) | set(drive_by_rel.keys()))

    for rel in all_rel_paths:
        loc = local_by_rel.get(rel)
        drv = drive_by_rel.get(rel)
        prev = records.get(rel)

        # Case 1: File exists only locally
        if loc and not drv:
            loc_dict = loc.to_dict()
            # 3-way deletion check: previously synced, now gone on Drive, local unchanged
            local_unchanged = bool(
                prev
                and prev.sync_status == "in_sync"
                and (
                    (prev.local_sha256 and loc.sha256_checksum and prev.local_sha256 == loc.sha256_checksum)
                    or (prev.local_mtime and loc.modified_time and prev.local_mtime == loc.modified_time and prev.local_size == loc.size)
                )
            )
            if local_unchanged:
                item = SyncItem(
                    relative_path=rel,
                    action="remote_deleted",
                    local_file=loc_dict,
                    reason="Datei war synchronisiert und wurde auf Google Drive entfernt (Deletion-Guard schützt lokale Kopie).",
                )
                plan.remote_deleted.append(item)
            elif mapping.direction in {"bidirectional", "push"}:
                item = SyncItem(
                    relative_path=rel,
                    action="upload",
                    local_file=loc_dict,
                    reason="Datei existiert nur lokal; Upload zu Google Drive geplant.",
                )
                plan.to_upload.append(item)
            else:
                item = SyncItem(
                    relative_path=rel,
                    action="skip",
                    local_file=loc_dict,
                    reason="Pull-only Modus: rein lokale Datei wird nicht hochgeladen.",
                )
            plan.items.append(item)

        # Case 2: File exists only on Drive
        elif drv and not loc:
            drv_dict = _drive_dict(drv)
            remote_unchanged = bool(
                prev
                and prev.sync_status == "in_sync"
                and (
                    (prev.cloud_md5 and drv.md5_checksum and prev.cloud_md5.lower() == drv.md5_checksum.lower())
                    or (prev.cloud_mtime and drv.modified_time and prev.cloud_mtime == drv.modified_time and prev.cloud_size == drv.size)
                )
            )
            if remote_unchanged:
                item = SyncItem(
                    relative_path=rel,
                    action="local_deleted",
                    drive_file=drv_dict,
                    reason="Datei war synchronisiert und wurde lokal entfernt (Deletion-Guard schützt Google-Drive-Kopie).",
                )
                plan.local_deleted.append(item)
            elif mapping.direction in {"bidirectional", "pull"}:
                item = SyncItem(
                    relative_path=rel,
                    action="download",
                    drive_file=drv_dict,
                    reason="Datei existiert nur auf Google Drive; Download ins lokale Verzeichnis geplant.",
                )
                plan.to_download.append(item)
            else:
                item = SyncItem(
                    relative_path=rel,
                    action="skip",
                    drive_file=drv_dict,
                    reason="Push-only Modus: rein entfernte Datei wird nicht heruntergeladen.",
                )
            plan.items.append(item)

        # Case 3: File exists both locally and on Drive
        elif loc and drv:
            loc_dict = loc.to_dict()
            drv_dict = _drive_dict(drv)
            both_have_md5 = bool(loc.md5_checksum and drv.md5_checksum)
            checksum_match = bool(both_have_md5 and loc.md5_checksum.lower() == drv.md5_checksum.lower())
            size_match = loc.size == drv.size

            if checksum_match or (not both_have_md5 and loc.md5_checksum is None and size_match):
                item = SyncItem(
                    relative_path=rel,
                    action="in_sync",
                    local_file=loc_dict,
                    drive_file=drv_dict,
                    reason="Hash/Größe identisch — synchron.",
                )
                plan.in_sync.append(item)
            else:
                loc_mtime = _parse_iso(loc.modified_time)
                drv_mtime = _parse_iso(drv.modified_time)
                timestamps_equal = bool(
                    loc_mtime and drv_mtime and abs((loc_mtime - drv_mtime).total_seconds()) <= 2.0
                )

                # Both sides changed since last snapshot? -> true 3-way conflict
                both_changed_since_sync = bool(
                    prev
                    and prev.sync_status == "in_sync"
                    and prev.local_mtime
                    and prev.cloud_mtime
                    and loc.modified_time
                    and drv.modified_time
                    and loc.modified_time != prev.local_mtime
                    and drv.modified_time != prev.cloud_mtime
                )

                if both_have_md5 and size_match and timestamps_equal:
                    item = SyncItem(
                        relative_path=rel,
                        action="integrity_mismatch",
                        local_file=loc_dict,
                        drive_file=drv_dict,
                        reason="Integritäts-Abweichung: Gleiche Größe & Zeitstempel, aber unterschiedliche MD5-Checksumme!",
                    )
                    plan.integrity_mismatches.append(item)
                    plan.conflicts.append(item)
                elif both_changed_since_sync:
                    item = SyncItem(
                        relative_path=rel,
                        action="conflict",
                        local_file=loc_dict,
                        drive_file=drv_dict,
                        reason="3-Wege-Konflikt: Sowohl lokal als auch auf Google Drive seit letztem Sync geändert.",
                    )
                    plan.conflicts.append(item)
                elif loc_mtime and drv_mtime:
                    if loc_mtime > drv_mtime:
                        action = "upload" if mapping.direction in {"bidirectional", "push"} else "conflict"
                        reason = "Lokale Datei ist neuer als Google-Drive-Version."
                    elif drv_mtime > loc_mtime:
                        action = "download" if mapping.direction in {"bidirectional", "pull"} else "conflict"
                        reason = "Google-Drive-Version ist neuer als lokale Datei."
                    else:
                        action = "conflict"
                        reason = "Unterschiedliche Größe/Checksumme bei gleichem Zeitstempel."
                    item = SyncItem(
                        relative_path=rel,
                        action=action,
                        local_file=loc_dict,
                        drive_file=drv_dict,
                        reason=reason,
                    )
                    if action == "upload":
                        plan.to_upload.append(item)
                    elif action == "download":
                        plan.to_download.append(item)
                    else:
                        plan.conflicts.append(item)
                else:
                    item = SyncItem(
                        relative_path=rel,
                        action="conflict",
                        local_file=loc_dict,
                        drive_file=drv_dict,
                        reason="Unterschiedliche Größe/Checksumme ohne auflösbaren Zeitstempel.",
                    )
                    plan.conflicts.append(item)
            plan.items.append(item)

    return plan


def apply_selective_sync(
    service: Any,
    root_id: str,
    root_name: str,
    mapping: SyncMapping,
    plan: SyncPlan,
    *,
    dry_run: bool = True,
    allow_deletions: bool = False,
    sync_con: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Execute planned uploads/downloads between local and Drive folders.

    Safety guarantees:
    - Existing Drive files are updated in-place via files().update() (no cloud duplicates).
    - Deletion-Guard: local_deleted / remote_deleted items are NEVER deleted unless
      allow_deletions=True; even then, local deletes use safe_trash() and Drive uses trashed=True.
    """
    if dry_run:
        return {
            "dry_run": True,
            "mapping": mapping.name,
            "uploads_planned": len(plan.to_upload),
            "downloads_planned": len(plan.to_download),
            "conflicts": len(plan.conflicts),
            "in_sync": len(plan.in_sync),
            "local_deleted": len(plan.local_deleted),
            "remote_deleted": len(plan.remote_deleted),
            "integrity_mismatches": len(plan.integrity_mismatches),
            "deletion_guard_active": not allow_deletions,
            "summary": (
                f"Dry-run: {len(plan.to_upload)} Upload(s), {len(plan.to_download)} Download(s), "
                f"{len(plan.conflicts)} Konflikt(e), {len(plan.local_deleted) + len(plan.remote_deleted)} Lösch-Hinweise."
            ),
        }

    try:
        from googleapiclient.http import MediaFileUpload  # type: ignore
    except ImportError:
        MediaFileUpload = None  # Allows mocked service injection in hermetic unit tests

    uploaded_count = 0
    updated_count = 0
    downloaded_count = 0
    trashed_local_count = 0
    trashed_remote_count = 0
    errors: list[dict[str, Any]] = []

    # 1. Process uploads (update existing fileId in-place to avoid duplicates!)
    for item in plan.to_upload:
        try:
            rel = Path(item.relative_path)
            local_file_path = mapping.local_path / rel
            media = MediaFileUpload(str(local_file_path), resumable=True) if MediaFileUpload else str(local_file_path)

            existing_id = (item.drive_file or {}).get("id")
            if existing_id:
                res = (
                    service.files()
                    .update(
                        fileId=existing_id,
                        media_body=media,
                        fields="id,md5Checksum,modifiedTime,size",
                        supportsAllDrives=True,
                    )
                    .execute()
                )
                updated_count += 1
            else:
                target_drive_folder = str(Path(mapping.drive_folder_path) / rel.parent)
                parent_id = ensure_folder_path(service, root_id, root_name, target_drive_folder)
                body = {"name": rel.name, "parents": [parent_id]}
                res = (
                    service.files()
                    .create(
                        body=body,
                        media_body=media,
                        fields="id,md5Checksum,modifiedTime,size",
                        supportsAllDrives=True,
                    )
                    .execute()
                )
            uploaded_count += 1

            if sync_con is not None:
                loc = item.local_file or {}
                res_dict = res if isinstance(res, dict) else {}
                record_sync_success(
                    sync_con,
                    mapping.name,
                    item.relative_path,
                    local_mtime=loc.get("modified_time"),
                    local_sha256=loc.get("sha256_checksum"),
                    local_size=int(loc.get("size", 0) or 0),
                    cloud_file_id=res_dict.get("id") or existing_id,
                    cloud_mtime=res_dict.get("modifiedTime"),
                    cloud_md5=res_dict.get("md5Checksum"),
                    cloud_size=int(res_dict.get("size", loc.get("size", 0)) or 0),
                )
        except Exception as exc:
            errors.append({"action": "upload", "path": item.relative_path, "error": str(exc)})

    # 2. Process downloads
    for item in plan.to_download:
        try:
            rel = Path(item.relative_path)
            local_target = mapping.local_path / rel
            local_target.parent.mkdir(parents=True, exist_ok=True)
            df_info = item.drive_file or {}
            df = DriveFile(
                id=df_info["id"],
                name=df_info["name"],
                mime_type=df_info.get("mime_type", ""),
                path=df_info.get("path", ""),
                size=int(df_info.get("size", 0) or 0),
                modified_time=df_info.get("modified_time"),
                md5_checksum=df_info.get("md5_checksum"),
                web_view_link=None,
            )
            tmp_cache = mapping.local_path / ".sync_tmp"
            tmp_cache.mkdir(parents=True, exist_ok=True)
            downloaded = download_or_export(service, tmp_cache, df)
            if downloaded and downloaded.exists():
                downloaded.replace(local_target)
                downloaded_count += 1
                if sync_con is not None:
                    stat = local_target.stat()
                    mtime_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                    record_sync_success(
                        sync_con,
                        mapping.name,
                        item.relative_path,
                        local_mtime=mtime_iso,
                        local_sha256=None,
                        local_size=stat.st_size,
                        cloud_file_id=df.id,
                        cloud_mtime=df.modified_time,
                        cloud_md5=df.md5_checksum,
                        cloud_size=df.size,
                    )
        except Exception as exc:
            errors.append({"action": "download", "path": item.relative_path, "error": str(exc)})

    # 3. Optional deletions ONLY when Deletion-Guard is explicitly lifted
    if allow_deletions:
        for item in plan.local_deleted:
            try:
                file_id = (item.drive_file or {}).get("id")
                if file_id:
                    service.files().update(
                        fileId=file_id,
                        body={"trashed": True},
                        supportsAllDrives=True,
                    ).execute()
                    trashed_remote_count += 1
                    if sync_con is not None:
                        remove_sync_record(sync_con, mapping.name, item.relative_path)
            except Exception as exc:
                errors.append({"action": "trash_remote", "path": item.relative_path, "error": str(exc)})

        for item in plan.remote_deleted:
            try:
                local_target = mapping.local_path / Path(item.relative_path)
                if local_target.exists():
                    safe_trash(local_target)
                    trashed_local_count += 1
                    if sync_con is not None:
                        remove_sync_record(sync_con, mapping.name, item.relative_path)
            except Exception as exc:
                errors.append({"action": "trash_local", "path": item.relative_path, "error": str(exc)})

    return {
        "dry_run": False,
        "mapping": mapping.name,
        "uploaded": uploaded_count,
        "updated_in_place": updated_count,
        "downloaded": downloaded_count,
        "trashed_local": trashed_local_count,
        "trashed_remote": trashed_remote_count,
        "deletion_guard_active": not allow_deletions,
        "conflicts": len(plan.conflicts),
        "errors": errors,
        "success": len(errors) == 0,
    }
