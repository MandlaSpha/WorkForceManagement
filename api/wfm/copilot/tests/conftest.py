"""Fixtures shared by the Copilot tests.

ADR 0005's manual gate: with WFM_COPILOT_LIVE_MODEL set (and Ollama serving it, `just dev-model`),
every Copilot test that uses the configured answerer runs against that real model instead of the
rules alone. Off in CI, which has no model; a fake client covers the model path there.

    $env:WFM_COPILOT_LIVE_MODEL = "qwen2.5:7b-instruct"
    uv run pytest wfm/copilot -n 2
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from django.test import override_settings

from .helpers import frozen_today, seeded

__all__ = ["frozen_today", "live_model", "seeded"]

LIVE_MODEL = os.environ.get("WFM_COPILOT_LIVE_MODEL", "")
LIVE_URL = os.environ.get("WFM_COPILOT_LIVE_MODEL_URL", "http://127.0.0.1:11434")


@pytest.fixture(autouse=True)
def live_model() -> Iterator[bool]:
    """True when the real model answers in this run (the questions then reach Ollama)."""
    if not LIVE_MODEL:
        yield False
        return
    with override_settings(WFM_COPILOT_MODEL_URL=LIVE_URL, WFM_COPILOT_MODEL=LIVE_MODEL):
        yield True
