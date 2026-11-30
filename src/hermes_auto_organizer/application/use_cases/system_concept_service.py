"""
Dynamic System Concept Discovery Service (100% Zero Hardcoding).

Scans all discovered local drives / mounts up to Hierarchy Level 1 & Level 2
(follow_symlinks=False, stopping at atomic code/runtime roots), infers drive roles
(DUMPZONE vs TARGET_DRIVE vs PROTECTED), attaches Syncthing/GDrive metadata,
and runs the Cross-Drive KISS Logic Check.

Designed with node_id so multi-host LAN maps (e.g. laptop + debian1) plug in seamlessly.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import socket
import sqlite3
from typing import Any, Callable, Sequence

from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_auto_organizer.domain.policies import DiskCleaningPolicy
from hermes_auto_organizer.domain.profiler_models import FolderProfile
from hermes_auto_organizer.domain.structure_logic import (
    StructureLogicChecker,
    _is_system_folder,
    _normalize_tokens,
)
from hermes_auto_organizer.domain.system_map import (
    DiscoveredDrive,
    FolderSignature,
    StorageRole,
    SystemOrganizationMap,
    infer_storage_role,
)
from hermes_auto_organizer.infrastructure.storage.docker_mounts import docker_mount_service
from hermes_auto_organizer.infrastructure.storage.recursive_profiler import ATOMIC_PROJECT_MARKERS

logger = logging.getLogger("hermes_auto_organizer.use_cases.system_concept")

_RE_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
_STOP_TOKENS = frozenset({"der", "die", "das", "und", "mit", "fuer", "von", "pdf", "doc", "docx", "txt", "file", "new", "copy", "allg", "etc"})


def _default_state_db() -> Path:
    base = Path(os.getenv("HERMES_ORGANIZER_STATE_DIR", str(Path.home() / ".hermes")))
    base.mkdir(parents=True, exist_ok=True)
    return base / "auto_organizer_state.db"


class SystemConceptService:
    """Dynamically discovers and evaluates the holistic multi-drive organization map."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        sync_mirror_service: SyncMirrorService | None = None,
        roots_provider: Callable[[], Sequence[dict[str, Any]]] | None = None,
        node_id: str | None = None,
    ) -> None:
        self._db_path = Path(db_path) if db_path else _default_state_db()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._sync_mirror = sync_mirror_service or SyncMirrorService()
        self._roots_provider = roots_provider
        self._node_id = node_id or os.getenv("HERMES_NODE_ID") or socket.gethostname() or "local"
        self._cache_ttl_sec = 20.0
        self._cached_map: SystemOrganizationMap | None = None
        self._cached_at: float = 0.0
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self._db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        con = self._connect()
        try:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS drive_role_overrides (
                    host_path TEXT PRIMARY KEY,
                    role TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS global_ignored_logic_issues (
                    issue_key TEXT PRIMARY KEY,
                    updated_at TEXT NOT NULL
                );
                """
            )
            con.commit()
        finally:
            con.close()

    def _load_role_overrides(self) -> dict[str, StorageRole]:
        con = self._connect()
        try:
            rows = con.execute("SELECT host_path, role FROM drive_role_overrides;").fetchall()
            out: dict[str, StorageRole] = {}
            for r in rows:
                try:
                    out[r["host_path"]] = StorageRole(r["role"])
                except ValueError:
                    continue
            return out
        finally:
            con.close()

    def _load_ignored_global_issues(self) -> set[str]:
        con = self._connect()
        try:
            rows = con.execute("SELECT issue_key FROM global_ignored_logic_issues;").fetchall()
            return {r["issue_key"] for r in rows}
        finally:
            con.close()

    def set_drive_role(self, host_path: str, role: str) -> dict[str, Any]:
        target_role = StorageRole(role)
        clean = self._to_host_path(host_path.strip())
        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            con.execute(
                """
                INSERT INTO drive_role_overrides (host_path, role, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(host_path) DO UPDATE SET role = excluded.role, updated_at = excluded.updated_at;
                """,
                (clean, target_role.value, now),
            )
            con.commit()
        finally:
            con.close()
        self._cached_map = None
        return {"ok": True, "host_path": clean, "role": target_role.value}

    def ignore_global_issue(self, issue_key: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        con = self._connect()
        try:
            con.execute(
                "INSERT OR REPLACE INTO global_ignored_logic_issues (issue_key, updated_at) VALUES (?, ?);",
                (issue_key, now),
            )
            con.commit()
        finally:
            con.close()
        self._cached_map = None
        return {"ok": True, "issue_key": issue_key}

    def _to_host_path(self, raw_path: str) -> str:
        translated = docker_mount_service.translate_to_host_path(raw_path)
        return translated or raw_path

    def _get_raw_roots(self) -> list[dict[str, Any]]:
        if self._roots_provider is not None:
            return [dict(r) for r in self._roots_provider()]

        mounts = docker_mount_service.get_mounts(force_refresh=True)
        # Filter out non-accessible and redundant sub-mounts whose parent drive is already in the list
        # (unless the sub-mount is read-only / protected, or explicitly distinct like a home dir).
        accessible = [m for m in mounts if m.get("accessible")]
        top_roots: list[dict[str, Any]] = []
        sorted_mounts = sorted(accessible, key=lambda m: len(m["host_path"]))
        for m in sorted_mounts:
            hp = m["host_path"].rstrip("/")
            # Skip sub-mounts strictly nested inside an already-included writable Storage Root
            nested_under_parent = any(
                DiskCleaningPolicy.is_path_inside(hp, existing["host_path"])
                and existing.get("is_writable")
                for existing in top_roots
            )
            if nested_under_parent:
                continue
            top_roots.append(m)
        return top_roots

    def build_global_map(
        self,
        *,
        active_hermes_models: dict[str, Any] | None = None,
        force_refresh: bool = False,
    ) -> SystemOrganizationMap:
        """Scan all discovered drives at Level 1 & 2, infer roles, and run Cross-Drive KISS audit."""
        import time

        if (
            not force_refresh
            and self._cached_map is not None
            and (time.monotonic() - self._cached_at) < self._cache_ttl_sec
            and (active_hermes_models is None or active_hermes_models == self._cached_map.active_hermes_models)
        ):
            return self._cached_map

        raw_roots = self._get_raw_roots()
        role_overrides = self._load_role_overrides()
        ignored_issues = self._load_ignored_global_issues()

        # Fetch Syncthing & GDrive metadata ONCE for the entire map
        syncthing_folders = self._sync_mirror.get_syncthing_overview().get("folders", [])
        gdrive_mappings = self._sync_mirror.list_mappings()

        drives: list[DiscoveredDrive] = []
        for root_meta in raw_roots:
            host_path = root_meta["host_path"]
            active_path = Path(
                root_meta["container_path"]
                if docker_mount_service.is_in_container() and root_meta.get("container_path")
                else host_path
            )
            if not active_path.exists() or not active_path.is_dir():
                continue

            drv = self._inspect_drive_level1_and_2(
                root_meta=root_meta,
                active_path=active_path,
                override_role=role_overrides.get(host_path),
                syncthing_folders=syncthing_folders,
                gdrive_mappings=gdrive_mappings,
            )
            drives.append(drv)

        # Sort cleanly: DUMPZONE first, then TARGET_DRIVE, then PROTECTED
        role_order = {StorageRole.DUMPZONE: 0, StorageRole.TARGET_DRIVE: 1, StorageRole.PROTECTED: 2}
        drives.sort(key=lambda d: (role_order.get(d.role, 9), d.label.lower()))

        cross_issues = StructureLogicChecker.analyze_global_map(
            drives,
            ignored_keys=ignored_issues,
            max_issues=30,
        )

        dump_count = sum(1 for d in drives if d.role == StorageRole.DUMPZONE)
        target_count = sum(1 for d in drives if d.role == StorageRole.TARGET_DRIVE)
        l1_total = sum(d.level1_count for d in drives if d.role == StorageRole.TARGET_DRIVE)
        l2_total = sum(d.level2_count for d in drives if d.role == StorageRole.TARGET_DRIVE)

        summary = (
            f"Auf '{self._node_id}' wurden dynamisch {len(drives)} Speicherorte erforscht: "
            f"{dump_count} Eingangs-Dumpzone(n) (werden leer geräumt), "
            f"{target_count} Ziel-Laufwerk(e) mit insgesamt {l1_total} Ebene-1- und {l2_total} Ebene-2-Ordnern. "
            + (
                f"🧭 Globaler Logik-Check: {len(cross_issues)} laufwerksübergreifende(r) Hinweis(e)."
                if cross_issues
                else "🧭 Globaler Logik-Check: Keine laufwerksübergreifenden Dopplungen erkannt."
            )
        )

        result = SystemOrganizationMap(
            node_id=self._node_id,
            drives=tuple(drives),
            cross_drive_issues=tuple(cross_issues),
            global_summary_de=summary,
            active_hermes_models=active_hermes_models or {},
        )
        self._cached_map = result
        self._cached_at = time.monotonic()
        return result

    def _inspect_drive_level1_and_2(
        self,
        *,
        root_meta: dict[str, Any],
        active_path: Path,
        override_role: StorageRole | None,
        syncthing_folders: Sequence[dict[str, Any]],
        gdrive_mappings: Sequence[dict[str, Any]],
    ) -> DiscoveredDrive:
        host_path = root_meta["host_path"]
        is_writable = bool(root_meta.get("is_writable", True))
        label = root_meta.get("label") or active_path.name or host_path

        loose_files = 0
        ext_counts: Counter[str] = Counter()
        has_runtime_markers = False
        symlink_entries: list[str] = []
        l1_sigs: list[FolderSignature] = []
        l2_sigs: list[FolderSignature] = []

        try:
            with os.scandir(active_path) as it:
                entries = list(it)
        except OSError:
            entries = []

        for entry in sorted(entries, key=lambda e: e.name.lower()):
            name = entry.name
            if name in ATOMIC_PROJECT_MARKERS or name == "config.yaml":
                has_runtime_markers = True
            if entry.is_symlink():
                symlink_entries.append(self._to_host_path(entry.path))
                continue
            if name.startswith(".") or _is_system_folder(name):
                continue

            try:
                if entry.is_file(follow_symlinks=False):
                    loose_files += 1
                    ext = os.path.splitext(name)[1].lower() or "(no_ext)"
                    ext_counts[ext] += 1
                elif entry.is_dir(follow_symlinks=False):
                    sig1, children_l2 = self._scan_folder_signature(
                        folder_path=Path(entry.path),
                        drive_host_path=host_path,
                        parent_name=active_path.name or label,
                        level=1,
                    )
                    l1_sigs.append(sig1)
                    l2_sigs.extend(children_l2)
            except OSError:
                continue

        entropy = FolderProfile.calculate_mime_entropy(dict(ext_counts))

        role, role_source, role_reason = infer_storage_role(
            host_path=host_path,
            label=label,
            is_writable=is_writable,
            xdg_key=root_meta.get("xdg_key"),
            loose_root_files_count=loose_files,
            level1_count=len(l1_sigs),
            level2_count=len(l2_sigs),
            mime_entropy=entropy,
            has_runtime_or_repo_markers=has_runtime_markers,
            override_role=override_role,
        )

        # Match Syncthing peers & GDrive mirrors overlapping this root
        st_peers: list[str] = []
        for sf in syncthing_folders:
            sp = sf.get("path", "")
            if sp and (
                sp.rstrip("/") == host_path.rstrip("/")
                or DiskCleaningPolicy.is_path_inside(host_path, sp)
                or DiskCleaningPolicy.is_path_inside(sp, host_path)
            ):
                for p in sf.get("peers", []):
                    if p not in st_peers:
                        st_peers.append(p)

        gd_mirrors: list[str] = []
        for gm in gdrive_mappings:
            gp = gm.get("local_host_path", "")
            if gm.get("is_active") and gp and (
                gp.rstrip("/") == host_path.rstrip("/")
                or DiskCleaningPolicy.is_path_inside(host_path, gp)
                or DiskCleaningPolicy.is_path_inside(gp, host_path)
            ):
                gd_mirrors.append(gm["name"])

        top_preview = ", ".join(s.name for s in l1_sigs[:5]) + (" …" if len(l1_sigs) > 5 else "")
        if role == StorageRole.DUMPZONE:
            auto_summary = (
                f"Eingangs-Dumpzone ({loose_files} lose Dateien, {len(l1_sigs)} abgelegte Ordner) — "
                "wird auf passende Ziel-Laufwerke verteilt."
            )
        elif role == StorageRole.PROTECTED:
            auto_summary = f"Geschützter Bereich — {role_reason}"
        else:
            auto_summary = (
                f"Ziel-Domäne mit {len(l1_sigs)} Ebene-1-Ordnern ({top_preview or 'noch leer'}) "
                f"und {len(l2_sigs)} Ebene-2-Unterordnern."
            )

        return DiscoveredDrive(
            node_id=self._node_id,
            host_path=host_path,
            label=label,
            role=role,
            role_source=role_source,
            role_reason_de=role_reason,
            is_writable=is_writable,
            free_gb=float(root_meta.get("free_gb", 0.0)),
            total_gb=float(root_meta.get("total_gb", 0.0)),
            loose_root_files_count=loose_files,
            level1_count=len(l1_sigs),
            level2_count=len(l2_sigs),
            mime_entropy=entropy,
            syncthing_peers=tuple(st_peers),
            gdrive_mirrors=tuple(gd_mirrors),
            level1_signatures=tuple(l1_sigs),
            level2_signatures=tuple(l2_sigs),
            symlink_entries=tuple(symlink_entries),
            auto_summary_de=auto_summary,
        )

    def _scan_folder_signature(
        self,
        *,
        folder_path: Path,
        drive_host_path: str,
        parent_name: str,
        level: int,
    ) -> tuple[FolderSignature, list[FolderSignature]]:
        """Fast shallow scan of a Level-1 or Level-2 folder (zero deep recursion into repos)."""
        direct_files = 0
        ext_counts: Counter[str] = Counter()
        sample_tokens: set[str] = set(_normalize_tokens(folder_path.name)) - _STOP_TOKENS
        years: set[str] = set(_RE_YEAR.findall(folder_path.name))
        sub_names: list[str] = []
        children_l2: list[FolderSignature] = []
        is_project_repo = False

        try:
            with os.scandir(folder_path) as it:
                entries = list(it)
        except OSError:
            entries = []

        sample_file_budget = 25
        for entry in sorted(entries, key=lambda e: e.name.lower()):
            name = entry.name
            if name in ATOMIC_PROJECT_MARKERS:
                is_project_repo = True
            if entry.is_symlink() or name.startswith(".") or _is_system_folder(name):
                continue

            try:
                if entry.is_file(follow_symlinks=False):
                    direct_files += 1
                    ext = os.path.splitext(name)[1].lower()
                    if ext:
                        ext_counts[ext] += 1
                    if sample_file_budget > 0:
                        sample_file_budget -= 1
                        stem = os.path.splitext(name)[0]
                        sample_tokens.update(set(_normalize_tokens(stem)) - _STOP_TOKENS)
                        years.update(_RE_YEAR.findall(stem))
                elif entry.is_dir(follow_symlinks=False):
                    sub_names.append(name)
                    years.update(_RE_YEAR.findall(name))
                    if level == 1 and not is_project_repo and len(children_l2) < 40:
                        sig2, _ = self._scan_folder_signature(
                            folder_path=Path(entry.path),
                            drive_host_path=drive_host_path,
                            parent_name=folder_path.name,
                            level=2,
                        )
                        children_l2.append(sig2)
            except OSError:
                continue

        if is_project_repo:
            children_l2 = []

        # Roll up Level-2 child tokens, years, and extensions into Level-1 signature
        # so Stage-1 (Coarse) routing knows what topics live under each Level-1 folder!
        for child_sig in children_l2:
            sample_tokens.update(child_sig.tokens)
            years.update(child_sig.years)
            for c_ext in child_sig.dominant_extensions:
                ext_counts[c_ext] += 1

        total_files = direct_files + sum(c.file_count for c in children_l2)
        dom_exts = tuple(ext for ext, _ in ext_counts.most_common(4))
        host_str = self._to_host_path(str(folder_path))

        sig = FolderSignature(
            host_path=host_str,
            drive_host_path=drive_host_path,
            level=level,
            name=folder_path.name,
            parent_name=parent_name,
            tokens=tuple(sorted(sample_tokens)[:120]),
            dominant_extensions=dom_exts,
            years=tuple(sorted(years)),
            file_count=total_files,
            direct_files_count=direct_files,
            subfolders_preview=tuple(sub_names[:8]),
            is_empty=(total_files == 0 and len(sub_names) == 0),
            is_symlink=False,
            is_project_repo=is_project_repo,
        )
        return sig, children_l2
