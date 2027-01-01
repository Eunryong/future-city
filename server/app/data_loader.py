from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .config import DATA_DIR
from .schemas import (
    ProductSpec,
    RegionMapData,
    RegionMeta,
    ScenarioConfig,
    ScenarioSummaryItem,
    SimulationResponse,
    TerrainData,
    WorldData,
)

LEGACY_SCENARIO_ALIASES = {
    "goheung_2035_ideal_night_illness": "goheung_2035_ideal_night_a",
}


def resolve_scenario_id(scenario_id: str) -> str:
    return LEGACY_SCENARIO_ALIASES.get(scenario_id, scenario_id)


def _read_json(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Required data file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=8)
def load_world_data(
    region_id: str = "goheung", year: int = 2035, version_mode: str = "ideal"
) -> WorldData:
    """Single source of truth for a village's products, prices, facilities, and prediction rationale."""
    world_path = DATA_DIR / "worlds" / region_id / f"{year}-{version_mode}.json"
    return WorldData.model_validate(_read_json(world_path))


def load_products_for_year(
    year: int, region_id: str = "goheung", version_mode: str = "ideal"
) -> list[ProductSpec]:
    # Read strictly from the unified world file (e.g. data/worlds/goheung/2035-ideal.json)
    world_file_year = 2035
    world = load_world_data(region_id=region_id, year=world_file_year, version_mode=version_mode)
    return [p for p in world.products if p.availability.availableFromYear <= year]


@lru_cache(maxsize=8)
def load_region_meta(region_id: str) -> RegionMeta:
    return RegionMeta.model_validate(_read_json(DATA_DIR / "regions" / region_id / "region.json"))


def load_region_map(region_id: str) -> RegionMapData:
    return RegionMapData.model_validate(_read_json(DATA_DIR / "regions" / region_id / "map.json"))


@lru_cache(maxsize=8)
def load_region_terrain(region_id: str) -> TerrainData:
    return TerrainData.model_validate(_read_json(DATA_DIR / "regions" / region_id / "terrain.json"))


def load_scenario(scenario_id: str) -> ScenarioConfig:
    resolved = resolve_scenario_id(scenario_id)
    return ScenarioConfig.model_validate(_read_json(DATA_DIR / "scenarios" / f"{resolved}.json"))


def list_scenarios_for_region(region_id: str, year: int, version_mode: str) -> list[ScenarioSummaryItem]:
    items: list[ScenarioSummaryItem] = []
    scenarios_dir = DATA_DIR / "scenarios"
    for p in sorted(scenarios_dir.glob("*.json")):
        cfg = ScenarioConfig.model_validate(_read_json(p))
        if cfg.regionId == region_id and cfg.year == year and cfg.versionMode == version_mode:
            replay_path = DATA_DIR / "replays" / f"{cfg.scenarioId}.json"
            items.append(
                ScenarioSummaryItem(
                    scenarioId=cfg.scenarioId,
                    conditionCode=cfg.conditionCode,
                    conditionBadge=cfg.conditionBadge,
                    mobilitySummary=cfg.conditions.mobilitySummary,
                    weatherSummary=cfg.conditions.weatherSummary,
                    carStandbyLabel=cfg.conditions.carStandby.label,
                    hasSavedReplay=replay_path.exists(),
                )
            )
    items.sort(key=lambda x: x.conditionCode)
    return items


def load_saved_replay_if_exists(replay_id: str) -> SimulationResponse | None:
    resolved = resolve_scenario_id(replay_id)
    path = DATA_DIR / "replays" / f"{resolved}.json"
    if not path.exists():
        return None
    resp = SimulationResponse.model_validate(_read_json(path))
    if resp.cumulativeElapsedSeconds == 0.0 and resp.totalElapsedSeconds > 0.0:
        resp.cumulativeElapsedSeconds = round(resp.carryOverElapsedSeconds + resp.totalElapsedSeconds, 1)
    if resp.cumulativeCostKrw == 0 and resp.totalCostKrw > 0:
        resp.cumulativeCostKrw = resp.carryOverCostKrw + resp.totalCostKrw
    return resp
