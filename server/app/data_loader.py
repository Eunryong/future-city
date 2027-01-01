from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .config import DATA_DIR
from .schemas import (
    ProductCatalog,
    ProductSpec,
    RegionMapData,
    RegionMeta,
    ScenarioConfig,
    SimulationResponse,
    TerrainData,
)


def _read_json(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Required data file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=8)
def load_product_catalog() -> ProductCatalog:
    return ProductCatalog.model_validate(_read_json(DATA_DIR / "products" / "catalog.json"))


def load_products_for_year(year: int) -> list[ProductSpec]:
    catalog = load_product_catalog()
    return [p for p in catalog.products if p.availability.availableFromYear <= year]


@lru_cache(maxsize=8)
def load_region_meta(region_id: str) -> RegionMeta:
    return RegionMeta.model_validate(_read_json(DATA_DIR / "regions" / region_id / "region.json"))


@lru_cache(maxsize=8)
def load_region_map(region_id: str) -> RegionMapData:
    return RegionMapData.model_validate(_read_json(DATA_DIR / "regions" / region_id / "map.json"))


@lru_cache(maxsize=8)
def load_region_terrain(region_id: str) -> TerrainData:
    return TerrainData.model_validate(_read_json(DATA_DIR / "regions" / region_id / "terrain.json"))


@lru_cache(maxsize=16)
def load_scenario(scenario_id: str) -> ScenarioConfig:
    return ScenarioConfig.model_validate(_read_json(DATA_DIR / "scenarios" / f"{scenario_id}.json"))


def load_saved_replay(scenario_id: str) -> SimulationResponse:
    path = DATA_DIR / "replays" / f"{scenario_id}.json"
    return SimulationResponse.model_validate(_read_json(path))
