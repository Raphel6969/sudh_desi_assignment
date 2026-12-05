"""Central configuration loading and lightweight structural validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def load_config(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    with source.open("r", encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict):
        raise ValueError(f"Configuration must be a YAML mapping: {source}")
    matching = config.get("matching")
    weights = matching.get("weights") if isinstance(matching, dict) else None
    if not isinstance(weights, dict) or not weights:
        raise ValueError("Configuration must define matching.weights.")
    if not all(isinstance(value, (int, float)) and value >= 0 for value in weights.values()):
        raise ValueError("Confidence weights must be nonnegative numbers.")
    if sum(weights.values()) <= 0:
        raise ValueError("Confidence weights must sum to a positive value.")
    return config
