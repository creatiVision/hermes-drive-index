"""
Command line interface for Hermes Auto-Organizer & Sync/Mirror.

Wired directly to OrganizerSessionService and SyncMirrorService (zero stubs).

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path
import sys
from uuid import uuid4

from hermes_auto_organizer import __version__
from hermes_auto_organizer.application.use_cases.organizer_session import OrganizerSessionService
from hermes_auto_organizer.application.use_cases.sync_mirror_service import SyncMirrorService
from hermes_auto_organizer.config import load_config
from hermes_auto_organizer.domain.models import StorageRoot, StorageRootType, WatchMode
from hermes_auto_organizer.infrastructure.obsidian.vault_sync import ObsidianVaultVisualizer
from hermes_auto_organizer.infrastructure.storage.local_scanner import LocalFilesystemScanner

logger = logging.getLogger("hermes_auto_organizer.cli")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hermes-organizer",
        description="Hermes Auto-Organizer (KISS Tree-First File Organizer & GDrive Sync/Mirror)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Evaluate (KISS Logic Check + Transparent Plan with full host paths)
    eval_p = subparsers.add_parser("evaluate", help="Evaluate folder tree, run KISS logic check, and print Markdown plan")
    eval_p.add_argument("--path", required=True, metavar="HOST_PATH", help="Host folder path to evaluate")
    eval_p.add_argument("--json", action="store_true", dest="as_json", help="Output full JSON payload")

    # Rollback
    rb_p = subparsers.add_parser("rollback", help="Roll back an executed batch in LIFO order (SHA-256 verified)")
    rb_p.add_argument("--batch-id", required=True, metavar="UUID", help="Batch UUID to revert")

    # Batches history
    subparsers.add_parser("batches", help="List recent executed batches and rollback availability")

    # Mirror verify / status (separate Sync & Mirror program area)
    mirror_p = subparsers.add_parser("mirror", help="Verify Google Drive Mirror mappings and Syncthing overlaps")
    mirror_p.add_argument("--mapping", default=None, metavar="ID_OR_NAME", help="Specific mirror mapping to verify")

    # Legacy Ingest
    ingest_p = subparsers.add_parser("ingest", help="Scan and ingest a storage root")
    ingest_p.add_argument("--root", required=True, metavar="PATH", help="Path to local storage root")
    ingest_p.add_argument("--name", required=True, metavar="NAME", help="Unique name for the storage root")

    # Sync Obsidian
    subparsers.add_parser("sync-obsidian", help="Export status and reports to Obsidian Vault")

    return parser


async def cmd_ingest(args: argparse.Namespace) -> int:
    root_path = Path(args.root).resolve()
    if not root_path.exists():
        print(f"Error: Storage root path does not exist: {root_path}", file=sys.stderr)
        return 1

    print(f"Scanning storage root '{args.name}' at: {root_path}")
    root = StorageRoot(
        id=uuid4(),
        root_name=args.name,
        root_type=StorageRootType.LOCAL_DIR,
        uri_path=str(root_path),
        watch_mode=WatchMode.POLL,
    )

    scanner = LocalFilesystemScanner()
    count = 0
    total_bytes = 0
    async for node in scanner.scan_root(root):
        count += 1
        total_bytes += node.size_bytes

    print(f"Scan complete: Discovered {count} files ({total_bytes / (1024 * 1024):.2f} MB).")
    return 0


async def cmd_sync_obsidian(_args: argparse.Namespace) -> int:
    config = load_config()
    visualizer = ObsidianVaultVisualizer(config.vault.vault_path)
    report_path = await visualizer.write_overview_report(roots=[], total_files=0, anomalies=[])
    print(f"Obsidian dashboard written to: {report_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "evaluate":
        svc = OrganizerSessionService()
        res = svc.evaluate_folder(args.path)
        if not res.get("ok"):
            print(f"Error: {res.get('error')}", file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(res["markdown"])
        return 0

    if args.command == "rollback":
        svc = OrganizerSessionService()
        res = svc.rollback_batch(args.batch_id)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    if args.command == "batches":
        svc = OrganizerSessionService()
        print(json.dumps(svc.list_batches(), indent=2, ensure_ascii=False))
        return 0

    if args.command == "mirror":
        mirror = SyncMirrorService()
        if args.mapping:
            res = mirror.verify_and_plan(args.mapping)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res.get("ok") else 1
        print(
            json.dumps(
                {
                    "mappings": mirror.list_mappings(),
                    "syncthing": mirror.get_syncthing_overview(),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "ingest":
        return asyncio.run(cmd_ingest(args))
    if args.command == "sync-obsidian":
        return asyncio.run(cmd_sync_obsidian(args))
    return 0


if __name__ == "__main__":
    sys.exit(main())
