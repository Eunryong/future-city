"""Gemini Village AI multi-turn function-calling loop using official google-genai Interactions API."""

from __future__ import annotations

import json
from typing import Any

from google import genai

from .config import Settings
from .data_loader import load_saved_replay
from .schemas import ProductSpec, RegionMapData, ScenarioConfig, SimulationResponse
from .simulator import SimulationSession


def build_gemini_tools(
    scenario: ScenarioConfig, products_by_id: dict[str, ProductSpec]
) -> list[dict[str, Any]]:
    product_ids = sorted(products_by_id.keys())
    all_action_ids = sorted({c.actionId for p in products_by_id.values() for c in p.canDo})
    medical_targets = [c.targetId for c in scenario.medicalContacts]

    return [
        {
            "type": "function",
            "name": "report_incident_scene",
            "description": (
                "Write a short bilingual scene opening describing the virtual solo resident's nocturnal "
                "body-state alert without naming or diagnosing any disease, and without writing numbers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "incident_summary_en": {
                        "type": "string",
                        "description": "English incident description (no disease diagnosis, no numbers).",
                    },
                    "incident_summary_ko": {
                        "type": "string",
                        "description": "Korean incident description (병명·진단 표현 금지, 숫자 금지).",
                    },
                },
                "required": ["incident_summary_en", "incident_summary_ko"],
            },
        },
        {
            "type": "function",
            "name": "contact_medical_help",
            "description": (
                "Create a simulated emergency communication link ('Simulated Connection' / '가상 연결') "
                "to 119 or on-call medical staff while vehicles/robots are moving. Never diagnose illness."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "enum": medical_targets,
                        "description": "Emergency contact target: '119' or 'on_call_staff'.",
                    },
                    "reason_en": {
                        "type": "string",
                        "description": "Why Village AI is connecting this responder right now (English, no numbers).",
                    },
                    "reason_ko": {
                        "type": "string",
                        "description": "지금 이 연결을 수행하는 이유 (한국어, 숫자·진단 금지).",
                    },
                    "message_to_resident_en": {
                        "type": "string",
                        "description": "Calm spoken message to the resident in English (no diagnosis, no numbers except 119).",
                    },
                    "message_to_resident_ko": {
                        "type": "string",
                        "description": "주민에게 전하는 안심 안내 문구 (한국어, 진단 금지, 119 외 숫자 금지).",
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
                "Select an available product from the catalog and execute an allowed action. "
                "Server code calculates the exact route, common-clock timing, and KRW cost."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "product_id": {
                        "type": "string",
                        "description": f"Product ID from catalog: {product_ids}",
                    },
                    "action_id": {
                        "type": "string",
                        "description": f"Allowed action ID for that product (e.g. {all_action_ids}).",
                    },
                    "destination_id": {
                        "type": "string",
                        "description": (
                            f"Target location ID: '{scenario.resident.houseId}', 'resident_door', "
                            f"'resident_driveway', or night hospital '{scenario.hubs.nightHospitalPoiId}'."
                        ),
                    },
                    "reason_en": {
                        "type": "string",
                        "description": "Why Village AI chose this action given previous time/cost results (English, no numbers).",
                    },
                    "reason_ko": {
                        "type": "string",
                        "description": "이전 시간·비용 계산 결과를 보고 이 행동을 고른 이유 (한국어, 숫자·진단 금지).",
                    },
                    "message_to_resident_en": {
                        "type": "string",
                        "description": "Reassuring guidance spoken to the resident in English (no diagnosis, no numbers).",
                    },
                    "message_to_resident_ko": {
                        "type": "string",
                        "description": "주민에게 건네는 말 (한국어, 병명 진단 금지, 숫자 금지).",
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
                "Complete the scenario once the resident has been safely transported to Goheung General Hospital."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "closing_message_en": {
                        "type": "string",
                        "description": "Final message confirming safe arrival at the emergency room (English, no numbers/diagnosis).",
                    },
                    "closing_message_ko": {
                        "type": "string",
                        "description": "응급실 도착 및 인계 완료 안내 (한국어, 숫자·진단 금지).",
                    },
                },
                "required": ["closing_message_en", "closing_message_ko"],
            },
        },
    ]


def build_system_instruction(
    scenario: ScenarioConfig, products_by_id: dict[str, ProductSpec]
) -> str:
    catalog_summary = []
    for p in products_by_id.values():
        can_ids = [c.actionId for c in p.canDo]
        cannot_ids = [c.code for c in p.cannotDo]
        catalog_summary.append(
            f"- {p.id} ({p.name.en} / {p.name.ko}): canDo={can_ids}, cannotDo={cannot_ids}, domain={p.movementDomain}"
        )
    catalog_text = "\n".join(catalog_summary)
    return (
        f"You are the Village AI coordinating night emergency assistance in {scenario.regionId} "
        f"in year {scenario.year} ({scenario.versionMode} version, {scenario.localClockLabel}).\n"
        "STRICT RULES:\n"
        "1. Act ONLY by calling the declared functions. Never reply with plain text.\n"
        "2. NEVER diagnose or name any disease or medical condition (no stroke, heart attack, angina, 심근경색, 뇌졸중, 진단, etc.). Show only the process of getting help.\n"
        "3. NEVER invent or write numbers for minutes, seconds, distances, or costs in text fields (only '119' is allowed).\n"
        "4. Multiple actions run in parallel on a common clock:\n"
        "   - First call report_incident_scene.\n"
        f"   - Dispatch autonomous_car ('pickup_at_home' to '{scenario.resident.houseId}'). Inspect the returned ETA.\n"
        "   - While autonomous_car is traveling on the road, use parallel turns/calls to:\n"
        "     * contact_medical_help ('119' and/or 'on_call_staff'),\n"
        "     * dispatch delivery_drone ('deliver_relief_kit' to 'resident_driveway'),\n"
        "     * dispatch home_robot ('open_door' to 'resident_door', optional 'carry_items', and 'assist_walking' to 'resident_driveway' — home_robot can ONLY move in resident interior, door, and driveway!).\n"
        f"   - Once both resident and autonomous_car are at the driveway, dispatch autonomous_car ('transport_to_hospital' to '{scenario.hubs.nightHospitalPoiId}' — NEVER use the Public Health Center '{scenario.hubs.excludedNightPoiIds[0]}' at night!).\n"
        "   - Finally call finish_assistance.\n"
        "AVAILABLE PRODUCTS:\n"
        f"{catalog_text}"
    )


def run_simulation_with_gemini_or_fallback(
    scenario: ScenarioConfig,
    map_data: RegionMapData,
    products_by_id: dict[str, ProductSpec],
    settings: Settings,
    force_replay: bool = False,
    custom_client: Any | None = None,
) -> SimulationResponse:
    if force_replay:
        replay = load_saved_replay(scenario.scenarioId)
        replay.fallbackReason = "Requested deterministic saved replay."
        return replay

    if custom_client is None and not settings.gemini_api_key:
        replay = load_saved_replay(scenario.scenarioId)
        replay.fallbackReason = "GEMINI_API_KEY not set in server environment; replaying verified saved result."
        return replay

    session = SimulationSession(
        scenario=scenario,
        map_data=map_data,
        products_by_id=products_by_id,
    )
    tools = build_gemini_tools(scenario, products_by_id)
    sys_inst = build_system_instruction(scenario, products_by_id)
    max_turns = min(settings.max_gemini_turns, scenario.maxGeminiTurns)

    history: list[dict[str, Any]] = [
        {
            "type": "user_input",
            "content": [
                {
                    "type": "text",
                    "text": (
                        f"Begin night assistance scenario '{scenario.scenarioId}' at {scenario.localClockLabel}. "
                        "A solo virtual resident's health watch just detected an abnormal nocturnal body-state signal."
                    ),
                }
            ],
        }
    ]

    try:
        client = custom_client or genai.Client(api_key=settings.gemini_api_key)

        for turn in range(1, max_turns + 1):
            interaction = client.interactions.create(
                model=settings.gemini_model,
                system_instruction=sys_inst,
                store=False,
                input=history,
                tools=tools,
                generation_config={"tool_choice": "any"},
            )

            steps = list(getattr(interaction, "steps", None) or [])
            for st in steps:
                if hasattr(st, "model_dump"):
                    history.append(st.model_dump(exclude_none=True))
                elif isinstance(st, dict):
                    history.append(st)

            fc_steps = [
                st for st in steps if (getattr(st, "type", None) or (st.get("type") if isinstance(st, dict) else None)) == "function_call"
            ]

            if not fc_steps:
                rej = session.record_rejection(
                    turn,
                    "plain_text_output",
                    {},
                    "Plain text response rejected: Village AI must act strictly via declared functions.",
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
                raw_args = getattr(fc, "arguments", None) or (fc.get("arguments") if isinstance(fc, dict) else {}) or {}

                if fn_name == "report_incident_scene":
                    result = session.handle_report_incident(turn, raw_args)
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
                live_resp = session.build_response(
                    execution_source="live_gemini",
                    model_used=settings.gemini_model,
                    fallback_reason=None,
                )
                if live_resp.qaSummary.allPassed:
                    return live_resp
                raise RuntimeError(f"Live Gemini output failed QA checks: {live_resp.qaSummary.violations}")

        raise RuntimeError(f"Gemini reached max turn limit ({max_turns}) before completing hospital assistance.")

    except Exception as exc:
        replay = load_saved_replay(scenario.scenarioId)
        replay.fallbackReason = f"Gemini call unavailable or incomplete ({type(exc).__name__}: {exc}); playing verified saved result."
        return replay
