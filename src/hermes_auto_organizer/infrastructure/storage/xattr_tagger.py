"""
Lossless Linux Extended Attribute (xattr) Tagger for GTD & Facet Pre-Labels.

Stores FileDossier labels in `user.hermes.*` and `user.xdg.tags` filesystem metadata
WITHOUT modifying file contents, mtime, or SHA-256 hashes. Gracefully degrades to
a no-op on filesystems/containers where user xattrs are disabled (`ENOTSUP` / `EPERM`).

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

import os
from pathlib import Path

from hermes_auto_organizer.domain.file_dossier import FileDossier


def write_dossier_xattrs(path: Path, dossier: FileDossier) -> bool:
    """Attach GTD + 3-Facet tags via Linux xattr without altering file bytes or mtime."""
    if not hasattr(os, "setxattr") or not path.exists() or not path.is_file() or path.is_symlink():
        return False
    try:
        for attr_name, val in dossier.xattr_payload().items():
            os.setxattr(path, attr_name, val.encode("utf-8"), follow_symlinks=False)
        return True
    except OSError:
        return False


def read_dossier_xattrs(path: Path) -> dict[str, str]:
    """Read back Hermes xattr tags if present on a file."""
    if not hasattr(os, "getxattr") or not path.exists() or not path.is_file() or path.is_symlink():
        return {}
    out: dict[str, str] = {}
    for attr_name in ("user.hermes.gtd", "user.hermes.sphere", "user.hermes.kind", "user.xdg.tags"):
        try:
            raw = os.getxattr(path, attr_name, follow_symlinks=False)
            out[attr_name] = raw.decode("utf-8", errors="ignore")
        except OSError:
            continue
    return out
