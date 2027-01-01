from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .data_loader import (
    list_scenarios_for_region,
    load_products_for_year,
    load_region_map,
    load_region_meta,
    load_region_terrain,
    load_saved_replay_if_exists,
    load_scenario,
)
from .gemini_agent import run_live_gemini_judgment
from .schemas import (
    BootstrapResponse,
    HealthResponse,
    SimulateRequest,
    SimulationResponse,
)

app = FastAPI(
    title="Future Rural Korea Simulator API",
    version="0.2.0",
    description=(
        "Server-authoritative pathfinding, common-clock scheduling, estimate_action, "
        "119/ambulance/handover rules, collision verification, and Vertex Agent Platform Gemini judgment."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/api/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        ok=True,
        geminiConfigured=settings.is_gemini_configured,
        vertexEnterpriseMode=settings.use_enterprise,
        configuredModel=settings.gemini_model,
    )


@app.get("/api/bootstrap", response_model=BootstrapResponse)
def get_bootstrap(
    region_id: str = Query(default="goheung", alias="regionId"),
    scenario_id: str = Query(default="goheung_2035_ideal_night_a", alias="scenarioId"),
) -> BootstrapResponse:
    """Load map, terrain, products, scenario list, and saved replay ONLY — NEVER calls Gemini."""
    try:
        scenario = load_scenario(scenario_id)
        if scenario.regionId != region_id:
            raise HTTPException(status_code=400, detail="Scenario regionId mismatch")
        region = load_region_meta(region_id)
        map_data = load_region_map(region_id)
        terrain = load_region_terrain(region_id)
        products = load_products_for_year(scenario.year)
        available = list_scenarios_for_region(region_id, scenario.year, scenario.versionMode)
        saved_replay = load_saved_replay_if_exists(scenario.scenarioId)
        return BootstrapResponse(
            region=region,
            scenario=scenario,
            availableScenarios=available,
            products=products,
            map=map_data,
            terrain=terrain,
            savedReplay=saved_replay,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/replay", response_model=SimulationResponse)
def get_saved_replay(
    scenario_id: str = Query(default="goheung_2035_ideal_night_a", alias="scenarioId"),
) -> SimulationResponse:
    """Return the saved verified Gemini run for a scenario without invoking Gemini."""
    replay = load_saved_replay_if_exists(scenario_id)
    if replay is None:
        raise HTTPException(
            status_code=404,
            detail=f"No saved successful Gemini replay exists for scenario '{scenario_id}'.",
        )
    return replay


@app.post("/api/simulate", response_model=SimulationResponse)
def post_simulate(req: SimulateRequest) -> SimulationResponse:
    """Invoked ONLY when the user explicitly clicks 'Run Village AI'."""
    try:
        scenario = load_scenario(req.scenarioId)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if scenario.regionId != req.regionId or scenario.year != req.year or scenario.versionMode != req.versionMode:
        raise HTTPException(
            status_code=400,
            detail="Requested regionId/year/versionMode is not populated in data/scenarios.",
        )

    settings = get_settings()
    if not settings.is_gemini_configured:
        raise HTTPException(
            status_code=503,
            detail="Vertex Agent Platform / Gemini credentials are not configured in the server environment.",
        )

    map_data = load_region_map(scenario.regionId)
    products = {p.id: p for p in load_products_for_year(scenario.year)}
    return run_live_gemini_judgment(
        scenario=scenario,
        map_data=map_data,
        products_by_id=products,
        settings=settings,
    )
