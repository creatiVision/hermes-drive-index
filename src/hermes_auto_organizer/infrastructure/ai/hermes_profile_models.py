"""
Dynamic Hermes Profile Model Client (Zero Hardcoded Models or Secrets).

Reads the active Hermes Agent configuration ($HERMES_HOME/config.yaml,
/opt/data/config.yaml, or ~/.hermes/config.yaml) and environment variables
(including /etc/hermes/.env if present) to delegate multimodal inspection
subtasks (vision, audio/STT, text triage) to the exact models already
configured by the user in their Hermes profile.

Uses Python stdlib urllib.request (zero extra runtime dependencies) and
includes a lightweight indentation fallback parser if PyYAML is unavailable.

Copyright (c) 2026 creatiVision
Licensed under the Apache License, Version 2.0 (the "License").
See LICENSE in the repository root for license information.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
from typing import Any, Callable, Sequence
import urllib.error
import urllib.request

logger = logging.getLogger("hermes_auto_organizer.ai.hermes_profile_models")

_PROVIDER_ENV_KEYS: dict[str, tuple[str, ...]] = {
    "openrouter": ("OPENROUTER_API_KEY",),
    "custom:openrouter": ("OPENROUTER_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "nvidia": ("NVIDIA_API_KEY", "NVAPI_KEY"),
    "groq": ("GROQ_API_KEY",),
    "gemini-api": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "moonshot-ai": ("MOONSHOT_API_KEY",),
    "debian1-litellm": ("LITELLM_API_KEY", "DEBIAN1_LITELLM_API_KEY"),
}

_PROVIDER_DEFAULT_URLS: dict[str, str] = {
    "openrouter": "https://openrouter.ai/api/v1",
    "custom:openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "nvidia": "https://integrate.api.nvidia.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "gemini-api": "https://generativelanguage.googleapis.com/v1beta/openai",
}


def _load_env_file_map(paths: Sequence[Path]) -> dict[str, str]:
    env_map: dict[str, str] = {}
    for p in paths:
        if not p.exists() or not p.is_file():
            continue
        try:
            for raw in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and v and k not in env_map:
                    env_map[k] = v
        except OSError:
            continue
    return env_map


def _parse_yaml_resilient(text: str) -> dict[str, Any]:
    """Load YAML via PyYAML when available, else parse nested mapping blocks cleanly via stdlib."""
    try:
        import yaml  # type: ignore

        loaded = yaml.safe_load(text)
        return loaded if isinstance(loaded, dict) else {}
    except ImportError:
        pass

    # Minimal indentation-based YAML mapping parser (sufficient for Hermes config.yaml slots)
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]
    for raw_line in text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        stripped = raw_line.strip()
        if stripped.startswith("- "):
            continue
        if ":" not in stripped:
            continue
        key, val_part = stripped.split(":", 1)
        key = key.strip().strip('"').strip("'")
        val = val_part.strip()

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if not val:
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            # Strip inline comments outside quotes
            if " #" in val and not (val.startswith('"') or val.startswith("'")):
                val = val.split(" #", 1)[0].strip()
            clean = val.strip('"').strip("'")
            if clean.lower() == "true":
                parent[key] = True
            elif clean.lower() == "false":
                parent[key] = False
            elif clean.isdigit():
                parent[key] = int(clean)
            else:
                parent[key] = clean
    return root


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extract first valid JSON object from an LLM response (handles ```json fences)."""
    cleaned = (raw_text or "").strip()
    if "```" in cleaned:
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.S)
        if m:
            cleaned = m.group(1)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            obj = json.loads(cleaned[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    return {"summary_de": cleaned[:240], "keywords": [], "confidence": 0.45}


@dataclass(frozen=True, slots=True)
class HermesModelSlot:
    """Resolved model endpoint from the active Hermes profile (api_key never serialized)."""

    slot_name: str  # "vision" | "audio" | "triage"
    provider: str
    model: str
    base_url: str
    api_key: str
    timeout_sec: int = 45

    @property
    def is_ready(self) -> bool:
        return bool(self.model and self.base_url and self.api_key)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "slot": self.slot_name,
            "provider": self.provider,
            "model": self.model,
            "configured": self.is_ready,
        }


class HermesProfileModelClient:
    """Delegates multimodal file inspection subtasks to models configured in Hermes config.yaml."""

    def __init__(
        self,
        *,
        config_path: Path | str | None = None,
        env_paths: Sequence[Path] | None = None,
        http_poster: Callable[[str, dict[str, str], dict[str, Any], int], dict[str, Any]] | None = None,
    ) -> None:
        self._config_path = Path(config_path) if config_path else self._find_hermes_config()
        self._env_paths = list(env_paths) if env_paths is not None else [
            Path("/etc/hermes/.env"),
            Path("/opt/data/.env"),
            Path.home() / ".hermes" / ".env",
        ]
        self._http_poster = http_poster or self._default_post_json
        self._slots: dict[str, HermesModelSlot] = {}
        self.reload()

    @staticmethod
    def _find_hermes_config() -> Path | None:
        env_home = os.getenv("HERMES_HOME")
        candidates = [
            Path(env_home) / "config.yaml" if env_home else None,
            Path("/opt/data/config.yaml"),
            Path.home() / ".hermes" / "config.yaml",
        ]
        for c in candidates:
            if c and c.exists():
                return c
        return None

    def reload(self) -> None:
        self._slots = {}
        if not self._config_path or not self._config_path.exists():
            return
        try:
            cfg = _parse_yaml_resilient(self._config_path.read_text(encoding="utf-8", errors="ignore"))
        except OSError as exc:
            logger.warning("Could not read Hermes config %s: %s", self._config_path, exc)
            return

        env_map = _load_env_file_map(self._env_paths)
        providers = cfg.get("providers") if isinstance(cfg.get("providers"), dict) else {}
        aux = cfg.get("auxiliary") if isinstance(cfg.get("auxiliary"), dict) else {}
        model_cfg = cfg.get("model") if isinstance(cfg.get("model"), dict) else {}
        vision_cfg = cfg.get("vision") if isinstance(cfg.get("vision"), dict) else {}
        stt_cfg = cfg.get("stt") if isinstance(cfg.get("stt"), dict) else {}

        def _pick_best_slot(
            slot_name: str,
            candidates: Sequence[tuple[str, str, dict[str, Any]]],
        ) -> HermesModelSlot:
            fallback: HermesModelSlot | None = None
            for prov, mdl, src_dict in candidates:
                if not mdl:
                    continue
                resolved = self._resolve_slot(slot_name, prov, str(mdl), src_dict, providers, env_map)
                if resolved.is_ready:
                    return resolved
                if fallback is None:
                    fallback = resolved
            return fallback or HermesModelSlot(slot_name=slot_name, provider="", model="", base_url="", api_key="")

        # 1. Vision slot: auxiliary.vision -> vision -> model.vision_model (prefer first HTTP-ready provider!)
        aux_vision = aux.get("vision") if isinstance(aux.get("vision"), dict) else {}
        self._slots["vision"] = _pick_best_slot(
            "vision",
            [
                (str(aux_vision.get("provider") or ""), str(aux_vision.get("model") or ""), aux_vision),
                (str(vision_cfg.get("provider") or ""), str(vision_cfg.get("model") or ""), vision_cfg),
                (
                    str(model_cfg.get("provider") or "openrouter"),
                    str(model_cfg.get("vision_model") or ""),
                    model_cfg,
                ),
            ],
        )

        # 2. Audio/STT slot: auxiliary.voice_chat -> stt.openai (prefer first HTTP-ready provider!)
        stt_openai = stt_cfg.get("openai") if isinstance(stt_cfg.get("openai"), dict) else {}
        voice_aux = aux.get("voice_chat") if isinstance(aux.get("voice_chat"), dict) else {}
        stt_prov = str(
            stt_openai.get("provider")
            or ("openrouter" if "openrouter" in str(stt_openai.get("base_url", "")) else "openai")
        )
        self._slots["audio"] = _pick_best_slot(
            "audio",
            [
                (str(voice_aux.get("provider") or ""), str(voice_aux.get("model") or ""), voice_aux),
                (stt_prov, str(stt_openai.get("model") or ""), stt_openai),
            ],
        )

        # 3. Fast Triage slot: auxiliary.triage_specifier -> model.default (prefer first HTTP-ready provider!)
        aux_triage = aux.get("triage_specifier") if isinstance(aux.get("triage_specifier"), dict) else {}
        self._slots["triage"] = _pick_best_slot(
            "triage",
            [
                (str(aux_triage.get("provider") or ""), str(aux_triage.get("model") or ""), aux_triage),
                (
                    str(model_cfg.get("provider") or "openrouter"),
                    str(model_cfg.get("default") or model_cfg.get("model") or ""),
                    model_cfg,
                ),
            ],
        )

    def _resolve_slot(
        self,
        slot_name: str,
        provider: str,
        model: str,
        src_dict: dict[str, Any],
        providers: dict[str, Any],
        env_map: dict[str, str],
    ) -> HermesModelSlot:
        norm_prov = provider.replace("custom:", "") if provider else "openrouter"
        prov_entry = providers.get(norm_prov) if isinstance(providers.get(norm_prov), dict) else {}

        base_url = (
            str(src_dict.get("base_url") or "")
            or str(prov_entry.get("base_url") or "")
            or _PROVIDER_DEFAULT_URLS.get(provider, "")
            or _PROVIDER_DEFAULT_URLS.get(norm_prov, "")
        ).rstrip("/")

        raw_key = str(src_dict.get("api_key") or "") or str(prov_entry.get("api_key") or "")
        # Resolve ${VAR} placeholders or lookup provider env vars
        if raw_key.startswith("${") and raw_key.endswith("}"):
            var_name = raw_key[2:-1].strip()
            raw_key = os.getenv(var_name) or env_map.get(var_name, "")
        if not raw_key or raw_key in {"***", "auto"}:
            for env_k in _PROVIDER_ENV_KEYS.get(provider, ()) + _PROVIDER_ENV_KEYS.get(norm_prov, ()):
                val = os.getenv(env_k) or env_map.get(env_k, "")
                if val:
                    raw_key = val
                    break

        return HermesModelSlot(
            slot_name=slot_name,
            provider=norm_prov,
            model=model,
            base_url=base_url,
            api_key=raw_key,
            timeout_sec=min(int(src_dict.get("timeout", 45) or 45), 60),
        )

    def describe_slots(self) -> dict[str, Any]:
        return {
            name: slot.to_public_dict()
            for name, slot in self._slots.items()
        }

    def get_slot(self, slot_name: str) -> HermesModelSlot | None:
        return self._slots.get(slot_name)

    @staticmethod
    def _default_post_json(
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout: int,
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _call_chat(
        self,
        slot: HermesModelSlot,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int = 400,
    ) -> dict[str, Any]:
        url = f"{slot.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {slot.api_key}",
        }
        payload = {
            "model": slot.model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": max_tokens,
        }
        resp = self._http_poster(url, headers, payload, slot.timeout_sec)
        choices = resp.get("choices") or []
        content = ""
        if choices:
            msg = choices[0].get("message") or {}
            content = msg.get("content") or ""
        parsed = _extract_json_object(content)
        parsed["model_used"] = slot.model
        parsed["provider_used"] = slot.provider
        return parsed

    def analyze_images_vision(
        self,
        image_paths: Sequence[Path],
        *,
        system_map_text: str,
        filename_hint: str,
    ) -> dict[str, Any]:
        slot = self._slots.get("vision")
        if not slot or not slot.is_ready:
            return {"ok": False, "error": "Kein Vision-Modell im Hermes-Profil konfiguriert/verbunden."}

        content_parts: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    f"Analysiere diese Datei ('{filename_hint}') inhaltlich (GTD + Facetten).\n"
                    f"{system_map_text}\n\n"
                    "Antworte AUSSCHLIESSLICH als JSON-Objekt mit diesen Feldern:\n"
                    '{"summary_de": "Kurze deutsche Beschreibung was zu sehen/lesen ist", '
                    '"detected_text": "wichtige erkannte Begriffe/Daten", '
                    '"gtd_state": "actionable|project_support|reference|someday|trash_candidate", '
                    '"sphere": "business|private|it_system|media", '
                    '"doc_kind": "photo_graphic|invoice_receipt|tax_authority|contract_legal|document_notes|video_media", '
                    '"entity_tag": "@ProjektOderAbsender", '
                    '"keywords": ["max", "6", "stichworte"], '
                    '"suggested_target_host_path": "exakter existierender Host-Pfad aus der Liste oben oder leer wenn unklar", '
                    '"confidence": 0.0}'
                ),
            }
        ]
        for img_path in image_paths[:3]:
            b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
            content_parts.append(
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
            )

        try:
            res = self._call_chat(slot, [{"role": "user", "content": content_parts}])
            return {"ok": True, **res}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            logger.warning("Vision analysis failed (%s): %s", slot.model, exc)
            return {"ok": False, "error": str(exc)}

    def analyze_audio_clip(
        self,
        audio_path: Path,
        *,
        system_map_text: str,
        filename_hint: str,
    ) -> dict[str, Any]:
        slot = self._slots.get("audio")
        if not slot or not slot.is_ready:
            return {"ok": False, "error": "Kein Audio/STT-Modell im Hermes-Profil konfiguriert/verbunden."}

        b64 = base64.b64encode(audio_path.read_bytes()).decode("ascii")
        fmt = audio_path.suffix.lstrip(".").lower() or "mp3"
        content_parts: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    f"Höre in diesen Audio-Ausschnitt der Datei '{filename_hint}' hinein (Musik, Podcast, Sprachnotiz, Meeting?).\n"
                    f"{system_map_text}\n\n"
                    "Antworte AUSSCHLIESSLICH als JSON-Objekt:\n"
                    '{"summary_de": "Kurze deutsche Inhaltsbeschreibung", '
                    '"gtd_state": "actionable|project_support|reference|someday", '
                    '"sphere": "business|private|media", '
                    '"doc_kind": "audio_voice", '
                    '"entity_tag": "@ThemaOderSprecher", '
                    '"keywords": ["max", "6", "stichworte"], '
                    '"suggested_target_host_path": "exakter existierender Host-Pfad aus der Liste oben oder leer wenn unklar", '
                    '"confidence": 0.0}'
                ),
            },
            {
                "type": "input_audio",
                "input_audio": {"data": b64, "format": fmt},
            },
        ]
        try:
            res = self._call_chat(slot, [{"role": "user", "content": content_parts}])
            return {"ok": True, **res}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            logger.warning("Audio analysis failed (%s): %s", slot.model, exc)
            return {"ok": False, "error": str(exc)}

    def classify_file_dossiers_batch(
        self,
        items: Sequence[dict[str, Any]],
        *,
        system_map_text: str = "",
        few_shot_text: str = "",
    ) -> dict[str, Any]:
        """
        Understand up to 8 files at once from their real content excerpts via the fast Hermes triage slot.
        Returns {"ok": True, "model_used": ..., "results": {sha256: {...}}}.
        """
        slot = self._slots.get("triage")
        if not slot or not slot.is_ready:
            return {"ok": False, "error": "Kein Triage-Modell im Hermes-Profil konfiguriert/verbunden."}

        compact_items = [
            {
                "id": str(it["sha256"]),
                "file_name": str(it["file_name"]),
                "category": str(it.get("media_category", "document")),
                "excerpt": str(it.get("excerpt_text", ""))[:1100],
            }
            for it in items[:8]
        ]

        prompt_parts = [
            "Du bist ein präziser Datei-Analyst (Understand-First, kein Raten!).",
            "Analysiere jede Datei anhand ihres ECHTEN Inhaltsauszugs und vergib GTD-Status + 3 Facetten:",
            "- gtd_state: actionable | project_support | reference | someday | trash_candidate",
            "- sphere: business | private | it_system | media | shared",
            "- doc_kind: invoice_receipt | data_export_csv | contract_legal | tax_authority | document_notes | archive_bundle | installer_binary | code_config",
            "- entity_tag: z.B. @OpenRouter, @Finanzamt, @Telekom, @Projektname (oder leer)",
            "WICHTIG: Niemals CSVs/Rechnungen/Dokumente in Bilder-/Medien-Ordner vorschlagen! Niemals allein wegen einer Jahreszahl zuordnen!",
        ]
        if few_shot_text:
            prompt_parts.append(f"\nVom Benutzer gelernte Beispiele:\n{few_shot_text[:1200]}")
        if system_map_text:
            prompt_parts.append(f"\nVerfügbare Ziel-Laufwerke & Ordner:\n{system_map_text[:2000]}")
        prompt_parts.append(
            "\nDateien zur Inhaltsanalyse:\n"
            + json.dumps(compact_items, ensure_ascii=False)
            + '\n\nAntworte AUSSCHLIESSLICH als JSON-Objekt im Format:\n'
            '{"files": {"<id>": {"summary_de": "...", "gtd_state": "...", "sphere": "...", '
            '"doc_kind": "...", "entity_tag": "@...", "detected_date": "YYYY-MM-DD", '
            '"keywords": ["..."], "suggested_target_host_path": "", "confidence": 0.85}}}'
        )

        try:
            res = self._call_chat(
                slot,
                [{"role": "user", "content": "\n".join(prompt_parts)}],
                max_tokens=1500,
            )
            files_map = res.get("files") if isinstance(res.get("files"), dict) else {}
            return {
                "ok": bool(files_map),
                "model_used": res.get("model_used", slot.model),
                "results": files_map,
            }
        except (urllib.error.URLError, OSError, ValueError) as exc:
            logger.warning("Batch dossier classification failed (%s): %s", slot.model, exc)
            return {"ok": False, "error": str(exc)}

    def classify_text_to_map(
        self,
        excerpt_text: str,
        *,
        system_map_text: str,
        filename_hint: str,
    ) -> dict[str, Any]:
        slot = self._slots.get("triage")
        if not slot or not slot.is_ready:
            return {"ok": False, "error": "Kein Triage-Modell im Hermes-Profil konfiguriert/verbunden."}

        prompt = (
            f"Ordne die Datei '{filename_hint}' anhand ihres Text-/Metadaten-Auszugs ein:\n"
            f"---\n{excerpt_text[:1800]}\n---\n\n{system_map_text}\n\n"
            "Antworte AUSSCHLIESSLICH als JSON-Objekt:\n"
            '{"summary_de": "Kurze Begründung", "keywords": ["stichworte"], '
            '"suggested_target_host_path": "exakter existierender Host-Pfad aus der Liste oben oder leer", '
            '"confidence": 0.0}'
        )
        try:
            res = self._call_chat(slot, [{"role": "user", "content": prompt}])
            return {"ok": True, **res}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            logger.warning("Triage classification failed (%s): %s", slot.model, exc)
            return {"ok": False, "error": str(exc)}
