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
    load_world_data,
)
from .gemini_agent import run_live_day_moment_judgment, run_live_gemini_judgment
from .schemas import (
    BootstrapResponse,
    HealthResponse,
    SimulateMomentRequest,
    SimulateRequest,
    SimulationResponse,
)
from .simulator import apply_carry_over

app = FastAPI(
    title="Future Rural Korea Simulator API",
    version="0.4.0",
    description=(
        "Server-authoritative 2035 Goheung full-day rural life simulation (Morning -> Afternoon -> Evening -> Night), "
        "farmland/road/building collision QA, common-clock continuity, and Vertex Agent Platform Gemini Village AI."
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


def _load_chained_day_replays() -> dict[str, SimulationResponse]:
    """Load saved real Gemini runs for all 4 moments and chain cumulative time/cost on the server."""
    out: dict[str, SimulationResponse] = {}
    running_sec = 0.0
    running_cost = 0

    for key, rid in (
        ("morning", "goheung_2035_ideal_morning"),
        ("afternoon", "goheung_2035_ideal_afternoon"),
        ("evening", "goheung_2035_ideal_evening"),
    ):
        rep = load_saved_replay_if_exists(rid)
        if rep is not None:
            chained = apply_carry_over(rep, running_sec, running_cost)
            out[key] = chained
            running_sec = chained.cumulativeElapsedSeconds
            running_cost = chained.cumulativeCostKrw

    for nkey, nrid in (
        ("night_a", "goheung_2035_ideal_night_a"),
        ("night_b", "goheung_2035_ideal_night_b"),
        ("night_c", "goheung_2035_ideal_night_c"),
    ):
        nrep = load_saved_replay_if_exists(nrid)
        if nrep is not None:
            out[nkey] = apply_carry_over(nrep, running_sec, running_cost)

    return out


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
    """Load 2035 world data, map, terrain, and saved default replays ONLY — NEVER calls Gemini."""
    try:
        world = load_world_data(region_id=region_id, year=2035, version_mode="ideal")
        scenario = load_scenario(scenario_id)
        if scenario.regionId != region_id:
            raise HTTPException(status_code=400, detail="Scenario regionId mismatch")
        region = load_region_meta(region_id)
        map_data = load_region_map(region_id)
        terrain = load_region_terrain(region_id)
        products = [p for p in world.products if p.availability.availableFromYear <= world.year]
        available = list_scenarios_for_region(region_id, scenario.year, scenario.versionMode)
        chained_replays = _load_chained_day_replays()
        saved_morning = chained_replays.get("morning")
        raw_night = load_saved_replay_if_exists(scenario.scenarioId)
        evening_rep = chained_replays.get("evening")
        saved_night = (
            apply_carry_over(
                raw_night,
                evening_rep.cumulativeElapsedSeconds if evening_rep else 0.0,
                evening_rep.cumulativeCostKrw if evening_rep else 0,
            )
            if raw_night is not None
            else None
        )
        return BootstrapResponse(
            world=world,
            region=region,
            scenario=scenario,
            availableScenarios=available,
            products=products,
            map=map_data,
            terrain=terrain,
            activeMomentId="morning",
            savedMorningReplay=saved_morning,
            savedReplay=saved_night,
            savedMomentReplays=chained_replays,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/replay", response_model=SimulationResponse)
def get_saved_replay(
    scenario_id: str = Query(default="goheung_2035_ideal_morning", alias="scenarioId"),
    carry_over_sec: float = Query(default=0.0, alias="carryOverElapsedSeconds"),
    carry_over_cost: int = Query(default=0, alias="carryOverCostKrw"),
) -> SimulationResponse:
    """Return a saved verified Gemini replay with server-calculated cumulative continuity, without invoking Gemini."""
    replay = load_saved_replay_if_exists(scenario_id)
    if replay is None:
        raise HTTPException(
            status_code=404,
            detail=f"No saved Gemini replay exists for '{scenario_id}'.",
        )
    return apply_carry_over(replay, carry_over_sec, carry_over_cost)


@app.post("/api/simulate-moment", response_model=SimulationResponse)
def post_simulate_moment(req: SimulateMomentRequest) -> SimulationResponse:
    """Invoked ONLY when the user explicitly asks a question, picks an unsaved option, or clicks re-run."""
    try:
        world = load_world_data(region_id=req.regionId, year=req.year, version_mode=req.versionMode)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    moment = next((m for m in world.moments if m.momentId == req.momentId), None)
    if moment is None:
        raise HTTPException(status_code=404, detail=f"Moment '{req.momentId}' not found in world data.")

    settings = get_settings()
    if not settings.is_gemini_configured:
        raise HTTPException(
            status_code=503,
            detail="Vertex Agent Platform / Gemini credentials are not configured in the server environment.",
        )

    map_data = load_region_map(req.regionId)

    # Night moment uses the medical-safety SimulationSession (119 gate, handover policy, A/B/C rules)
    if req.momentId == "night":
        night_sid = (
            req.choiceId
            if req.choiceId in (
                "goheung_2035_ideal_night_a",
                "goheung_2035_ideal_night_b",
                "goheung_2035_ideal_night_c",
            )
            else "goheung_2035_ideal_night_a"
        )
        scenario = load_scenario(night_sid)
        products = {p.id: p for p in load_products_for_year(scenario.year, req.regionId, req.versionMode)}
        return run_live_gemini_judgment(
            scenario=scenario,
            map_data=map_data,
            products_by_id=products,
            settings=settings,
            user_question=req.userQuestion,
            carry_over_sec=req.carryOverElapsedSeconds,
            carry_over_cost_krw=req.carryOverCostKrw,
        )

    return run_live_day_moment_judgment(
        world=world,
        moment=moment,
        map_data=map_data,
        settings=settings,
        choice_id=req.choiceId,
        user_question=req.userQuestion,
        carry_over_sec=req.carryOverElapsedSeconds,
        carry_over_cost_krw=req.carryOverCostKrw,
    )


@app.post("/api/simulate", response_model=SimulationResponse)
def post_simulate(req: SimulateRequest) -> SimulationResponse:
    """Night emergency live simulation endpoint (invoked ONLY on explicit user click)."""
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
    products = {p.id: p for p in load_products_for_year(scenario.year, req.versionId if hasattr(req, "versionId") else req.versionMode, req.versionMode) if False} or {
        p.id: p for p in load_products_for_year(scenario.year, req.regionId, req.versionMode)
    }
    return run_live_gemini_judgment(
        scenario=scenario,
        map_data=map_data,
        products_by_id=products,
        settings=settings,
        user_question=req.userQuestion,
        carry_over_sec=req.carryOverElapsedSeconds,
        carry_over_cost_krw=req.carryOverCostKrw,
    )
