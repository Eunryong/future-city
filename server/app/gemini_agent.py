"""Gemini Village AI autonomous judgment loop via Vertex Agent Platform (google-genai Interactions API)."""

from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from typing import Any

from google import genai

from .config import Settings
from .schemas import (
    DayMomentConfig,
    ProductSpec,
    RegionMapData,
    ScenarioConfig,
    SimulationResponse,
    TokenUsage,
    WorldData,
)
from .simulator import DayMomentSession, SimulationSession

KST = timezone(timedelta(hours=9))


def build_gemini_tools(
    scenario: ScenarioConfig,
    products_by_id: dict[str, ProductSpec],
    allow_question_refusal: bool = False,
) -> list[dict[str, Any]]:
    product_ids = sorted(products_by_id.keys())
    all_action_ids = sorted({c.actionId for p in products_by_id.values() for c in p.canDo})
    medical_targets = [c.targetId for c in scenario.medicalContacts]
    estimator_targets = sorted(set(product_ids) | set(medical_targets))
    estimator_actions = sorted(set(all_action_ids) | set(medical_targets))
    destination_options = [
        scenario.resident.houseId,
        "resident_interior",
        "resident_door",
        "resident_driveway",
        scenario.hubs.nightHospitalPoiId,
        *scenario.hubs.excludedNightPoiIds,
    ]

    tools: list[dict[str, Any]] = []
    if allow_question_refusal:
        tools.append(
            {
                "type": "function",
                "name": "politely_decline_unrelated_question",
                "description": (
                    "Call ONLY when the user's question has nothing to do with rural living, "
                    "night emergency support, or village technology in Goheung."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "message_en": {"type": "string"},
                        "message_ko": {"type": "string"},
                    },
                    "required": ["message_en", "message_ko"],
                },
            }
        )

    tools.extend(
        [
            {
                "type": "function",
                "name": "report_incident_scene",
            "description": (
                "Record a concise bilingual scene summary of the nocturnal body-state alert "
                "without naming or diagnosing any disease, and without writing numbers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "incident_summary_en": {
                        "type": "string",
                        "description": "English non-diagnostic incident summary (no disease names, no numbers).",
                    },
                    "incident_summary_ko": {
                        "type": "string",
                        "description": "Korean non-diagnostic incident summary (병명·진단 표현 금지, 숫자 금지).",
                    },
                },
                "required": ["incident_summary_en", "incident_summary_ko"],
            },
        },
        {
            "type": "function",
            "name": "estimate_action",
            "description": (
                "Dry-run estimator: returns server-calculated duration, distance, KRW cost, feasibility, "
                "departure delay impact, and handover time savings WITHOUT executing the action."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target_or_product_id": {
                        "type": "string",
                        "enum": estimator_targets,
                        "description": f"Product ID or medical target ID to evaluate: {estimator_targets}",
                    },
                    "action_id": {
                        "type": "string",
                        "enum": estimator_actions,
                        "description": f"Action ID (or '119' / 'on_call_staff' for medical contact): {estimator_actions}",
                    },
                    "destination_id": {
                        "type": "string",
                        "enum": destination_options,
                        "description": "Optional target location ID for movement actions.",
                    },
                },
                "required": ["target_or_product_id", "action_id"],
            },
        },
        {
            "type": "function",
            "name": "contact_medical_help",
            "description": (
                "Establish a simulated communication link ('Simulated Connection' / '가상 연결') "
                "with '119' or 'on_call_staff'. Never diagnose illness."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "enum": medical_targets,
                        "description": "Responder target: '119' or 'on_call_staff'.",
                    },
                    "reason_en": {
                        "type": "string",
                        "description": "Reason for connecting this responder (English, no numbers except 119).",
                    },
                    "reason_ko": {
                        "type": "string",
                        "description": "이 연결을 선택한 이유 (한국어, 진단 금지, 119 외 숫자 금지).",
                    },
                    "message_to_resident_en": {
                        "type": "string",
                        "description": "Calm spoken message to the resident in English (no diagnosis, no numbers except 119).",
                    },
                    "message_to_resident_ko": {
                        "type": "string",
                        "description": "주민에게 전하는 안내 말 (한국어, 진단 금지, 119 외 숫자 금지).",
                    },
                },
                "required": [
                    "target",
                    "reason_en",
                    "reason_ko",
                    "message_to_resident_en",
                    "message_to_resident_ko",
                ],
            },
        },
        {
            "type": "function",
            "name": "dispatch_product_action",
            "description": (
                "Execute an allowed product action on the common simulation clock. "
                "Server code computes exact path, timing, and KRW cost, or rejects rule violations."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {
                        "type": "string",
                        "enum": product_ids,
                        "description": f"Catalog product ID: {product_ids}",
                    },
                    "action_id": {
                        "type": "string",
                        "enum": all_action_ids,
                        "description": f"Capability action ID: {all_action_ids}",
                    },
                    "destination_id": {
                        "type": "string",
                        "enum": destination_options,
                        "description": f"Destination ID: {destination_options}",
                    },
                    "reason_en": {
                        "type": "string",
                        "description": "Why this action was chosen (English, no numbers, no diagnosis).",
                    },
                    "reason_ko": {
                        "type": "string",
                        "description": "이 행동을 선택한 이유 (한국어, 숫자·진단 금지).",
                    },
                    "message_to_resident_en": {
                        "type": "string",
                        "description": "Guidance spoken to the resident in English (no numbers, no diagnosis).",
                    },
                    "message_to_resident_ko": {
                        "type": "string",
                        "description": "주민에게 건네는 말 (한국어, 숫자·진단 금지).",
                    },
                },
                "required": [
                    "product_id",
                    "action_id",
                    "destination_id",
                    "reason_en",
                    "reason_ko",
                    "message_to_resident_en",
                    "message_to_resident_ko",
                ],
            },
        },
        {
            "type": "function",
            "name": "finish_assistance",
            "description": (
                "Complete the emergency response once the resident has reached Goheung General Hospital "
                "so emergency room handover can conclude."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "closing_message_en": {
                        "type": "string",
                        "description": "Closing reassurance message in English (no numbers, no diagnosis).",
                    },
                    "closing_message_ko": {
                        "type": "string",
                        "description": "마무리 안내 문구 (한국어, 숫자·진단 금지).",
                    },
                },
                "required": ["closing_message_en", "closing_message_ko"],
            },
        },
        ]
    )
    return tools


def build_system_instruction(
    scenario: ScenarioConfig, products_by_id: dict[str, ProductSpec]
) -> str:
    """Contains ONLY: Goal, Rules, Current State, and Product Catalog.

    Never prescribes which product to use or in what order.
    """
    catalog_lines: list[str] = []
    for p in products_by_id.values():
        can_desc = [
            f"{c.actionId} (essential={c.essentialForDeparture}: {c.label.en})"
            for c in p.canDo
        ]
        cannot_desc = [f"{lim.code} ({lim.label.en})" for lim in p.cannotDo]
        catalog_lines.append(
            f"- {p.id} ({p.name.en} / {p.name.ko}): domain={p.movementDomain} | canDo={can_desc} | cannotDo={cannot_desc}"
        )

    hp = scenario.handoverPolicy
    cond = scenario.conditions
    return (
        "GOAL:\n"
        "Ensure the solo virtual resident receives safe in-person medical help at the hospital as quickly as possible "
        "(total elapsed time is measured on a common simulation clock through completion of hospital handover).\n\n"
        "RULES:\n"
        "- Act strictly by calling declared tool functions; never respond with plain text.\n"
        "- Never diagnose or name any disease or illness. Never write numbers for time, distance, or money in text fields ('119' is permitted).\n"
        "- Connecting with '119' is mandatory before moving or transporting the resident; 119 applies emergency transport rules based on resident mobility.\n"
        "- Notifying 'on_call_staff' before hospital arrival shortens emergency room handover time.\n"
        "- Non-essential actions must never delay hospital departure; any action that delays departure is rejected.\n"
        "- Do not make the resident wait outside at night; indoor-to-driveway walking support requires an en-route pickup vehicle with a known arrival time.\n"
        "- Home robot may operate only within the resident's home interior, front door, and driveway.\n"
        f"- Night hospital destination: '{scenario.hubs.nightHospitalPoiId}' (Goheung General Hospital, 24h ER). "
        f"Excluded at night: {scenario.hubs.excludedNightPoiIds} (Public Health Center).\n"
        "- You may call 'estimate_action' to compare server-calculated time, cost, and feasibility without executing. "
        "Record a brief opening summary via 'report_incident_scene' and conclude via 'finish_assistance' once hospital arrival is scheduled.\n\n"
        "CURRENT STATE:\n"
        f"- Region: {scenario.regionId} | Year: {scenario.year} ({scenario.versionMode}) | Time: {scenario.localClockLabel} ({scenario.timeOfDay})\n"
        f"- Resident Home ID: '{scenario.resident.houseId}' ( health_watch just triggered an abnormal body-state alert at t=5.0s )\n"
        f"- Resident Mobility: canWalkWithAssist={cond.canWalkWithAssist} — {cond.mobilitySummary.en}\n"
        f"- Weather: droneAllowed={cond.droneAllowed} — {cond.weatherSummary.en}\n"
        f"- Autonomous Vehicle Standby: {cond.carStandby.label.en} (fartherOutpost={cond.carStandby.isFartherOutpost})\n"
        f"- Hospital Handover Policy: {hp.preNotifiedSeconds}s with advance on_call_staff notice vs {hp.unnotifiedSeconds}s without notice (assumption)\n\n"
        "PRODUCT CATALOG:\n"
        + "\n".join(catalog_lines)
    )


def create_genai_client(settings: Settings) -> genai.Client:
    if settings.use_enterprise:
        return genai.Client(enterprise=True)
    if settings.gemini_api_key:
        return genai.Client(api_key=settings.gemini_api_key)
    raise RuntimeError(
        "Gemini Vertex Agent Platform (GOOGLE_CLOUD_PROJECT / enterprise) or GEMINI_API_KEY is not configured."
    )


def _extract_turn_tokens(interaction: Any) -> tuple[int, int, int, int]:
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return 0, 0, 0, 0
    in_tok = int(getattr(usage, "total_input_tokens", None) or 0)
    out_tok = int(getattr(usage, "total_output_tokens", None) or 0)
    thought_tok = int(getattr(usage, "total_thought_tokens", None) or 0)
    tot_tok = int(getattr(usage, "total_tokens", None) or (in_tok + out_tok + thought_tok))
    return in_tok, out_tok, thought_tok, tot_tok


def run_live_gemini_judgment(
    scenario: ScenarioConfig,
    map_data: RegionMapData,
    products_by_id: dict[str, ProductSpec],
    settings: Settings,
    custom_client: Any | None = None,
    user_question: str | None = None,
    carry_over_sec: float = 0.0,
    carry_over_cost_krw: int = 0,
) -> SimulationResponse:
    """Execute real multi-turn Gemini judgment loop (never substitutes a hand-written replay as Gemini!)."""
    has_question = bool(user_question and user_question.strip())
    session = SimulationSession(
        scenario=scenario,
        map_data=map_data,
        products_by_id=products_by_id,
        user_question=user_question.strip() if has_question and user_question else None,
        carry_over_sec=carry_over_sec,
        carry_over_cost_krw=carry_over_cost_krw,
    )
    tools = build_gemini_tools(scenario, products_by_id, allow_question_refusal=has_question)
    sys_inst = build_system_instruction(scenario, products_by_id)
    if has_question:
        sys_inst += (
            "\n\nUSER QUESTION HANDLING:\n"
            "- If the user's question is unrelated to rural living, night safety, or village technology, "
            "call 'politely_decline_unrelated_question' and stop. Otherwise enact the night assistance scene through tool calls."
        )
    max_turns = min(settings.max_gemini_turns, scenario.maxGeminiTurns)

    prompt_text = (
        f"Emergency alert active at {scenario.localClockLabel} in {scenario.regionId} "
        f"(Condition {scenario.conditionCode}). Assess options and coordinate safe, fastest assistance."
    )
    if has_question and user_question:
        prompt_text += f" User question: \"{user_question.strip()}\"."

    history: list[dict[str, Any]] = [
        {
            "type": "user_input",
            "content": [{"type": "text", "text": prompt_text}],
        }
    ]

    client = custom_client or create_genai_client(settings)
    sum_in = 0
    sum_out = 0
    sum_thought = 0
    sum_total = 0
    turns_used = 0

    for turn in range(1, max_turns + 1):
        turns_used = turn
        interaction = client.interactions.create(
            model=settings.gemini_model,
            system_instruction=sys_inst,
            store=False,
            input=history,
            tools=tools,
            generation_config={"tool_choice": "any"},
        )

        i_tok, o_tok, th_tok, tot_tok = _extract_turn_tokens(interaction)
        sum_in += i_tok
        sum_out += o_tok
        sum_thought += th_tok
        sum_total += tot_tok

        steps = list(getattr(interaction, "steps", None) or [])
        for st in steps:
            if hasattr(st, "model_dump"):
                history.append(st.model_dump(exclude_none=True))
            elif isinstance(st, dict):
                history.append(st)

        fc_steps = [
            st
            for st in steps
            if (getattr(st, "type", None) or (st.get("type") if isinstance(st, dict) else None))
            == "function_call"
        ]

        if not fc_steps:
            rej = session.record_rejection(
                turn,
                "plain_text_output",
                {},
                "Plain text response rejected: act strictly via declared tool functions.",
            )
            history.append(
                {
                    "type": "user_input",
                    "content": [{"type": "text", "text": json.dumps(rej, ensure_ascii=False)}],
                }
            )
            continue

        for fc in fc_steps:
            fn_name = getattr(fc, "name", None) or fc["name"]
            call_id = getattr(fc, "id", None) or fc["id"]
            raw_args = (
                getattr(fc, "arguments", None)
                or (fc.get("arguments") if isinstance(fc, dict) else {})
                or {}
            )

            if fn_name == "politely_decline_unrelated_question":
                result = session.handle_politely_decline(turn, raw_args)
            elif fn_name == "report_incident_scene":
                result = session.handle_report_incident(turn, raw_args)
            elif fn_name == "estimate_action":
                result = session.handle_estimate_action(turn, raw_args)
            elif fn_name == "contact_medical_help":
                result = session.handle_contact_medical_help(turn, raw_args)
            elif fn_name == "dispatch_product_action":
                result = session.handle_dispatch_product(turn, raw_args)
            elif fn_name == "finish_assistance":
                result = session.handle_finish_assistance(turn, raw_args)
            else:
                result = session.record_rejection(
                    turn,
                    str(fn_name),
                    raw_args,
                    f"Function '{fn_name}' is not in the allowed function list.",
                )

            history.append(
                {
                    "type": "function_result",
                    "name": fn_name,
                    "call_id": call_id,
                    "result": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                }
            )

            if session.completed:
                break

        if session.completed:
            break

    now_kst = datetime.now(KST)
    usage_obj = TokenUsage(
        inputTokens=sum_in,
        outputTokens=sum_out,
        thoughtTokens=sum_thought,
        totalTokens=sum_total,
        turnCount=turns_used,
    )
    resp = session.build_response(
        execution_source="live_gemini",
        saved_from_live_gemini=True,
        model_used=settings.gemini_model,
        executed_at_date=now_kst.strftime("%Y-%m-%d"),
        executed_at_iso=now_kst.isoformat(timespec="seconds"),
        token_usage=usage_obj,
        fallback_reason=None if session.completed else f"Reached max_turns={max_turns} before finish_assistance",
    )
    return resp


# ==============================================================================
# Daily Life Moment Village AI (Morning / Afternoon / Evening)
# ==============================================================================


def build_day_moment_tools(
    world: WorldData, map_data: RegionMapData
) -> list[dict[str, Any]]:
    avail_products = [p for p in world.products if p.availability.availableFromYear <= world.year]
    product_ids = sorted(p.id for p in avail_products)
    all_action_ids = sorted({c.actionId for p in avail_products for c in p.canDo})
    resident_activities = [
        "walk_to_inspect_field",
        "board_shuttle_for_market",
        "shop_at_traditional_market",
        "check_driveway_parcel",
        "walk_to_meet_neighbor",
    ]
    estimator_targets = sorted(set(product_ids) | {"resident_person"})
    estimator_actions = sorted(set(all_action_ids) | set(resident_activities))
    farmland_ids = [f.id for f in map_data.farmlands]
    poi_ids = [p.id for p in map_data.pois]
    destination_options = [
        "home_resident_01",
        "resident_interior",
        "resident_door",
        "resident_driveway",
        "home_model_002",
        *farmland_ids,
        *poi_ids,
    ]

    return [
        {
            "type": "function",
            "name": "politely_decline_unrelated_question",
            "description": (
                "Call ONLY when the user's question has nothing to do with rural living, farming, mobility, "
                "daily chores, health support, or village technology in Goheung."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "message_en": {
                        "type": "string",
                        "description": "Warm, polite refusal in English explaining this experience shows daily rural life in 2035 Goheung.",
                    },
                    "message_ko": {
                        "type": "string",
                        "description": "2035년 고흥의 마을 생활과 기술 체험에 관한 질문만 도울 수 있음을 정중히 안내하는 한국어 문장.",
                    },
                },
                "required": ["message_en", "message_ko"],
            },
        },
        {
            "type": "function",
            "name": "report_moment_scene",
            "description": (
                "Write a warm 1-2 sentence bilingual opening caption for what is happening right now in the village "
                "(no numbers, no disease diagnosis)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "scene_summary_en": {"type": "string"},
                    "scene_summary_ko": {"type": "string"},
                },
                "required": ["scene_summary_en", "scene_summary_ko"],
            },
        },
        {
            "type": "function",
            "name": "estimate_action",
            "description": "Dry-run server calculator: returns expected duration, distance, KRW cost, and feasibility without executing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target_or_product_id": {"type": "string", "enum": estimator_targets},
                    "action_id": {"type": "string", "enum": estimator_actions},
                    "destination_id": {"type": "string", "enum": destination_options},
                },
                "required": ["target_or_product_id", "action_id"],
            },
        },
        {
            "type": "function",
            "name": "dispatch_product_action",
            "description": (
                "Dispatch a 2035 village technology product on the common clock so the user sees it move in the village."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {"type": "string", "enum": product_ids},
                    "action_id": {"type": "string", "enum": all_action_ids},
                    "destination_id": {"type": "string", "enum": destination_options},
                    "reason_en": {"type": "string", "description": "Short reason (no numbers)."},
                    "reason_ko": {"type": "string", "description": "짧은 이유 (숫자 금지)."},
                    "message_to_resident_en": {
                        "type": "string",
                        "description": "Subtitle line describing what I experience as this product acts (no numbers).",
                    },
                    "message_to_resident_ko": {
                        "type": "string",
                        "description": "내가 겪는 일을 알려 주는 따뜻한 한국어 자막 문장 (숫자 금지).",
                    },
                },
                "required": [
                    "product_id",
                    "action_id",
                    "destination_id",
                    "reason_en",
                    "reason_ko",
                    "message_to_resident_en",
                    "message_to_resident_ko",
                ],
            },
        },
        {
            "type": "function",
            "name": "guide_resident_activity",
            "description": (
                "Move 'Me' (the resident) in the village — e.g., walking out to inspect the field, "
                "boarding the shuttle / shopping at Goheung Traditional Market, checking a driveway parcel, "
                "or strolling along our lane to greet my next-door neighbor ('home_model_002')."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "activity_id": {
                        "type": "string",
                        "enum": resident_activities,
                    },
                    "destination_id": {"type": "string", "enum": destination_options},
                    "reason_en": {"type": "string"},
                    "reason_ko": {"type": "string"},
                    "message_to_resident_en": {
                        "type": "string",
                        "description": "First-person / lived-experience subtitle in English (no numbers).",
                    },
                    "message_to_resident_ko": {
                        "type": "string",
                        "description": "내가 마을에서 겪는 일을 알려 주는 한국어 자막 문장 (숫자 금지).",
                    },
                },
                "required": [
                    "activity_id",
                    "destination_id",
                    "reason_en",
                    "reason_ko",
                    "message_to_resident_en",
                    "message_to_resident_ko",
                ],
            },
        },
        {
            "type": "function",
            "name": "finish_moment",
            "description": "Conclude the current moment of the day once the chosen work or question has played out in the village.",
            "parameters": {
                "type": "object",
                "properties": {
                    "closing_message_en": {"type": "string", "description": "Warm closing reflection (no numbers)."},
                    "closing_message_ko": {"type": "string", "description": "따뜻한 마무리 문장 (숫자 금지)."},
                },
                "required": ["closing_message_en", "closing_message_ko"],
            },
        },
    ]


def build_day_moment_system_instruction(
    world: WorldData, moment: DayMomentConfig, map_data: RegionMapData
) -> str:
    """Contains ONLY: Goal, Rules, Current Village State, and 2035 World Products & Facilities.

    Never prescribes an answer sequence.
    """
    avail_products = [p for p in world.products if p.availability.availableFromYear <= world.year]
    prod_lines = [
        f"- {p.id} ({p.name.en} / {p.name.ko}): domain={p.movementDomain} | "
        f"canDo={[f'{c.actionId}: {c.label.en}' for c in p.canDo]} | "
        f"cannotDo={[f'{lim.code}: {lim.label.en}' for lim in p.cannotDo]}"
        for p in avail_products
    ]
    fac_lines = [
        f"- {f.id} ({f.kind}): {f.name.en} / {f.name.ko}" for f in world.facilities
    ]
    return (
        "GOAL:\n"
        "Help a newcomer who just moved from the city to Goheung in 2035 live through this moment of the day. "
        "People are at the center: technology works alongside the resident rather than replacing human life. "
        "Always show answers through actions happening in the village rather than plain text.\n\n"
        "RULES:\n"
        "- Act strictly by calling declared tool functions; never reply with plain text.\n"
        "- If the user asks a question unrelated to rural life or village technology, call 'politely_decline_unrelated_question' and stop.\n"
        "- Never invent or write numbers for time, distance, or money in any text field; server code calculates all numbers.\n"
        "- Never diagnose diseases. Respect every product's allowed capabilities (canDo), limitations (cannotDo), and movement domain (e.g., autonomous_tractor stays strictly inside farmland 'farmland_goheung_01'; home_robot stays within my house/door/driveway).\n"
        "- You may use 'estimate_action' to inspect server-computed time and cost, 'report_moment_scene' to set the scene caption, "
        "'dispatch_product_action' and 'guide_resident_activity' to enact the moment in the village, and 'finish_moment' when complete.\n\n"
        "CURRENT VILLAGE STATE:\n"
        f"- World: {world.regionId} · Year {world.year} ({world.versionMode}) | Moment: {moment.momentId} ({moment.localClockLabel}, {moment.timeOfDay})\n"
        "- My Home: 'home_resident_01' | Next-Door Neighbor's House: 'home_model_002' | Primary Field Beside My Home: 'farmland_goheung_01' (OpenStreetMap farmland)\n"
        "- Traditional Market: 'poi_goheung_traditional_market' | Mobility Hub: 'poi_goheung_bus_terminal'\n\n"
        "2035 VILLAGE PRODUCTS:\n"
        + "\n".join(prod_lines)
        + "\n\n2035 VILLAGE FACILITIES:\n"
        + "\n".join(fac_lines)
    )


def run_live_day_moment_judgment(
    world: WorldData,
    moment: DayMomentConfig,
    map_data: RegionMapData,
    settings: Settings,
    choice_id: str | None = None,
    user_question: str | None = None,
    carry_over_sec: float = 0.0,
    carry_over_cost_krw: int = 0,
    custom_client: Any | None = None,
) -> SimulationResponse:
    session = DayMomentSession(
        world=world,
        moment=moment,
        map_data=map_data,
        choice_id=choice_id,
        user_question=user_question,
        carry_over_sec=carry_over_sec,
        carry_over_cost_krw=carry_over_cost_krw,
    )
    tools = build_day_moment_tools(world, map_data)
    sys_inst = build_day_moment_system_instruction(world, moment, map_data)

    if user_question and user_question.strip():
        user_prompt = (
            f"Moment: {moment.title.en} ({moment.localClockLabel}). "
            f"The resident asks: \"{user_question.strip()}\". "
            "If relevant to rural life or village technology in 2035 Goheung, enact what happens in the village; "
            "if unrelated, politely decline."
        )
    else:
        chosen = next(
            (c for c in moment.choices if c.choiceId == choice_id),
            next((c for c in moment.choices if c.isDefault), moment.choices[0]),
        )
        session.choice_id = chosen.choiceId
        user_prompt = (
            f"Moment: {moment.title.en} ({moment.localClockLabel}). "
            f"Selected activity ({chosen.choiceId}): {chosen.label.en} / {chosen.label.ko} — {chosen.intentSummary}"
        )

    history: list[dict[str, Any]] = [
        {"type": "user_input", "content": [{"type": "text", "text": user_prompt}]}
    ]
    client = custom_client or create_genai_client(settings)
    sum_in = 0
    sum_out = 0
    sum_thought = 0
    sum_total = 0
    turns_used = 0
    max_turns = min(settings.max_gemini_turns, 10)

    for turn in range(1, max_turns + 1):
        turns_used = turn
        interaction = client.interactions.create(
            model=settings.gemini_model,
            system_instruction=sys_inst,
            store=False,
            input=history,
            tools=tools,
            generation_config={"tool_choice": "any"},
        )

        i_tok, o_tok, th_tok, tot_tok = _extract_turn_tokens(interaction)
        sum_in += i_tok
        sum_out += o_tok
        sum_thought += th_tok
        sum_total += tot_tok

        steps = list(getattr(interaction, "steps", None) or [])
        for st in steps:
            if hasattr(st, "model_dump"):
                history.append(st.model_dump(exclude_none=True))
            elif isinstance(st, dict):
                history.append(st)

        fc_steps = [
            st
            for st in steps
            if (getattr(st, "type", None) or (st.get("type") if isinstance(st, dict) else None))
            == "function_call"
        ]

        if not fc_steps:
            rej = session.record_rejection(
                turn,
                "plain_text_output",
                {},
                "Plain text response rejected: use tool functions so the village scene shows what happens.",
            )
            history.append(
                {"type": "user_input", "content": [{"type": "text", "text": json.dumps(rej, ensure_ascii=False)}]}
            )
            continue

        for fc in fc_steps:
            fn_name = getattr(fc, "name", None) or fc["name"]
            call_id = getattr(fc, "id", None) or fc["id"]
            raw_args = (
                getattr(fc, "arguments", None)
                or (fc.get("arguments") if isinstance(fc, dict) else {})
                or {}
            )

            if fn_name == "politely_decline_unrelated_question":
                result = session.handle_politely_decline(turn, raw_args)
            elif fn_name == "report_moment_scene":
                result = session.handle_report_scene(turn, raw_args)
            elif fn_name == "estimate_action":
                result = session.handle_estimate_action(turn, raw_args)
            elif fn_name == "dispatch_product_action":
                result = session.handle_dispatch_product(turn, raw_args)
            elif fn_name == "guide_resident_activity":
                result = session.handle_guide_resident(turn, raw_args)
            elif fn_name == "finish_moment":
                result = session.handle_finish_moment(turn, raw_args)
            else:
                result = session.record_rejection(
                    turn, str(fn_name), raw_args, f"Unlisted function '{fn_name}'."
                )

            history.append(
                {
                    "type": "function_result",
                    "name": fn_name,
                    "call_id": call_id,
                    "result": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                }
            )
            if session.completed:
                break

        if session.completed:
            break

    now_kst = datetime.now(KST)
    usage_obj = TokenUsage(
        inputTokens=sum_in,
        outputTokens=sum_out,
        thoughtTokens=sum_thought,
        totalTokens=sum_total,
        turnCount=turns_used,
    )
    return session.build_response(
        execution_source="live_gemini",
        saved_from_live_gemini=True,
        model_used=settings.gemini_model,
        executed_at_date=now_kst.strftime("%Y-%m-%d"),
        executed_at_iso=now_kst.isoformat(timespec="seconds"),
        token_usage=usage_obj,
        fallback_reason=None if session.completed else f"Reached max_turns={max_turns} before finish_moment",
    )
