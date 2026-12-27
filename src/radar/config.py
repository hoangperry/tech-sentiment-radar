"""Configuration loader and validator for config/radar.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from radar.models import NICHES, PROFILES


DEFAULT_CONFIG_PATH = Path("config/radar.json")


@dataclass(frozen=True, slots=True)
class RadarConfig:
    quota_per_niche: int
    profiles: tuple[str, ...]
    rubric_weights: dict[str, float]
    niches: dict[str, dict[str, Any]]
    tracked_entities: dict[str, list[str]]
    sources: dict[str, Any]
    llm_classifier: dict[str, Any]

    def niche_label(self, niche: str) -> str:
        entry = self.niches.get(niche, {})
        return str(entry.get("label", niche))


def load_config(path: str | Path | None = None) -> RadarConfig:
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        # Fall back relative to repo root (two levels above src/radar/config.py)
        repo_fallback = Path(__file__).resolve().parents[2] / "config" / "radar.json"
        if repo_fallback.exists():
            cfg_path = repo_fallback
        else:
            raise FileNotFoundError(f"Radar config not found: {cfg_path}")

    raw = json.loads(cfg_path.read_text(encoding="utf-8"))

    quota = int(raw.get("quota_per_niche", 4))
    if quota <= 0:
        raise ValueError("quota_per_niche must be positive")

    profiles = tuple(raw.get("profiles", PROFILES))
    if set(profiles) != set(PROFILES) or len(profiles) != 4:
        raise ValueError(f"profiles must strictly match {PROFILES}, got {profiles}")

    weights = {k: float(v) for k, v in raw.get("rubric_weights", {}).items()}
    required_weights = {"novelty", "technical_depth", "community_velocity", "niche_fit"}
    if set(weights.keys()) != required_weights:
        raise ValueError(f"rubric_weights must contain {required_weights}")
    if abs(sum(weights.values()) - 1.0) > 1e-6:
        raise ValueError(f"rubric_weights must sum to 1.0, got {sum(weights.values())}")

    niches = raw.get("niches", {})
    for n in NICHES:
        if n not in niches:
            raise ValueError(f"Missing required niche config: {n}")

    tracked = {
        group: list(names)
        for group, names in raw.get("tracked_entities", {}).items()
    }

    return RadarConfig(
        quota_per_niche=quota,
        profiles=profiles,
        rubric_weights=weights,
        niches=niches,
        tracked_entities=tracked,
        sources=dict(raw.get("sources", {})),
        llm_classifier=dict(raw.get("llm_classifier", {})),
    )
