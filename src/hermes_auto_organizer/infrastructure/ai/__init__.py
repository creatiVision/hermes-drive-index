"""Hermes profile-aware AI model adapters (zero hardcoded models or credentials)."""

from __future__ import annotations

from hermes_auto_organizer.infrastructure.ai.hermes_profile_models import (
    HermesModelSlot,
    HermesProfileModelClient,
)

__all__ = ["HermesModelSlot", "HermesProfileModelClient"]
