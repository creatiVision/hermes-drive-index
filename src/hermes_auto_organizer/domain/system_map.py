"""
Pure Domain Model for Dynamic Multi-Drive System Organization Map & Role Inference.

100% Zero Hardcoding: Works on any OS, username, mount layout, or LAN mesh node.
Infers drive/folder roles dynamically from XDG metadata, filesystem structure metrics
(entropy, loose-file ratio, subfolder maturity), technical markers, and user overrides.

Zero I/O, zero framework imports.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import re
from typing import Any, Sequence

from hermes_auto_organizer.domain.structure_logic import StructureLogicIssue


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StorageRole(str, Enum):
    """Functional role of a discovered drive or directory root."""

    DUMPZONE = "dumpzone"          # Ephemeral inbox: NEVER a target; all contents route OUT to target drives
    TARGET_DRIVE = "target_drive"  # Permanent structured storage domain (Level 1 & Level 2 hierarchy)
    PROTECTED = "protected"        # System, read-only, or app/code runtime root (untouchable)


class GranularityStage(str, Enum):
    """Sequential cascading granularity for file routing."""

    STAGE_1_COARSE_TOP = "stage_1_coarse"    # Route first into best Target Drive + Level-1 top folder
    STAGE_2_FINE_SUBTREE = "stage_2_fine"    # Route directly into Level-2/3 subfolder (fallback to Level 1)


_GENERIC_DUMPZONE_HINTS = re.compile(
    r"(^|[_\-\s/])(downloads?|desktop|schreibtisch|inbox|dropzone|incoming|tmp|temp|share)([_\-\s/]|$)",
    re.IGNORECASE,
)

_GENERIC_PROTECTED_HINTS = re.compile(
    r"(^|[_\-\s/])(\.hermes|\.git|mcp-server|jules-mcp|node_modules|venv|\.venv|docker-runtime)([_\-\s/]|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FolderSignature:
    """Learned semantic signature of one real folder (Level 1 or Level 2) on a drive."""

    host_path: str
    drive_host_path: str
    level: int  # 1 or 2
    name: str
    parent_name: str
    tokens: tuple[str, ...]
    dominant_extensions: tuple[str, ...]
    years: tuple[str, ...]
    file_count: int
    direct_files_count: int
    subfolders_preview: tuple[str, ...] = ()
    is_empty: bool = False
    is_symlink: bool = False
    is_project_repo: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "host_path": self.host_path,
            "drive_host_path": self.drive_host_path,
            "level": self.level,
            "name": self.name,
            "parent_name": self.parent_name,
            "tokens": list(self.tokens),
            "dominant_extensions": list(self.dominant_extensions),
            "years": list(self.years),
            "file_count": self.file_count,
            "direct_files_count": self.direct_files_count,
            "subfolders_preview": list(self.subfolders_preview),
            "is_empty": self.is_empty,
            "is_symlink": self.is_symlink,
            "is_project_repo": self.is_project_repo,
        }


@dataclass(frozen=True, slots=True)
class DiscoveredDrive:
    """Dynamically discovered storage root / drive with inferred role and Level-1/2 signatures."""

    node_id: str
    host_path: str
    label: str
    role: StorageRole
    role_source: str  # "auto_heuristic" | "user_override"
    role_reason_de: str
    is_writable: bool
    free_gb: float
    total_gb: float
    loose_root_files_count: int
    level1_count: int
    level2_count: int
    mime_entropy: float
    syncthing_peers: tuple[str, ...] = ()
    gdrive_mirrors: tuple[str, ...] = ()
    level1_signatures: tuple[FolderSignature, ...] = ()
    level2_signatures: tuple[FolderSignature, ...] = ()
    symlink_entries: tuple[str, ...] = ()
    auto_summary_de: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "host_path": self.host_path,
            "label": self.label,
            "role": self.role.value,
            "role_source": self.role_source,
            "role_reason_de": self.role_reason_de,
            "is_writable": self.is_writable,
            "free_gb": self.free_gb,
            "total_gb": self.total_gb,
            "loose_root_files_count": self.loose_root_files_count,
            "level1_count": self.level1_count,
            "level2_count": self.level2_count,
            "mime_entropy": round(self.mime_entropy, 3),
            "syncthing_peers": list(self.syncthing_peers),
            "gdrive_mirrors": list(self.gdrive_mirrors),
            "is_synced_lan": bool(self.syncthing_peers),
            "has_gdrive_mirror": bool(self.gdrive_mirrors),
            "level1_signatures": [s.to_dict() for s in self.level1_signatures],
            "level2_signatures": [s.to_dict() for s in self.level2_signatures],
            "symlink_entries": list(self.symlink_entries),
            "auto_summary_de": self.auto_summary_de,
        }


@dataclass(frozen=True, slots=True)
class SystemOrganizationMap:
    """Holistic dynamic map of all discovered drives (Level 1 & 2) + cross-drive KISS issues."""

    node_id: str
    drives: tuple[DiscoveredDrive, ...]
    cross_drive_issues: tuple[StructureLogicIssue, ...] = ()
    global_summary_de: str = ""
    active_hermes_models: dict[str, Any] = field(default_factory=dict)
    scanned_at: str = field(default_factory=_utc_iso)

    def target_drives(self) -> list[DiscoveredDrive]:
        return [d for d in self.drives if d.role == StorageRole.TARGET_DRIVE and d.is_writable]

    def dumpzones(self) -> list[DiscoveredDrive]:
        return [d for d in self.drives if d.role == StorageRole.DUMPZONE]

    def all_target_signatures(self, *, max_level: int = 2) -> list[FolderSignature]:
        sigs: list[FolderSignature] = []
        for drv in self.target_drives():
            sigs.extend(s for s in drv.level1_signatures if not s.is_symlink)
            if max_level >= 2:
                sigs.extend(s for s in drv.level2_signatures if not s.is_symlink)
        return sigs

    def find_drive_for_path(self, host_path: str) -> DiscoveredDrive | None:
        norm = host_path.rstrip("/")
        best: DiscoveredDrive | None = None
        best_len = -1
        for d in self.drives:
            base = d.host_path.rstrip("/")
            if norm == base or norm.startswith(base + "/"):
                if len(base) > best_len:
                    best = d
                    best_len = len(base)
        return best

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "scanned_at": self.scanned_at,
            "global_summary_de": self.global_summary_de,
            "counts": {
                "total_drives": len(self.drives),
                "dumpzones": len(self.dumpzones()),
                "target_drives": len(self.target_drives()),
                "protected_drives": sum(1 for d in self.drives if d.role == StorageRole.PROTECTED),
                "cross_drive_issues": len(self.cross_drive_issues),
                "total_level1_folders": sum(d.level1_count for d in self.target_drives()),
                "total_level2_folders": sum(d.level2_count for d in self.target_drives()),
            },
            "drives": [d.to_dict() for d in self.drives],
            "cross_drive_issues": [i.to_dict() for i in self.cross_drive_issues],
            "active_hermes_models": dict(self.active_hermes_models),
        }


def infer_storage_role(
    *,
    host_path: str,
    label: str,
    is_writable: bool,
    xdg_key: str | None,
    loose_root_files_count: int,
    level1_count: int,
    level2_count: int,
    mime_entropy: float,
    has_runtime_or_repo_markers: bool,
    override_role: StorageRole | None = None,
) -> tuple[StorageRole, str, str]:
    """
    Dynamically infer the functional StorageRole of any directory root (100% zero hardcoding).
    Returns (role, role_source, explanation_de).
    """
    if override_role is not None:
        return override_role, "user_override", "Rolle manuell vom Nutzer festgelegt."

    if not is_writable:
        return StorageRole.PROTECTED, "auto_heuristic", "Schreibgeschützt (Read-Only) — automatisch geschützt."

    if has_runtime_or_repo_markers or _GENERIC_PROTECTED_HINTS.search(host_path):
        return (
            StorageRole.PROTECTED,
            "auto_heuristic",
            "Technisches App-/Code- oder Konfigurationsverzeichnis erkannt — geschützt.",
        )

    if xdg_key in {"XDG_DOWNLOAD_DIR", "XDG_DESKTOP_DIR"}:
        return (
            StorageRole.DUMPZONE,
            "auto_heuristic",
            f"Als XDG-Eingangsordner ({xdg_key}) erkannt — reine Durchlauf-Dumpzone.",
        )

    tail_name = host_path.rstrip("/").rsplit("/", 1)[-1]
    if _GENERIC_DUMPZONE_HINTS.search(tail_name) or _GENERIC_DUMPZONE_HINTS.search(label):
        return (
            StorageRole.DUMPZONE,
            "auto_heuristic",
            "Eingangs-/Ablageordner erkannt — wird leer geräumt, nie als Dauerziel genutzt.",
        )

    # Pure structural heuristic: mostly loose root files, high chaos, very shallow hierarchy
    total_structural_nodes = level1_count + level2_count
    if loose_root_files_count >= 15 and mime_entropy >= 0.72 and level2_count <= 2 and level1_count <= 5:
        return (
            StorageRole.DUMPZONE,
            "auto_heuristic",
            f"Hohe Unordnung ({loose_root_files_count} lose Dateien, Entropie {mime_entropy:.2f}) ohne tiefe Struktur — als Dumpzone eingestuft.",
        )

    if total_structural_nodes >= 2 or level1_count >= 1:
        return (
            StorageRole.TARGET_DRIVE,
            "auto_heuristic",
            f"Gewachsener Zielbaum ({level1_count} Ebene-1-, {level2_count} Ebene-2-Ordner) — dauerhafte Ziel-Domäne.",
        )

    return (
        StorageRole.TARGET_DRIVE,
        "auto_heuristic",
        "Beschreibbares Laufwerk / Verzeichnis — als Ziel-Domäne verfügbar.",
    )


def format_global_map_for_llm(system_map: SystemOrganizationMap, *, max_folders: int = 80) -> str:
    """Build a compact, human- & LLM-readable summary of all target drives (Level 1 & 2)."""
    lines: list[str] = ["Verfügbare Ziel-Laufwerke und Ordnerstrukturen (nur Host-Pfade):"]
    emitted = 0
    for drv in system_map.target_drives():
        sync_note = (
            f"Syncthing({','.join(drv.syncthing_peers)})"
            if drv.syncthing_peers
            else "Lokal/NoSync"
        )
        lines.append(f"\n[DRIVE] {drv.host_path} ({drv.label} · {sync_note})")
        for sig in drv.level1_signatures:
            if sig.is_symlink or emitted >= max_folders:
                continue
            sub_str = f" -> Unterordner: {', '.join(sig.subfolders_preview[:6])}" if sig.subfolders_preview else ""
            lines.append(f"  - {sig.host_path}{sub_str}")
            emitted += 1
    return "\n".join(lines)
