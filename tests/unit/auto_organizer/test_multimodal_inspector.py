"""Hermetic unit tests for HermesProfileModelClient & MultimodalMediaInspector (WP-C)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from hermes_auto_organizer.application.use_cases.multimodal_inspector import MultimodalMediaInspector
from hermes_auto_organizer.domain.system_map import (
    DiscoveredDrive,
    FolderSignature,
    StorageRole,
    SystemOrganizationMap,
)
from hermes_auto_organizer.infrastructure.ai.hermes_profile_models import HermesProfileModelClient


def _sample_system_map(tmp_path: Path) -> SystemOrganizationMap:
    target = tmp_path / "media_drive" / "Photos"
    target.mkdir(parents=True)
    drv = DiscoveredDrive(
        node_id="pc1",
        host_path=str(tmp_path / "media_drive"),
        label="media_drive",
        role=StorageRole.TARGET_DRIVE,
        role_source="auto_heuristic",
        role_reason_de="Target",
        is_writable=True,
        free_gb=100.0,
        total_gb=200.0,
        loose_root_files_count=0,
        level1_count=1,
        level2_count=0,
        mime_entropy=0.2,
        level1_signatures=(
            FolderSignature(
                host_path=str(target),
                drive_host_path=str(tmp_path / "media_drive"),
                level=1,
                name="Photos",
                parent_name="media_drive",
                tokens=("photos",),
                dominant_extensions=(".jpg",),
                years=(),
                file_count=5,
                direct_files_count=5,
            ),
        ),
    )
    return SystemOrganizationMap(node_id="pc1", drives=(drv,))


def test_hermes_profile_client_reads_slots_dynamically_without_exposing_secrets(tmp_path: Path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        """
providers:
  openrouter:
    base_url: https://openrouter.ai/api/v1
    api_key: ${TEST_OR_KEY}
auxiliary:
  vision:
    provider: custom:openrouter
    model: test/vision-v1
  voice_chat:
    provider: custom:openrouter
    model: test/audio-v1
  triage_specifier:
    provider: openrouter
    model: test/triage-v1
""",
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    env_file.write_text("TEST_OR_KEY=sk-test-synthetic-value\n", encoding="utf-8")

    client = HermesProfileModelClient(config_path=cfg, env_paths=[env_file])
    slots = client.describe_slots()
    assert slots["vision"]["model"] == "test/vision-v1"
    assert slots["vision"]["configured"] is True
    assert slots["audio"]["model"] == "test/audio-v1"
    assert slots["triage"]["model"] == "test/triage-v1"
    # Public dict NEVER leaks api_key!
    assert "api_key" not in slots["vision"]
    assert "sk-test" not in str(slots)


def test_multimodal_inspector_caches_by_sha256_and_cleans_up(tmp_path: Path):
    smap = _sample_system_map(tmp_path)
    img = tmp_path / "IMG_9981.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0synthetic-jpeg-bytes")

    target_dir = str(tmp_path / "media_drive" / "Photos")
    mock_http = MagicMock(
        return_value={
            "choices": [
                {
                    "message": {
                        "content": (
                            f'{{"summary_de": "Urlaubsfoto Strand", "detected_text": "", '
                            f'"keywords": ["strand", "foto"], '
                            f'"suggested_target_host_path": "{target_dir}", "confidence": 0.93}}'
                        )
                    }
                }
            ]
        }
    )

    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "providers:\n  openrouter:\n    base_url: https://example.invalid/v1\n    api_key: dummy-key\n"
        "auxiliary:\n  vision:\n    provider: openrouter\n    model: mock/vision\n",
        encoding="utf-8",
    )
    client = HermesProfileModelClient(config_path=cfg, env_paths=[], http_poster=mock_http)
    inspector = MultimodalMediaInspector(
        db_path=tmp_path / "cache.db",
        model_client=client,
        ffmpeg_bin="",
        ffprobe_bin="",
    )

    # First inspection invokes vision model once
    r1 = inspector.inspect_file(img, smap)
    assert r1["ok"] is True
    assert r1["cached"] is False
    assert r1["suggested_target_host_path"] == target_dir
    assert mock_http.call_count == 1

    # Second inspection hits SHA-256 cache -> ZERO additional model calls!
    r2 = inspector.inspect_file(img, smap)
    assert r2["ok"] is True
    assert r2["cached"] is True
    assert r2["summary_de"] == "Urlaubsfoto Strand"
    assert mock_http.call_count == 1
