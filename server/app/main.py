from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .data_loader import (
    load_products_for_year,
    load_region_map,
    load_region_meta,
    load_region_terrain,
    load_scenario,
)
from .gemini_agent import run_simulation_with_gemini_or_fallback
from .schemas import (
    BootstrapResponse,
    HealthResponse,
    SimulateRequest,
    SimulationResponse,
)

app = FastAPI(
    title="Future Rural Korea Simulator API",
    version="0.1.0",
    description=(
        "Server-authoritative pathfinding, common-clock scheduling, cost/time calculation, "
        "collision verification, and Gemini Interactions API Village AI loop."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173", "http://127.0.0.1:4173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/api/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        ok=True,
        geminiKeyConfigured=bool(settings.gemini_api_key),
        configuredModel=settings.gemini_model,
    )


@app.get("/api/bootstrap", response_model=BootstrapResponse)
def get_bootstrap(
    region_id: str = Query(default="goheung", alias="regionId"),
    scenario_id: str = Query(default="goheung_2035_ideal_night_illness", alias="scenarioId"),
) -> BootstrapResponse:
    try:
        scenario = load_scenario(scenario_id)
        if scenario.regionId != region_id:
            raise HTTPException(status_code=400, detail="Scenario regionId mismatch")
        region = load_region_meta(region_id)
        map_data = load_region_map(region_id)
        terrain = load_region_terrain(region_id)
        products = load_products_for_year(scenario.year)
        return BootstrapResponse(
            region=region,
            scenario=scenario,
            products=products,
            map=map_data,
            terrain=terrain,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/simulate", response_model=SimulationResponse)
def post_simulate(req: SimulateRequest) -> SimulationResponse:
    try:
        scenario = load_scenario(req.scenarioId)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if scenario.regionId != req.regionId or scenario.year != req.year or scenario.versionMode != req.versionMode:
        raise HTTPException(
            status_code=400,
            detail="Requested regionId/year/versionMode is not yet populated in data/scenarios.",
        )

    map_data = load_region_map(scenario.regionId)
    products = {p.id: p for p in load_products_for_year(scenario.year)}
    settings = get_settings()
    return run_simulation_with_gemini_or_fallback(
        scenario=scenario,
        map_data=map_data,
        products_by_id=products,
        settings=settings,
        force_replay=req.forceReplay,
    )
