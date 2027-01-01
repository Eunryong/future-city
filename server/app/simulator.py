"""Deterministic server-side pathfinding, common-clock scheduling, estimate_action, 119/handover rules, and QA."""

from __future__ import annotations

import heapq
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

from .collision import (
    check_houses_off_roads,
    segment_intersects_aabb_2d,
    validate_step_capabilities_and_paths,
)
from .schemas import (
    DayMomentConfig,
    DecisionLogEntry,
    ExecutionSource,
    FarmlandPlot,
    HouseItem,
    LocalizedText,
    PoiItem,
    ProductSpec,
    QaVerificationSummary,
    RegionMapData,
    RejectedAttempt,
    ScenarioConfig,
    SimulationResponse,
    SimulationStep,
    TokenUsage,
    WorldData,
)

# Forbidden medical diagnostic words/phrases (must never diagnose diseases)
DIAGNOSIS_PATTERNS = [
    re.compile(r"심근\s*경색"),
    re.compile(r"뇌졸중"),
    re.compile(r"뇌출혈"),
    re.compile(r"뇌경색"),
    re.compile(r"협심증"),
    re.compile(r"부정맥"),
    re.compile(r"패혈증"),
    re.compile(r"급성\s*위염"),
    re.compile(r"폐렴"),
    re.compile(r"골절로\s*진단"),
    re.compile(r"병명"),
    re.compile(r"확진"),
    re.compile(r"진단명"),
    re.compile(
        r"\b(stroke|heart\s+attack|myocardial\s+infarction|angina|arrhythmia|sepsis|pneumonia|cerebral\s+hemorrhage)\b",
        re.I,
    ),
    re.compile(r"\bdiagnos(ed|is)\s+(with|of|as|is)\b", re.I),
]


def contains_medical_diagnosis(text: str) -> bool:
    cleaned = (
        text.replace("진단하지 않", "")
        .replace("진단 없이", "")
        .replace("병명 진단 없", "")
        .replace("병명 언급 없", "")
        .replace("병명을 단정하지", "")
        .replace("병명을 특정하지", "")
        .replace("병명이나 진단 없", "")
    )
    cleaned = re.sub(r"\bwithout\s+diagnos\w+\b", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\bno\s+diagnos\w+\b", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\bnon-diagnostic\b", "", cleaned, flags=re.I)
    return any(pat.search(cleaned) for pat in DIAGNOSIS_PATTERNS)


def sanitize_ai_text(text: str) -> str:
    """Ensure NO Gemini-invented numbers (minutes, distances, currencies) ever reach the UI.

    Only the literal emergency service identifier '119' is allowed in prose.
    """
    placeholder = "__EMERGENCY_ONE_ONE_NINE__"
    protected = text.replace("119", placeholder)
    protected = re.sub(
        r"\d+(?:[.,]\d+)?\s*(?:분|초|시간|원|달러|킬로미터|미터|km|m|min|mins|minutes|sec|seconds|krw|won|\$)",
        "",
        protected,
        flags=re.I,
    )
    protected = re.sub(r"\d+", "", protected)
    protected = re.sub(r"\s{2,}", " ", protected).strip()
    return protected.replace(placeholder, "119")


def polyline_length_3d(points: list[list[float]]) -> float:
    if len(points) < 2:
        return 0.0
    total = 0.0
    for a, b in zip(points, points[1:]):
        total += math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 + (b[2] - a[2]) ** 2)
    return round(total, 2)


def shortest_road_path(
    map_data: RegionMapData, start_node_id: str, goal_node_id: str
) -> tuple[list[list[float]], float]:
    """A* shortest path strictly along OpenStreetMap roadEdges."""
    nodes = {n.id: n for n in map_data.roadNodes}
    if start_node_id not in nodes or goal_node_id not in nodes:
        raise ValueError(f"Unknown road node: {start_node_id} -> {goal_node_id}")
    if start_node_id == goal_node_id:
        n = nodes[start_node_id]
        return [[n.x, n.y, n.z], [n.x, n.y, n.z]], 0.0

    adj: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for edge in map_data.roadEdges:
        adj[edge.fromNodeId].append((edge.toNodeId, edge.lengthMeters))
        adj[edge.toNodeId].append((edge.fromNodeId, edge.lengthMeters))

    goal = nodes[goal_node_id]

    def heuristic(nid: str) -> float:
        nd = nodes[nid]
        return math.hypot(nd.x - goal.x, nd.z - goal.z)

    g_score: dict[str, float] = {start_node_id: 0.0}
    came_from: dict[str, str] = {}
    pq: list[tuple[float, str]] = [(heuristic(start_node_id), start_node_id)]

    while pq:
        _, current = heapq.heappop(pq)
        if current == goal_node_id:
            chain = [current]
            while current in came_from:
                current = came_from[current]
                chain.append(current)
            chain.reverse()
            pts = [[nodes[nid].x, nodes[nid].y, nodes[nid].z] for nid in chain]
            return pts, round(g_score[goal_node_id], 2)

        for neighbor, weight in adj[current]:
            tentative = g_score[current] + weight
            if tentative < g_score.get(neighbor, 1e18):
                came_from[neighbor] = current
                g_score[neighbor] = tentative
                heapq.heappush(pq, (tentative + heuristic(neighbor), neighbor))

    raise ValueError(f"No road path connects {start_node_id} to {goal_node_id}")


def compute_drone_flight_path(
    map_data: RegionMapData, origin_pad: list[float], drop_point: list[float]
) -> tuple[list[list[float]], float]:
    """Compute a 3D flight trajectory that climbs safely above all buildings before cruising."""
    max_roof = max((b.baseY + b.heightMeters) for b in map_data.buildings)
    cruise_y = round(max_roof + 16.0, 2)
    hover_drop_y = round(drop_point[1] + 1.6, 2)
    path = [
        [round(origin_pad[0], 2), round(origin_pad[1] + 0.6, 2), round(origin_pad[2], 2)],
        [round(origin_pad[0], 2), cruise_y, round(origin_pad[2], 2)],
        [round(drop_point[0], 2), cruise_y, round(drop_point[2], 2)],
        [round(drop_point[0], 2), hover_drop_y, round(drop_point[2], 2)],
    ]
    return path, polyline_length_3d(path)


def compute_action_cost_krw(product: ProductSpec, version_mode: str, distance_m: float) -> int:
    spec = product.costPolicy.get(version_mode) or product.costPolicy["ideal"]
    km = distance_m / 1000.0
    return int(round(spec.perUseKrw + spec.perKmKrw * km))


def apply_carry_over(
    resp: SimulationResponse, carry_over_sec: float = 0.0, carry_over_cost_krw: int = 0
) -> SimulationResponse:
    """Deterministically attach cumulative carry-over time and cost from earlier moments of the day."""
    c_sec = round(float(carry_over_sec), 1)
    c_cost = int(carry_over_cost_krw)
    return resp.model_copy(
        update={
            "carryOverElapsedSeconds": c_sec,
            "carryOverCostKrw": c_cost,
            "cumulativeElapsedSeconds": round(c_sec + resp.totalElapsedSeconds, 1),
            "cumulativeCostKrw": c_cost + resp.totalCostKrw,
        }
    )


@dataclass
class SimulationSession:
    scenario: ScenarioConfig
    map_data: RegionMapData
    products_by_id: dict[str, ProductSpec]
    user_question: str | None = None
    carry_over_sec: float = 0.0
    carry_over_cost_krw: int = 0
    pois_by_id: dict[str, PoiItem] = field(init=False)
    resident_house: HouseItem = field(init=False)

    # Common simulation clock & parallel actor states
    common_clock_sec: float = 0.0
    actor_busy_until: dict[str, float] = field(default_factory=dict)
    incident_summary: LocalizedText | None = None
    closing_message: LocalizedText | None = None
    steps: list[SimulationStep] = field(default_factory=list)
    rejected_attempts: list[RejectedAttempt] = field(default_factory=list)
    decision_log: list[DecisionLogEntry] = field(default_factory=list)
    pending_rejection_flag: bool = False
    refused_unrelated: bool = False
    refusal_message: LocalizedText | None = None

    # World milestones on the common clock
    watch_alert_end_sec: float | None = None
    connected_119: bool = False
    connected_119_at_sec: float | None = None
    authorized_transport_mode: str | None = None  # "autonomous_car" | "ambulance_119"
    on_call_notified: bool = False
    on_call_completed_at_sec: float | None = None
    door_opened_at_sec: float | None = None
    resident_at_driveway_at_sec: float | None = None
    drone_kit_delivered_at_sec: float | None = None
    car_at_home_at_sec: float | None = None
    home_departure_at_sec: float | None = None
    resident_at_hospital_at_sec: float | None = None
    handover_duration_sec: float = 0.0
    completed: bool = False

    def __post_init__(self) -> None:
        self.pois_by_id = {p.id: p for p in self.map_data.pois}
        houses_by_id = {h.id: h for h in self.map_data.houses}
        self.resident_house = houses_by_id[self.scenario.resident.houseId]
        # Watch alert triggers at t=0.0s -> 5.0s automatically as scene starts
        self._append_watch_alert_step()

    def _append_watch_alert_step(self) -> SimulationStep:
        watch = self.products_by_id["health_watch"]
        start_s = 0.0
        dur_s = 5.0
        end_s = start_s + dur_s
        pt = list(self.resident_house.interiorPoint)
        cost = compute_action_cost_krw(watch, self.scenario.versionMode, 0.0)
        step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="product_action",
            actorId="health_watch",
            actorLabel=watch.name,
            actionId="detect_vital_anomaly",
            actionLabel=watch.canDo[0].label,
            isSimulatedConnection=False,
            connectionBadge=None,
            startSec=start_s,
            endSec=end_s,
            durationSeconds=dur_s,
            distanceMeters=0.0,
            costKrw=cost,
            fromLabel=self.resident_house.name,
            toLabel=LocalizedText(en="Goheung Village AI Hub", ko="고흥 마을 AI 관제"),
            path3d=[pt],
            reason=LocalizedText(
                en="Sleep biosignal shift detected at night; alerting Village AI.",
                ko="심야 수면 중 몸 상태 변화 신호가 감지되어 마을 AI에 알림을 보냅니다.",
            ),
            messageToResident=LocalizedText(
                en="Your watch noticed an unusual body-state change. Connecting Village AI support.",
                ko="시계에서 몸 상태 변화 신호를 확인했습니다. 마을 AI 도움 체계를 시작합니다.",
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["health_watch"] = end_s
        self.watch_alert_end_sec = end_s
        self.common_clock_sec = end_s
        return step

    def _log_decision(
        self,
        turn: int,
        entry_type: str,
        tool_name: str,
        summary_en: str,
        summary_ko: str,
        detail: str,
        linked_step_index: int | None = None,
    ) -> None:
        is_redecision = False
        if entry_type == "rejected":
            self.pending_rejection_flag = True
        elif entry_type == "accepted":
            is_redecision = self.pending_rejection_flag
            self.pending_rejection_flag = False

        self.decision_log.append(
            DecisionLogEntry(
                seq=len(self.decision_log) + 1,
                turn=turn,
                commonClockSec=round(self.common_clock_sec, 1),
                entryType=entry_type,  # type: ignore[arg-type]
                toolName=tool_name,
                summary=LocalizedText(en=summary_en, ko=summary_ko),
                detail=detail,
                isRedecisionAfterRejection=is_redecision,
                linkedStepIndex=linked_step_index,
            )
        )

    def record_rejection(
        self,
        turn: int,
        tool_name: str,
        raw_args: dict,
        reason: str,
        summary_en: str | None = None,
        summary_ko: str | None = None,
        extra: dict | None = None,
    ) -> dict:
        safe_args: dict[str, str | int | float | bool | None] = {}
        for k, v in (raw_args or {}).items():
            safe_args[str(k)] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
        self.rejected_attempts.append(
            RejectedAttempt(
                turn=turn,
                commonClockSec=round(self.common_clock_sec, 1),
                toolName=tool_name,
                rawArguments=safe_args,
                reason=reason,
            )
        )
        target_hint = str(raw_args.get("product_id") or raw_args.get("target") or tool_name)
        act_hint = str(raw_args.get("action_id") or "")
        label_pair = f"{target_hint}.{act_hint}".strip(".")
        self._log_decision(
            turn=turn,
            entry_type="rejected",
            tool_name=tool_name,
            summary_en=summary_en or f"Rejected {label_pair}",
            summary_ko=summary_ko or f"행동 거부됨 ({label_pair})",
            detail=reason,
        )
        payload = {
            "accepted": False,
            "rejectedReason": reason,
            "commonClockSec": round(self.common_clock_sec, 1),
        }
        if extra:
            payload.update(extra)
        return payload

    # --- Baseline hospital departure timing helpers (for [1] non-essential delay guard) ---

    def _assist_walking_duration(self) -> float:
        robot = self.products_by_id["home_robot"]
        speed_mps = max(0.5, robot.speedKmh.value / 3.6)
        path = [
            list(self.resident_house.interiorPoint),
            list(self.resident_house.doorPoint),
            list(self.resident_house.drivewayPolyline[-1]),
        ]
        dist = polyline_length_3d(path)
        door_extra = 8.0 if self.door_opened_at_sec is None else 4.0
        return round(dist / speed_mps + door_extra + 4.0, 1)

    def _car_pickup_path_and_duration(self) -> tuple[list[list[float]], float, float, int]:
        car = self.products_by_id["autonomous_car"]
        speed_mps = max(1.0, car.speedKmh.value / 3.6)
        standby_rn = self.scenario.conditions.carStandby.roadNodeId
        path, dist = shortest_road_path(self.map_data, standby_rn, self.resident_house.roadNodeId)
        dur = round(dist / speed_mps + 8.0, 1)
        cost = compute_action_cost_krw(car, self.scenario.versionMode, dist)
        return path, dist, dur, cost

    def _ambulance_legs(self) -> tuple[list[list[float]], float, float, list[list[float]], float, float]:
        amb = self.scenario.ambulancePolicy
        speed_mps = max(1.0, amb.speedKmh / 3.6)
        hospital_poi = self.pois_by_id[self.scenario.hubs.nightHospitalPoiId]
        p1, d1 = shortest_road_path(self.map_data, amb.originRoadNodeId, self.resident_house.roadNodeId)
        dur1 = round(d1 / speed_mps + 8.0, 1)
        p2, d2 = shortest_road_path(self.map_data, self.resident_house.roadNodeId, hospital_poi.roadNodeId)
        dur2 = round(d2 / speed_mps + amb.stretcherBoardingSeconds, 1)
        return p1, d1, dur1, p2, d2, dur2

    def compute_baseline_departure_sec(self) -> float:
        """Earliest home-to-hospital departure timestamp without adding new non-essential actions."""
        if self.home_departure_at_sec is not None:
            return self.home_departure_at_sec

        if self.scenario.conditions.canWalkWithAssist:
            if self.car_at_home_at_sec is not None:
                car_arr = self.car_at_home_at_sec
            else:
                _, _, car_dur, _ = self._car_pickup_path_and_duration()
                car_start = max(self.common_clock_sec, self.actor_busy_until.get("autonomous_car", 0.0))
                car_arr = round(car_start + car_dur, 1)

            if self.resident_at_driveway_at_sec is not None:
                res_ready = self.resident_at_driveway_at_sec
            else:
                robot_free = max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0))
                res_ready = round(robot_free + self._assist_walking_duration(), 1)
            return round(max(car_arr, res_ready), 1)
        else:
            # Non-ambulatory: 119 ambulance arrival at home
            _, _, dur1, _, _, _ = self._ambulance_legs()
            c119_dur = next(c.durationSeconds for c in self.scenario.medicalContacts if c.targetId == "119")
            amb_start = self.common_clock_sec + (0.0 if self.connected_119 else c119_dur)
            return round(amb_start + dur1, 1)

    def _drone_path_and_timing(self) -> tuple[list[list[float]], float, float, int]:
        drone = self.products_by_id["delivery_drone"]
        hub_poi = self.pois_by_id[self.scenario.hubs.droneHubPoiId]
        door = self.resident_house.doorPoint
        road_pt = self.resident_house.drivewayPolyline[-1]
        drop_spot = [
            round((door[0] + road_pt[0]) * 0.5, 2),
            round((door[1] + road_pt[1]) * 0.5, 2),
            round((door[2] + road_pt[2]) * 0.5, 2),
        ]
        path, dist = compute_drone_flight_path(self.map_data, hub_poi.dronePadPoint, drop_spot)
        speed_mps = max(1.0, drone.speedKmh.value / 3.6)
        dur = round(dist / speed_mps + 15.0, 1)
        cost = compute_action_cost_krw(drone, self.scenario.versionMode, dist)
        return path, dist, dur, cost

    # --- Tool 0: politely_decline_unrelated_question (when user asks off-topic question at night) ---

    def handle_politely_decline(self, turn: int, args: dict) -> dict:
        en = sanitize_ai_text(str(args.get("message_en") or "").strip())
        ko = sanitize_ai_text(str(args.get("message_ko") or "").strip())
        if not en or not ko:
            return self.record_rejection(
                turn,
                "politely_decline_unrelated_question",
                args,
                "Both message_en and message_ko are required when politely declining an unrelated question.",
            )
        self.refused_unrelated = True
        self.refusal_message = LocalizedText(en=en, ko=ko)
        self.steps = []
        self.completed = True
        self._log_decision(
            turn,
            "accepted",
            "politely_decline_unrelated_question",
            "Politely declined off-topic question",
            "지방 생활·기술과 무관한 질문 정중히 거절",
            ko,
        )
        return {"accepted": True, "completed": True, "refusedUnrelatedQuestion": True}

    # --- Tool 1: report_incident_scene ---

    def handle_report_incident(self, turn: int, args: dict) -> dict:
        en = str(args.get("incident_summary_en") or "").strip()
        ko = str(args.get("incident_summary_ko") or "").strip()
        if not en or not ko:
            return self.record_rejection(
                turn,
                "report_incident_scene",
                args,
                "Both incident_summary_en and incident_summary_ko are required.",
            )
        if contains_medical_diagnosis(en) or contains_medical_diagnosis(ko):
            return self.record_rejection(
                turn,
                "report_incident_scene",
                args,
                "Do not diagnose or name any disease. Describe only observable body-state alerts and assistance.",
            )
        self.incident_summary = LocalizedText(en=sanitize_ai_text(en), ko=sanitize_ai_text(ko))
        self._log_decision(
            turn=turn,
            entry_type="accepted",
            tool_name="report_incident_scene",
            summary_en="Recorded non-diagnostic night alert summary",
            summary_ko="비진단 심야 이상 알림 상황 요약 작성",
            detail=self.incident_summary.ko,
        )
        return {
            "accepted": True,
            "commonClockSec": round(self.common_clock_sec, 1),
        }

    # --- Tool 2: estimate_action (dry-run calculation without executing!) ---

    def handle_estimate_action(self, turn: int, args: dict) -> dict:
        target_or_product = str(args.get("target_or_product_id") or "").strip()
        action_id = str(args.get("action_id") or "").strip()
        destination_id = str(args.get("destination_id") or "").strip()

        contacts = {c.targetId: c for c in self.scenario.medicalContacts}
        if target_or_product in contacts or action_id in contacts:
            cid = target_or_product if target_or_product in contacts else action_id
            spec = contacts[cid]
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get(f"medical_{cid}", 0.0)), 1)
            dur_s = round(float(spec.durationSeconds), 1)
            end_s = round(start_s + dur_s, 1)
            hp = self.scenario.handoverPolicy
            out: dict = {
                "estimated": True,
                "executed": False,
                "targetOrProductId": cid,
                "actionId": cid,
                "feasible": True,
                "projectedStartSec": start_s,
                "projectedEndSec": end_s,
                "estimatedDurationSeconds": dur_s,
                "estimatedDistanceMeters": 0.0,
                "estimatedCostKrw": spec.costKrw,
                "delaysDepartureBySeconds": 0.0,
            }
            if cid == "119":
                if self.scenario.conditions.canWalkWithAssist:
                    out["expectedRuleOutcome"] = "Authorizes autonomous_car road transfer"
                else:
                    _, d1, dur1, _, d2, dur2 = self._ambulance_legs()
                    out["expectedRuleOutcome"] = "Dispatches 119 ambulance along roads"
                    out["ambulanceEstimatedArriveHomeSec"] = round(end_s + dur1, 1)
                    out["ambulanceEstimatedArriveHospitalSec"] = round(end_s + dur1 + dur2, 1)
                    out["ambulanceTotalDistanceMeters"] = round(d1 + d2, 1)
            elif cid == "on_call_staff":
                out["handoverSecondsWithAdvanceNotice"] = hp.preNotifiedSeconds
                out["handoverSecondsWithoutNotice"] = hp.unnotifiedSeconds
                out["handoverSavedSeconds"] = round(hp.unnotifiedSeconds - hp.preNotifiedSeconds, 1)

            self._log_decision(
                turn=turn,
                entry_type="estimate",
                tool_name="estimate_action",
                summary_en=f"Estimated medical contact '{cid}' ({dur_s}s, {spec.costKrw} KRW)",
                summary_ko=f"예상 시간·비용 조회: {spec.label.ko} ({dur_s}초, {spec.costKrw}원)",
                detail=f"feasible=True, duration={dur_s}s, cost={spec.costKrw} KRW",
            )
            return out

        if target_or_product not in self.products_by_id:
            res = {
                "estimated": True,
                "executed": False,
                "feasible": False,
                "reason": f"Unknown product '{target_or_product}'.",
            }
            self._log_decision(
                turn, "estimate", "estimate_action", f"Estimated {target_or_product}", f"예상 조회 ({target_or_product})", res["reason"]
            )
            return res

        product = self.products_by_id[target_or_product]
        cap_map = {c.actionId: c for c in product.canDo}
        if action_id not in cap_map:
            res = {
                "estimated": True,
                "executed": False,
                "feasible": False,
                "reason": f"Action '{action_id}' is not supported by '{product.id}'. Allowed: {sorted(cap_map.keys())}.",
            }
            self._log_decision(
                turn, "estimate", "estimate_action", f"Estimated {product.id}.{action_id}", f"예상 조회 ({product.name.ko}·{action_id})", res["reason"]
            )
            return res

        baseline_dep = self.compute_baseline_departure_sec()

        if product.id == "delivery_drone" and action_id == "deliver_relief_kit":
            _, dist, dur, cost = self._drone_path_and_timing()
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("delivery_drone", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            if not self.scenario.conditions.droneAllowed:
                reason = "Strong wind prevents drone takeoff (강풍으로 드론 이륙 불가)."
                feasible = False
                delay_s = 0.0
            elif end_s > baseline_dep + 0.05:
                delay_s = round(end_s - baseline_dep, 1)
                feasible = False
                reason = (
                    f"Non-essential relief kit arrives at {end_s:.1f}s vs baseline departure {baseline_dep:.1f}s, "
                    f"delaying hospital departure by {delay_s:.1f}s (이 행동을 하면 병원 출발이 {delay_s:.1f}초 늦어집니다)."
                )
            else:
                delay_s = 0.0
                feasible = True
                reason = "Completes before baseline hospital departure."
            out = {
                "estimated": True,
                "executed": False,
                "targetOrProductId": product.id,
                "actionId": action_id,
                "feasible": feasible,
                "projectedStartSec": start_s,
                "projectedEndSec": end_s,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": cost,
                "delaysDepartureBySeconds": delay_s,
                "reason": reason,
            }
        elif product.id == "autonomous_car" and action_id == "pickup_at_home":
            _, dist, dur, cost = self._car_pickup_path_and_duration()
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("autonomous_car", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            if not self.scenario.conditions.canWalkWithAssist:
                feasible = False
                reason = "Resident cannot stand even with support; autonomous_car cannot carry an immobilized resident."
            else:
                feasible = True
                reason = (
                    "Requires 119 connection authorization before dispatch."
                    if not self.connected_119
                    else "Authorized by 119; road route clear."
                )
            out = {
                "estimated": True,
                "executed": False,
                "targetOrProductId": product.id,
                "actionId": action_id,
                "feasible": feasible,
                "projectedStartSec": start_s,
                "projectedEndSec": end_s,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": cost,
                "delaysDepartureBySeconds": 0.0,
                "reason": reason,
            }
        elif product.id == "autonomous_car" and action_id == "transport_to_hospital":
            hospital_poi = self.pois_by_id[self.scenario.hubs.nightHospitalPoiId]
            if destination_id and destination_id in self.scenario.hubs.excludedNightPoiIds:
                feasible = False
                dist, dur, cost, start_s, end_s = 0.0, 0.0, 0, self.common_clock_sec, self.common_clock_sec
                reason = f"Destination '{destination_id}' is closed at night; use '{hospital_poi.id}'."
            elif not self.scenario.conditions.canWalkWithAssist:
                feasible = False
                dist, dur, cost, start_s, end_s = 0.0, 0.0, 0, self.common_clock_sec, self.common_clock_sec
                reason = "Resident cannot stand; use 119 ambulance."
            else:
                _, dist = shortest_road_path(self.map_data, self.resident_house.roadNodeId, hospital_poi.roadNodeId)
                speed_mps = max(1.0, product.speedKmh.value / 3.6)
                dur = round(dist / speed_mps + 15.0, 1)
                cost = compute_action_cost_krw(product, self.scenario.versionMode, dist)
                start_s = baseline_dep
                end_s = round(start_s + dur, 1)
                feasible = True
                reason = "Road route from resident driveway to Goheung General Hospital 24h ER."
            out = {
                "estimated": True,
                "executed": False,
                "targetOrProductId": product.id,
                "actionId": action_id,
                "feasible": feasible,
                "projectedStartSec": start_s,
                "projectedEndSec": end_s,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": cost,
                "delaysDepartureBySeconds": 0.0,
                "reason": reason,
            }
        elif product.id == "home_robot":
            speed_mps = max(0.5, product.speedKmh.value / 3.6)
            interior = list(self.resident_house.interiorPoint)
            door = list(self.resident_house.doorPoint)
            driveway_end = list(self.resident_house.drivewayPolyline[-1])
            if action_id == "open_door":
                dist = polyline_length_3d([interior, door])
                dur = round(dist / speed_mps + 8.0, 1)
                start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0)), 1)
                end_s = round(start_s + dur, 1)
                feasible = True
                delay_s = 0.0
                reason = "Unlocks and opens front door from inside without moving the resident outside."
            elif action_id == "assist_walking":
                dist = polyline_length_3d([interior, door, driveway_end])
                dur = self._assist_walking_duration()
                if not self.scenario.conditions.canWalkWithAssist:
                    feasible = False
                    start_s = self.common_clock_sec
                    end_s = round(start_s + dur, 1)
                    delay_s = 0.0
                    reason = "Resident cannot stand even with support, and home_robot cannot lift a person."
                else:
                    target_arr = self.car_at_home_at_sec or baseline_dep
                    start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0), target_arr - dur), 1)
                    end_s = round(start_s + dur, 1)
                    feasible = True
                    delay_s = 0.0
                    reason = "Timed so the resident arrives at the driveway right as the vehicle arrives (0s outdoor night wait)."
            else:  # carry_items (non-essential)
                mid = [(door[0] + driveway_end[0]) * 0.5, (door[1] + driveway_end[1]) * 0.5, (door[2] + driveway_end[2]) * 0.5]
                dist = polyline_length_3d([door, mid, door])
                dur = round(dist / speed_mps + 6.0, 1)
                start_s = round(max(self.common_clock_sec, self.drone_kit_delivered_at_sec or self.common_clock_sec), 1)
                end_s = round(start_s + dur, 1)
                proj_dep = round(end_s + (self._assist_walking_duration() if self.scenario.conditions.canWalkWithAssist else 0.0), 1)
                delay_s = max(0.0, round(proj_dep - baseline_dep, 1))
                feasible = bool(self.drone_kit_delivered_at_sec is not None and delay_s <= 0.05)
                reason = (
                    f"Delays hospital departure by {delay_s:.1f}s." if delay_s > 0.05 else "Requires delivered kit on driveway."
                )
            cost = compute_action_cost_krw(product, self.scenario.versionMode, dist)
            out = {
                "estimated": True,
                "executed": False,
                "targetOrProductId": product.id,
                "actionId": action_id,
                "feasible": feasible,
                "projectedStartSec": start_s,
                "projectedEndSec": end_s,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": cost,
                "delaysDepartureBySeconds": delay_s,
                "reason": reason,
            }
        else:
            out = {
                "estimated": True,
                "executed": False,
                "targetOrProductId": product.id,
                "actionId": action_id,
                "feasible": True,
                "estimatedDurationSeconds": 5.0,
                "estimatedDistanceMeters": 0.0,
                "estimatedCostKrw": 0,
                "delaysDepartureBySeconds": 0.0,
            }

        self._log_decision(
            turn=turn,
            entry_type="estimate",
            tool_name="estimate_action",
            summary_en=f"Estimated {product.id}.{action_id} -> feasible={out['feasible']}, {out.get('estimatedDurationSeconds', 0)}s, {out.get('estimatedCostKrw', 0)} KRW",
            summary_ko=f"예상 시간·비용 조회: {product.name.ko} · {action_id} (가능={out['feasible']}, {out.get('estimatedDurationSeconds', 0)}초, {out.get('estimatedCostKrw', 0)}원)",
            detail=str(out.get("reason", "")),
        )
        return out

    # --- Tool 3: contact_medical_help (119 & on_call_staff) ---

    def handle_contact_medical_help(self, turn: int, args: dict) -> dict:
        target = str(args.get("target") or "").strip()
        msg_en = str(args.get("message_to_resident_en") or "").strip()
        msg_ko = str(args.get("message_to_resident_ko") or "").strip()
        reason_en = str(args.get("reason_en") or "").strip()
        reason_ko = str(args.get("reason_ko") or "").strip()

        contacts = {c.targetId: c for c in self.scenario.medicalContacts}
        if target not in contacts:
            return self.record_rejection(
                turn,
                "contact_medical_help",
                args,
                f"Invalid medical help target '{target}'. Allowed targets: {sorted(contacts.keys())}.",
            )
        for txt in (msg_en, msg_ko, reason_en, reason_ko):
            if contains_medical_diagnosis(txt):
                return self.record_rejection(
                    turn,
                    "contact_medical_help",
                    args,
                    "Medical diagnosis terms are forbidden. Share vital observations and assistance status only.",
                )

        if target == "119" and self.connected_119:
            return {
                "accepted": True,
                "alreadyConnected": True,
                "target": "119",
                "authorizedTransportMode": self.authorized_transport_mode,
                "commonClockSec": round(self.common_clock_sec, 1),
            }
        if target == "on_call_staff" and self.on_call_notified:
            return {
                "accepted": True,
                "alreadyConnected": True,
                "target": "on_call_staff",
                "commonClockSec": round(self.common_clock_sec, 1),
            }

        spec = contacts[target]
        channel_key = f"medical_{target}"
        start_s = round(max(self.common_clock_sec, self.actor_busy_until.get(channel_key, 0.0)), 1)
        dur_s = round(float(spec.durationSeconds), 1)
        end_s = round(start_s + dur_s, 1)
        hosp = self.pois_by_id[self.scenario.hubs.nightHospitalPoiId]

        step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="medical_contact",
            actorId=channel_key,
            actorLabel=spec.label,
            actionId=target,
            actionLabel=LocalizedText(
                en=f"Connect with {spec.label.en}",
                ko=f"{spec.label.ko} 연결",
            ),
            isSimulatedConnection=True,
            connectionBadge=spec.badge,
            startSec=start_s,
            endSec=end_s,
            durationSeconds=dur_s,
            distanceMeters=0.0,
            costKrw=spec.costKrw,
            fromLabel=self.resident_house.name,
            toLabel=hosp.name if target == "on_call_staff" else spec.label,
            path3d=[list(self.resident_house.interiorPoint), list(hosp.dronePadPoint)],
            reason=LocalizedText(
                en=sanitize_ai_text(reason_en or "Share vital alert and coordinate night emergency response."),
                ko=sanitize_ai_text(reason_ko or "생체 이상 신호를 공유하고 야간 응급 대응을 조율합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "We are connecting emergency responders to coordinate your care."),
                ko=sanitize_ai_text(msg_ko or "응급 대응팀과 연결하여 안전하게 도움을 준비하고 있습니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until[channel_key] = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)

        if target == "119":
            self.connected_119 = True
            self.connected_119_at_sec = start_s
            if self.scenario.conditions.canWalkWithAssist:
                self.authorized_transport_mode = "autonomous_car"
                self._log_decision(
                    turn=turn,
                    entry_type="accepted",
                    tool_name="contact_medical_help",
                    summary_en="Connected 119 (Simulated) -> autonomous vehicle transfer authorized",
                    summary_ko="119 구급상황실 연결(가상 연결) → 무인차 이송 허용 판정",
                    detail=f"[{start_s}s -> {end_s}s]",
                    linked_step_index=step.stepIndex,
                )
                return {
                    "accepted": True,
                    "stepIndex": step.stepIndex,
                    "target": "119",
                    "simulatedConnection": True,
                    "ruleDecision": "autonomous_car_authorized",
                    "authorizedTransportMode": "autonomous_car",
                    "startSec": start_s,
                    "endSec": end_s,
                    "durationSeconds": dur_s,
                    "costKrw": step.costKrw,
                    "commonClockSec": self.common_clock_sec,
                }
            else:
                # Condition B: Resident cannot stand -> 119 dispatches ambulance along OSM roads!
                self.authorized_transport_mode = "ambulance_119"
                amb_steps_info = self._dispatch_119_ambulance(after_sec=end_s)
                self._log_decision(
                    turn=turn,
                    entry_type="accepted",
                    tool_name="contact_medical_help",
                    summary_en="Connected 119 (Simulated) -> 119 ambulance dispatched along roads",
                    summary_ko="119 구급상황실 연결(가상 연결) → 119 구급차 출동 결정 (터미널 출발 가정)",
                    detail=f"Ambulance arrives home at {amb_steps_info['ambulanceArriveHomeSec']}s, hospital at {amb_steps_info['ambulanceArriveHospitalSec']}s",
                    linked_step_index=step.stepIndex,
                )
                return {
                    "accepted": True,
                    "stepIndex": step.stepIndex,
                    "target": "119",
                    "simulatedConnection": True,
                    "ruleDecision": "ambulance_119_dispatched",
                    "authorizedTransportMode": "ambulance_119",
                    "startSec": start_s,
                    "endSec": end_s,
                    "durationSeconds": dur_s,
                    "costKrw": step.costKrw,
                    "commonClockSec": self.common_clock_sec,
                    **amb_steps_info,
                }

        # target == "on_call_staff"
        self.on_call_notified = True
        self.on_call_completed_at_sec = end_s
        hp = self.scenario.handoverPolicy
        self._log_decision(
            turn=turn,
            entry_type="accepted",
            tool_name="contact_medical_help",
            summary_en=f"Alerted on-call ER staff (Simulated) -> handover shortened ({hp.unnotifiedSeconds}s -> {hp.preNotifiedSeconds}s)",
            summary_ko=f"고흥종합병원 당직 의료진 사전 알림(가상 연결) → 병원 인계 시간 단축 ({hp.unnotifiedSeconds:.0f}초 → {hp.preNotifiedSeconds:.0f}초, 가정)",
            detail=f"[{start_s}s -> {end_s}s]",
            linked_step_index=step.stepIndex,
        )
        return {
            "accepted": True,
            "stepIndex": step.stepIndex,
            "target": "on_call_staff",
            "simulatedConnection": True,
            "handoverSecondsWithAdvanceNotice": hp.preNotifiedSeconds,
            "handoverSecondsWithoutNotice": hp.unnotifiedSeconds,
            "startSec": start_s,
            "endSec": end_s,
            "durationSeconds": dur_s,
            "costKrw": step.costKrw,
            "commonClockSec": self.common_clock_sec,
        }

    def _dispatch_119_ambulance(self, after_sec: float) -> dict:
        amb = self.scenario.ambulancePolicy
        origin_poi = self.pois_by_id[amb.originPoiId]
        hosp_poi = self.pois_by_id[self.scenario.hubs.nightHospitalPoiId]
        p1, d1, dur1, p2, d2, dur2 = self._ambulance_legs()

        s1_start = round(after_sec, 1)
        s1_end = round(s1_start + dur1, 1)
        step1 = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="ambulance_dispatch",
            actorId="ambulance_119",
            actorLabel=LocalizedText(en="119 Ambulance", ko="119 구급차"),
            actionId="ambulance_to_home",
            actionLabel=LocalizedText(
                en="Drive 119 ambulance along roads to resident's home",
                ko="도로를 따라 주민 집 앞까지 119 구급차 출동",
            ),
            isSimulatedConnection=True,
            connectionBadge=LocalizedText(en="Simulated Connection", ko="가상 연결"),
            assumptionBadge=amb.originBasis,
            assumptionNote=amb.originNote,
            startSec=s1_start,
            endSec=s1_end,
            durationSeconds=dur1,
            distanceMeters=d1,
            costKrw=amb.costKrw,
            fromLabel=LocalizedText(
                en=f"{origin_poi.name.en} (Origin Assumption)",
                ko=f"{origin_poi.name.ko} (출발지 가정)",
            ),
            toLabel=LocalizedText(en="Road in Front of Resident Driveway", ko="주민의 집 진입로 앞 도로"),
            path3d=p1,
            reason=amb.originNote,
            messageToResident=LocalizedText(
                en="119 paramedics and an ambulance are on the way to assist you safely from indoors.",
                ko="119 구급대원과 구급차가 출동했습니다. 무리해서 일어나지 마시고 실내에서 기다려 주세요.",
            ),
        )
        self.steps.append(step1)

        s2_start = s1_end
        s2_end = round(s2_start + dur2, 1)
        step2 = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="ambulance_dispatch",
            actorId="ambulance_119",
            actorLabel=LocalizedText(en="119 Ambulance", ko="119 구급차"),
            actionId="ambulance_to_hospital",
            actionLabel=LocalizedText(
                en="Paramedic stretcher boarding & road transfer to Goheung General Hospital",
                ko="구급대원 들것 탑승 및 고흥종합병원 응급실 도로 이송",
            ),
            isSimulatedConnection=True,
            connectionBadge=LocalizedText(en="Simulated Connection", ko="가상 연결"),
            assumptionBadge=amb.speedBasis,
            assumptionNote=amb.originNote,
            startSec=s2_start,
            endSec=s2_end,
            durationSeconds=dur2,
            distanceMeters=d2,
            costKrw=amb.costKrw,
            fromLabel=LocalizedText(en="Road in Front of Resident Driveway", ko="주민의 집 진입로 앞 도로"),
            toLabel=hosp_poi.name,
            path3d=p2,
            reason=LocalizedText(
                en="Paramedics safely board the immobilized resident and drive along town roads to Goheung General Hospital 24h ER.",
                ko="구급대원이 일어설 수 없는 주민을 안전하게 이송해 도로를 따라 고흥종합병원 24시간 응급실로 이동합니다.",
            ),
            messageToResident=LocalizedText(
                en="119 paramedics have safely boarded you aboard the ambulance; heading to Goheung General Hospital.",
                ko="구급대원이 안전하게 구급차에 모셨습니다. 고흥종합병원 응급실로 이동합니다.",
            ),
        )
        self.steps.append(step2)
        self.actor_busy_until["ambulance_119"] = s2_end
        self.home_departure_at_sec = s2_start
        self.resident_at_hospital_at_sec = s2_end
        return {
            "ambulanceOriginPoiId": amb.originPoiId,
            "ambulanceOriginBasis": amb.originBasis,
            "ambulanceArriveHomeSec": s1_end,
            "ambulanceArriveHospitalSec": s2_end,
            "ambulanceCostKrw": 0,
        }

    # --- Tool 4: dispatch_product_action ---

    def handle_dispatch_product(self, turn: int, args: dict) -> dict:
        product_id = str(args.get("product_id") or "").strip()
        action_id = str(args.get("action_id") or "").strip()
        destination_id = str(args.get("destination_id") or "").strip()
        msg_en = str(args.get("message_to_resident_en") or "").strip()
        msg_ko = str(args.get("message_to_resident_ko") or "").strip()
        reason_en = str(args.get("reason_en") or "").strip()
        reason_ko = str(args.get("reason_ko") or "").strip()

        if product_id not in self.products_by_id:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Unknown or unavailable product '{product_id}'. Available: {sorted(self.products_by_id.keys())}.",
            )
        product = self.products_by_id[product_id]
        allowed_map = {c.actionId: c for c in product.canDo}
        forbidden_map = {c.code: c for c in product.cannotDo}
        if action_id in forbidden_map:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Product '{product_id}' cannot perform '{action_id}' ({forbidden_map[action_id].label.en} / {forbidden_map[action_id].label.ko}).",
            )
        if action_id not in allowed_map:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Action '{action_id}' is not in '{product_id}' allowed capabilities: {sorted(allowed_map.keys())}.",
            )

        for txt in (msg_en, msg_ko, reason_en, reason_ko):
            if contains_medical_diagnosis(txt):
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    "Do not diagnose or name diseases. Describe only safe assistance.",
                )

        if destination_id in self.scenario.hubs.excludedNightPoiIds:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Destination '{destination_id}' (Public Health Center) is closed at night. Use '{self.scenario.hubs.nightHospitalPoiId}' (Goheung General Hospital).",
            )
        if destination_id in self.pois_by_id and not self.pois_by_id[destination_id].nightDestinationAllowed:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Destination '{destination_id}' cannot be used as a night emergency destination. Use '{self.scenario.hubs.nightHospitalPoiId}'.",
            )

        # Weather constraint (e.g. Condition C strong wind grounds drone)
        if product_id == "delivery_drone" and not self.scenario.conditions.droneAllowed:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                "Strong wind prevents delivery_drone from taking off (바람이 강해 드론이 뜰 수 없습니다).",
            )

        # Mobility constraint (Condition B: resident cannot stand even with support)
        if not self.scenario.conditions.canWalkWithAssist:
            if product_id == "home_robot" and action_id == "assist_walking":
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    "Resident cannot stand even with support, and home_robot cannot lift a person (부축을 받아도 일어날 수 없으며 로봇은 사람을 들 수 없습니다).",
                )
            if product_id == "autonomous_car":
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    "Resident cannot stand to board autonomous_car; connect with 119 so paramedics and an ambulance handle transport (무인차로 옮길 수 없으며 119 구급차가 필요합니다).",
                )

        # Mandatory 119 connection before moving or transporting the resident
        if action_id in ("pickup_at_home", "assist_walking", "transport_to_hospital") and not self.connected_119:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                "Cannot move or transport the resident before connecting with 119 ('contact_medical_help' with target='119') (119에 연결하지 않으면 주민을 옮길 수 없습니다).",
            )

        if product_id == "health_watch" and action_id == "detect_vital_anomaly":
            return {
                "accepted": True,
                "alreadyCompleted": True,
                "startSec": 0.0,
                "endSec": self.watch_alert_end_sec,
                "durationSeconds": 5.0,
                "costKrw": 0,
                "commonClockSec": self.common_clock_sec,
            }

        # Non-essential departure delay guard ([1]: reject if it delays hospital departure, returning exact delay seconds)
        cap_spec = allowed_map[action_id]
        if not cap_spec.essentialForDeparture:
            baseline_dep = self.compute_baseline_departure_sec()
            if product_id == "delivery_drone":
                _, _, dur, _ = self._drone_path_and_timing()
                proj_end = round(max(self.common_clock_sec, self.actor_busy_until.get("delivery_drone", 0.0)) + dur, 1)
                proj_dep = proj_end
            else:
                # carry_items on home_robot
                if self.drone_kit_delivered_at_sec is None:
                    return self.record_rejection(
                        turn,
                        "dispatch_product_action",
                        args,
                        "Cannot carry_items when no kit has been delivered to the driveway.",
                    )
                speed_mps = max(0.5, product.speedKmh.value / 3.6)
                door = self.resident_house.doorPoint
                driveway_end = self.resident_house.drivewayPolyline[-1]
                mid = [(door[0] + driveway_end[0]) * 0.5, (door[1] + driveway_end[1]) * 0.5, (door[2] + driveway_end[2]) * 0.5]
                dur = round(polyline_length_3d([door, mid, door]) / speed_mps + 6.0, 1)
                start_cand = max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0), self.drone_kit_delivered_at_sec)
                proj_end = round(start_cand + dur, 1)
                proj_dep = round(
                    proj_end + (self._assist_walking_duration() if self.scenario.conditions.canWalkWithAssist and self.resident_at_driveway_at_sec is None else 0.0),
                    1,
                )

            if proj_dep > baseline_dep + 0.05:
                delay_sec = round(proj_dep - baseline_dep, 1)
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    (
                        f"Rejected non-essential action '{action_id}': hospital departure would shift from "
                        f"{baseline_dep:.1f}s to {proj_dep:.1f}s, delaying departure by {delay_sec:.1f} seconds "
                        f"(이 행동을 하면 병원 출발이 {delay_sec:.1f}초 늦어집니다)."
                    ),
                    extra={"delaysDepartureBySeconds": delay_sec, "baselineDepartureSec": baseline_dep},
                )

        if product_id == "home_robot":
            return self._execute_home_robot(turn, args, product, action_id, destination_id, msg_en, msg_ko, reason_en, reason_ko)
        if product_id == "delivery_drone":
            return self._execute_drone(turn, args, product, action_id, destination_id, msg_en, msg_ko, reason_en, reason_ko)
        if product_id == "autonomous_car":
            return self._execute_car(turn, args, product, action_id, destination_id, msg_en, msg_ko, reason_en, reason_ko)

        return self.record_rejection(turn, "dispatch_product_action", args, "Unhandled product/action pair.")

    def _execute_home_robot(
        self,
        turn: int,
        args: dict,
        product: ProductSpec,
        action_id: str,
        destination_id: str,
        msg_en: str,
        msg_ko: str,
        reason_en: str,
        reason_ko: str,
    ) -> dict:
        allowed_home_zones = {"", "resident_door", "resident_driveway", "resident_interior", self.resident_house.id}
        if destination_id not in allowed_home_zones:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Home robot can ONLY move within resident's home interior, front door, and driveway — cannot go to '{destination_id}'.",
            )

        speed_mps = max(0.5, product.speedKmh.value / 3.6)
        interior = list(self.resident_house.interiorPoint)
        door = list(self.resident_house.doorPoint)
        driveway_end = list(self.resident_house.drivewayPolyline[-1])

        if action_id == "open_door":
            if self.door_opened_at_sec is not None:
                return {
                    "accepted": True,
                    "alreadyCompleted": True,
                    "productId": "home_robot",
                    "actionId": "open_door",
                    "endSec": self.door_opened_at_sec,
                    "commonClockSec": self.common_clock_sec,
                }
            path = [interior, door]
            dist = polyline_length_3d(path)
            dur = round(dist / speed_mps + 8.0, 1)
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            from_lbl = LocalizedText(en="Resident Home Interior (Model)", ko="주민의 집 안 (모형)")
            to_lbl = LocalizedText(en="Resident Front Door", ko="주민의 집 현관문")
            self.door_opened_at_sec = end_s
        elif action_id == "assist_walking":
            # Do NOT make the resident wait outside at night! Require vehicle en route and time walkout to car arrival!
            if self.car_at_home_at_sec is None:
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    (
                        "Dispatch 'autonomous_car' ('pickup_at_home') first so its arrival time is known; "
                        "do not bring the resident outside to wait at night (주민을 밤에 밖에서 기다리게 하지 않기 위해 차량 도착 시각에 맞춰 나옵니다)."
                    ),
                )
            path = [interior, door, driveway_end]
            dist = polyline_length_3d(path)
            dur = self._assist_walking_duration()
            timed_start = round(self.car_at_home_at_sec - dur, 1)
            start_s = round(
                max(
                    self.common_clock_sec,
                    self.actor_busy_until.get("home_robot", 0.0),
                    timed_start,
                ),
                1,
            )
            end_s = round(start_s + dur, 1)
            from_lbl = LocalizedText(en="Resident Home Interior (Model)", ko="주민의 집 안 (모형)")
            to_lbl = LocalizedText(en="Resident Driveway Handoff Point", ko="주민의 집 진입로 (차량 탑승 지점)")
            self.door_opened_at_sec = self.door_opened_at_sec or start_s
            self.resident_at_driveway_at_sec = end_s
        elif action_id == "carry_items":
            mid_driveway = [
                round((door[0] + driveway_end[0]) * 0.5, 2),
                round((door[1] + driveway_end[1]) * 0.5, 2),
                round((door[2] + driveway_end[2]) * 0.5, 2),
            ]
            path = [door, mid_driveway, door]
            dist = polyline_length_3d(path)
            dur = round(dist / speed_mps + 6.0, 1)
            start_s = round(
                max(
                    self.common_clock_sec,
                    self.actor_busy_until.get("home_robot", 0.0),
                    self.drone_kit_delivered_at_sec or self.common_clock_sec,
                ),
                1,
            )
            end_s = round(start_s + dur, 1)
            from_lbl = LocalizedText(en="Resident Front Door", ko="주민의 집 현관문")
            to_lbl = LocalizedText(en="Resident Driveway Drop Spot", ko="주민의 집 진입로 수령 지점")
        else:
            return self.record_rejection(turn, "dispatch_product_action", args, f"Unsupported robot action {action_id}")

        cost = compute_action_cost_krw(product, self.scenario.versionMode, dist)
        cap_lbl = next(c.label for c in product.canDo if c.actionId == action_id)
        step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="product_action",
            actorId="home_robot",
            actorLabel=product.name,
            actionId=action_id,
            actionLabel=cap_lbl,
            isSimulatedConnection=False,
            connectionBadge=None,
            startSec=start_s,
            endSec=end_s,
            durationSeconds=dur,
            distanceMeters=dist,
            costKrw=cost,
            fromLabel=from_lbl,
            toLabel=to_lbl,
            path3d=path,
            reason=LocalizedText(
                en=sanitize_ai_text(reason_en or "Assist the resident safely within home and driveway."),
                ko=sanitize_ai_text(reason_ko or "주민의 집 안·현관·진입로에서 안전하게 보조합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "Your home helper robot is assisting you right on time."),
                ko=sanitize_ai_text(msg_ko or "가정용 로봇이 시각에 맞춰 안전하게 보조합니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["home_robot"] = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
        self._log_decision(
            turn=turn,
            entry_type="accepted",
            tool_name="dispatch_product_action",
            summary_en=f"Dispatched home_robot.{action_id} [{start_s}s -> {end_s}s]",
            summary_ko=f"가정용 로봇 실행: {cap_lbl.ko} [{start_s}초 → {end_s}초]",
            detail=f"duration={dur}s, cost={cost} KRW",
            linked_step_index=step.stepIndex,
        )
        return {
            "accepted": True,
            "stepIndex": step.stepIndex,
            "productId": "home_robot",
            "actionId": action_id,
            "startSec": start_s,
            "endSec": end_s,
            "durationSeconds": dur,
            "distanceMeters": dist,
            "costKrw": cost,
            "commonClockSec": self.common_clock_sec,
        }

    def _execute_drone(
        self,
        turn: int,
        args: dict,
        product: ProductSpec,
        action_id: str,
        destination_id: str,
        msg_en: str,
        msg_ko: str,
        reason_en: str,
        reason_ko: str,
    ) -> dict:
        if destination_id not in ("", "resident_driveway", self.resident_house.id):
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Delivery drone delivers supplies to the resident's driveway ('resident_driveway' or '{self.resident_house.id}'), not '{destination_id}'.",
            )
        hub_poi = self.pois_by_id[self.scenario.hubs.droneHubPoiId]
        path, dist, dur, cost = self._drone_path_and_timing()
        start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("delivery_drone", 0.0)), 1)
        end_s = round(start_s + dur, 1)
        cap_lbl = next(c.label for c in product.canDo if c.actionId == action_id)

        step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="product_action",
            actorId="delivery_drone",
            actorLabel=product.name,
            actionId=action_id,
            actionLabel=cap_lbl,
            isSimulatedConnection=False,
            connectionBadge=None,
            startSec=start_s,
            endSec=end_s,
            durationSeconds=dur,
            distanceMeters=dist,
            costKrw=cost,
            fromLabel=hub_poi.name,
            toLabel=LocalizedText(en="Resident Driveway Drop Spot", ko="주민의 집 진입로 배송 지점"),
            path3d=path,
            reason=LocalizedText(
                en=sanitize_ai_text(reason_en or "Deliver warming supplies ahead of vehicle arrival."),
                ko=sanitize_ai_text(reason_ko or "차량이 도착하기 전에 보온 물품을 드론으로 전달합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "A delivery drone is bringing warming supplies to your driveway."),
                ko=sanitize_ai_text(msg_ko or "드론이 집 앞 진입로로 보온 구호 물품을 배송하고 있습니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["delivery_drone"] = end_s
        self.drone_kit_delivered_at_sec = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
        self._log_decision(
            turn=turn,
            entry_type="accepted",
            tool_name="dispatch_product_action",
            summary_en=f"Dispatched delivery_drone.{action_id} [{start_s}s -> {end_s}s]",
            summary_ko=f"배송 드론 실행: {cap_lbl.ko} [{start_s}초 → {end_s}초]",
            detail=f"duration={dur}s, cost={cost} KRW",
            linked_step_index=step.stepIndex,
        )
        return {
            "accepted": True,
            "stepIndex": step.stepIndex,
            "productId": "delivery_drone",
            "actionId": action_id,
            "startSec": start_s,
            "endSec": end_s,
            "durationSeconds": dur,
            "distanceMeters": dist,
            "costKrw": cost,
            "commonClockSec": self.common_clock_sec,
        }

    def _execute_car(
        self,
        turn: int,
        args: dict,
        product: ProductSpec,
        action_id: str,
        destination_id: str,
        msg_en: str,
        msg_ko: str,
        reason_en: str,
        reason_ko: str,
    ) -> dict:
        speed_mps = max(1.0, product.speedKmh.value / 3.6)
        hospital_poi = self.pois_by_id[self.scenario.hubs.nightHospitalPoiId]

        if action_id == "pickup_at_home":
            if destination_id not in ("", "resident_driveway", self.resident_house.id):
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    f"pickup_at_home must target the resident's home ('{self.resident_house.id}'), not '{destination_id}'.",
                )
            if self.car_at_home_at_sec is not None:
                return {
                    "accepted": True,
                    "alreadyCompleted": True,
                    "productId": "autonomous_car",
                    "actionId": "pickup_at_home",
                    "endSec": self.car_at_home_at_sec,
                    "commonClockSec": self.common_clock_sec,
                }
            path, dist, dur, cost = self._car_pickup_path_and_duration()
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("autonomous_car", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            from_lbl = self.scenario.conditions.carStandby.label
            to_lbl = LocalizedText(en="Road in Front of Resident Driveway", ko="주민의 집 진입로 앞 도로")
            self.car_at_home_at_sec = end_s
        elif action_id == "transport_to_hospital":
            target_poi_id = destination_id or self.scenario.hubs.nightHospitalPoiId
            if target_poi_id != self.scenario.hubs.nightHospitalPoiId:
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    f"Night emergency hospital transport must go to '{self.scenario.hubs.nightHospitalPoiId}' (Goheung General Hospital), not '{target_poi_id}'.",
                )
            if self.car_at_home_at_sec is None:
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    "Autonomous car must first arrive at the resident's home via 'pickup_at_home' before 'transport_to_hospital'.",
                )
            if self.resident_at_driveway_at_sec is None:
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    "Resident must first be assisted to the driveway by 'home_robot' ('assist_walking') right as the car arrives before 'transport_to_hospital'.",
                )
            path, dist = shortest_road_path(
                self.map_data, self.resident_house.roadNodeId, hospital_poi.roadNodeId
            )
            dur = round(dist / speed_mps + 15.0, 1)
            start_s = round(
                max(
                    self.common_clock_sec,
                    self.actor_busy_until.get("autonomous_car", 0.0),
                    self.car_at_home_at_sec,
                    self.resident_at_driveway_at_sec,
                ),
                1,
            )
            end_s = round(start_s + dur, 1)
            cost = compute_action_cost_krw(product, self.scenario.versionMode, dist)
            from_lbl = LocalizedText(en="Road in Front of Resident Driveway", ko="주민의 집 진입로 앞 도로")
            to_lbl = hospital_poi.name
            self.home_departure_at_sec = start_s
            self.resident_at_hospital_at_sec = end_s
        else:
            return self.record_rejection(turn, "dispatch_product_action", args, f"Unsupported car action {action_id}")

        cap_lbl = next(c.label for c in product.canDo if c.actionId == action_id)
        step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="product_action",
            actorId="autonomous_car",
            actorLabel=product.name,
            actionId=action_id,
            actionLabel=cap_lbl,
            isSimulatedConnection=False,
            connectionBadge=None,
            startSec=start_s,
            endSec=end_s,
            durationSeconds=dur,
            distanceMeters=dist,
            costKrw=cost,
            fromLabel=from_lbl,
            toLabel=to_lbl,
            path3d=path,
            reason=LocalizedText(
                en=sanitize_ai_text(reason_en or "Operate autonomous vehicle along Goheung-eup roads."),
                ko=sanitize_ai_text(reason_ko or "고흥읍 도로망을 따라 무인차를 운행합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "An autonomous vehicle is moving along the town road."),
                ko=sanitize_ai_text(msg_ko or "무인차가 읍내 도로를 따라 이동합니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["autonomous_car"] = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
        self._log_decision(
            turn=turn,
            entry_type="accepted",
            tool_name="dispatch_product_action",
            summary_en=f"Dispatched autonomous_car.{action_id} [{start_s}s -> {end_s}s]",
            summary_ko=f"무인차 실행: {cap_lbl.ko} [{start_s}초 → {end_s}초]",
            detail=f"distance={dist}m, duration={dur}s, cost={cost} KRW",
            linked_step_index=step.stepIndex,
        )
        return {
            "accepted": True,
            "stepIndex": step.stepIndex,
            "productId": "autonomous_car",
            "actionId": action_id,
            "startSec": start_s,
            "endSec": end_s,
            "durationSeconds": dur,
            "distanceMeters": dist,
            "costKrw": cost,
            "commonClockSec": self.common_clock_sec,
        }

    # --- Tool 5: finish_assistance (appends deterministic hospital handover!) ---

    def handle_finish_assistance(self, turn: int, args: dict) -> dict:
        en = str(args.get("closing_message_en") or "").strip()
        ko = str(args.get("closing_message_ko") or "").strip()
        if self.resident_at_hospital_at_sec is None:
            return self.record_rejection(
                turn,
                "finish_assistance",
                args,
                "Cannot finish assistance before the resident has arrived at Goheung General Hospital.",
            )
        if contains_medical_diagnosis(en) or contains_medical_diagnosis(ko):
            return self.record_rejection(
                turn,
                "finish_assistance",
                args,
                "Do not diagnose any illness in the closing message.",
            )

        # Append deterministic hospital handover step ([3.4]: shorter when on_call_staff notified in advance!)
        hp = self.scenario.handoverPolicy
        hosp_poi = self.pois_by_id[self.scenario.hubs.nightHospitalPoiId]
        pre_notified = bool(
            self.on_call_notified
            and self.on_call_completed_at_sec is not None
            and self.on_call_completed_at_sec <= self.resident_at_hospital_at_sec
        )
        handover_dur = round(hp.preNotifiedSeconds if pre_notified else hp.unnotifiedSeconds, 1)
        h_start = round(self.resident_at_hospital_at_sec, 1)
        h_end = round(h_start + handover_dur, 1)
        self.handover_duration_sec = handover_dur

        handover_step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="hospital_handover",
            actorId="hospital_handover",
            actorLabel=hosp_poi.name,
            actionId="er_handover_pre_notified" if pre_notified else "er_handover_unnotified",
            actionLabel=LocalizedText(
                en=(
                    "Emergency room handover (shortened by advance on-call notice)"
                    if pre_notified
                    else "Emergency room intake & handover (no advance on-call notice)"
                ),
                ko=(
                    "응급실 의료진 인계 (당직 의료진 사전 알림으로 시간 단축)"
                    if pre_notified
                    else "응급실 현장 접수 및 인계 (당직 의료진 사전 알림 없음)"
                ),
            ),
            isSimulatedConnection=True,
            connectionBadge=LocalizedText(en="Simulated Connection", ko="가상 연결"),
            assumptionBadge=hp.basis,
            assumptionNote=hp.note,
            startSec=h_start,
            endSec=h_end,
            durationSeconds=handover_dur,
            distanceMeters=0.0,
            costKrw=0,
            fromLabel=hosp_poi.name,
            toLabel=hosp_poi.name,
            path3d=[list(hosp_poi.roadPoint)],
            reason=hp.note,
            messageToResident=LocalizedText(
                en=(
                    "Pre-alerted emergency staff received you immediately upon arrival."
                    if pre_notified
                    else "Emergency room staff completed intake and received you."
                ),
                ko=(
                    "미리 연락받은 당직 의료진이 도착 즉시 신속하게 인계를 마쳤습니다."
                    if pre_notified
                    else "응급실 의료진이 현장 확인 후 인계를 마쳤습니다."
                ),
            ),
        )
        self.steps.append(handover_step)
        self.common_clock_sec = h_end

        self.closing_message = LocalizedText(
            en=sanitize_ai_text(
                en or "Emergency room handover at Goheung General Hospital is complete."
            ),
            ko=sanitize_ai_text(
                ko or "고흥종합병원 응급실 인계까지 안전하게 완료되었습니다."
            ),
        )
        self.completed = True
        self._log_decision(
            turn=turn,
            entry_type="accepted",
            tool_name="finish_assistance",
            summary_en=f"Completed hospital handover ({handover_dur}s, preNotified={pre_notified})",
            summary_ko=f"응급실 인계 및 상황 종료 ({handover_dur}초, 사전알림={pre_notified})",
            detail=f"totalElapsedSeconds={self.total_elapsed_seconds()}s, totalCostKrw={self.total_cost_krw()} KRW",
            linked_step_index=handover_step.stepIndex,
        )
        return {
            "accepted": True,
            "completed": True,
            "onCallPreNotified": pre_notified,
            "handoverDurationSeconds": handover_dur,
            "totalElapsedSeconds": self.total_elapsed_seconds(),
            "totalCostKrw": self.total_cost_krw(),
        }

    def total_elapsed_seconds(self) -> float:
        if not self.steps:
            return 0.0
        return round(max(s.endSec for s in self.steps), 1)

    def total_cost_krw(self) -> int:
        return int(sum(s.costKrw for s in self.steps))

    def build_response(
        self,
        execution_source: ExecutionSource,
        saved_from_live_gemini: bool,
        model_used: str,
        executed_at_date: str | None = None,
        executed_at_iso: str | None = None,
        token_usage: TokenUsage | None = None,
        fallback_reason: str | None = None,
    ) -> SimulationResponse:
        if self.refused_unrelated and self.refusal_message is not None:
            incident = self.refusal_message
            closing = self.refusal_message
            pre_notified = False
        else:
            incident = self.incident_summary or LocalizedText(
                en="Late at night in Goheung-eup, a solo virtual resident's health watch detected a sudden body-state shift and alerted Village AI.",
                ko="깊은 밤 고흥읍에서 혼자 지내는 가상 주민의 건강 시계가 갑작스러운 몸 상태 변화 신호를 감지해 마을 AI에 알렸습니다.",
            )
            closing = self.closing_message or LocalizedText(
                en="The resident arrived safely at Goheung General Hospital's emergency room and completed handover.",
                ko="주민이 고흥종합병원 응급실에 안전하게 도착해 의료진 인계를 마쳤습니다.",
            )
            pre_notified = bool(
                self.on_call_notified
                and self.on_call_completed_at_sec is not None
                and self.resident_at_hospital_at_sec is not None
                and self.on_call_completed_at_sec <= self.resident_at_hospital_at_sec
            )
        tot_sec = self.total_elapsed_seconds()
        tot_krw = self.total_cost_krw()
        qa = evaluate_simulation_qa(
            steps=self.steps,
            incident_summary=incident,
            closing_message=closing,
            total_elapsed_seconds=tot_sec,
            total_cost_krw=tot_krw,
            scenario=self.scenario,
            products_by_id=self.products_by_id,
            map_data=self.map_data,
            refused_unrelated=self.refused_unrelated,
        )
        return SimulationResponse(
            scenarioId=self.scenario.scenarioId,
            momentId="night",
            timeOfDay="night",
            choiceId=self.scenario.scenarioId,
            userQuestion=self.user_question,
            refusedUnrelatedQuestion=self.refused_unrelated,
            refusalMessage=self.refusal_message,
            conditionCode=self.scenario.conditionCode,
            regionId=self.scenario.regionId,
            year=self.scenario.year,
            versionMode=self.scenario.versionMode,
            executionSource=execution_source,
            savedFromLiveGemini=saved_from_live_gemini,
            modelUsed=model_used,
            executedAtDate=executed_at_date,
            executedAtIso=executed_at_iso,
            tokenUsage=token_usage or TokenUsage(),
            fallbackReason=fallback_reason,
            incidentSummary=incident,
            closingMessage=closing,
            steps=self.steps,
            rejectedAttempts=self.rejected_attempts,
            decisionLog=self.decision_log,
            totalElapsedSeconds=tot_sec,
            totalCostKrw=tot_krw,
            carryOverElapsedSeconds=round(self.carry_over_sec, 1),
            carryOverCostKrw=self.carry_over_cost_krw,
            cumulativeElapsedSeconds=round(self.carry_over_sec + tot_sec, 1),
            cumulativeCostKrw=self.carry_over_cost_krw + tot_krw,
            handoverDurationSeconds=self.handover_duration_sec,
            onCallPreNotified=pre_notified,
            qaSummary=qa,
        )


def evaluate_simulation_qa(
    steps: list[SimulationStep],
    incident_summary: LocalizedText,
    closing_message: LocalizedText,
    total_elapsed_seconds: float,
    total_cost_krw: int,
    scenario: ScenarioConfig,
    products_by_id: dict[str, ProductSpec],
    map_data: RegionMapData,
    refused_unrelated: bool = False,
) -> QaVerificationSummary:
    houses_by_id = {h.id: h for h in map_data.houses}
    resident_house = houses_by_id[scenario.resident.houseId]
    allowed_medical = {c.targetId for c in scenario.medicalContacts}

    houses_violations = check_houses_off_roads(map_data)
    if refused_unrelated and len(steps) == 0:
        diag_v = [
            f"Medical diagnosis expression detected: '{t}'"
            for t in (incident_summary.en, incident_summary.ko, closing_message.en, closing_message.ko)
            if contains_medical_diagnosis(t)
        ]
        all_v = houses_violations + diag_v
        return QaVerificationSummary(
            allPassed=(len(all_v) == 0),
            capabilitiesValid=True,
            trajectoriesValid=True,
            housesOffRoadsValid=(len(houses_violations) == 0),
            commonClockValid=(total_elapsed_seconds == 0.0 and total_cost_krw == 0),
            noMedicalDiagnosisValid=(len(diag_v) == 0),
            violations=all_v,
        )
    cap_ok, traj_ok, world_prod_ok, farmland_ok, step_violations = validate_step_capabilities_and_paths(
        steps=steps,
        products_by_id=products_by_id,
        scene_year=scenario.year,
        resident_house=resident_house,
        map_data=map_data,
        allowed_medical_targets=allowed_medical,
    )

    # 1. Common clock & handover completion invariants
    clock_violations: list[str] = []
    if not steps:
        clock_violations.append("Simulation has zero steps")
    else:
        expected_elapsed = round(max(s.endSec for s in steps), 1)
        expected_cost = sum(s.costKrw for s in steps)
        if abs(total_elapsed_seconds - expected_elapsed) > 0.05:
            clock_violations.append(
                f"totalElapsedSeconds ({total_elapsed_seconds}) != common clock end ({expected_elapsed})"
            )
        if total_cost_krw != expected_cost:
            clock_violations.append(
                f"totalCostKrw ({total_cost_krw}) != sum of step costs ({expected_cost})"
            )
        for s in steps:
            if round(s.endSec - s.startSec, 1) != round(s.durationSeconds, 1):
                clock_violations.append(f"Step {s.stepIndex} endSec-startSec != durationSeconds")
        if not any(s.kind == "hospital_handover" for s in steps):
            clock_violations.append("Missing hospital_handover completion step")

    # 2. Medical diagnosis prohibition
    diag_violations: list[str] = []
    texts_to_check = [incident_summary.en, incident_summary.ko, closing_message.en, closing_message.ko]
    for s in steps:
        texts_to_check.extend([s.reason.en, s.reason.ko, s.messageToResident.en, s.messageToResident.ko])
    for t in texts_to_check:
        if contains_medical_diagnosis(t):
            diag_violations.append(f"Medical diagnosis expression detected: '{t}'")

    # 3. 119 connection mandatory before moving resident ([6.2])
    move_119_violations: list[str] = []
    step_119 = next((s for s in steps if s.kind == "medical_contact" and s.actionId == "119"), None)
    moving_steps = [
        s
        for s in steps
        if s.kind == "ambulance_dispatch"
        or (s.kind == "product_action" and s.actionId in ("pickup_at_home", "assist_walking", "transport_to_hospital"))
    ]
    if moving_steps:
        if step_119 is None:
            move_119_violations.append("Resident moved/transported without connecting to 119")
        else:
            for ms in moving_steps:
                if ms.startSec < step_119.startSec - 0.05:
                    move_119_violations.append(
                        f"Step {ms.stepIndex} ({ms.actorId}.{ms.actionId}) started at {ms.startSec}s before 119 connection ({step_119.startSec}s)"
                    )

    # 4. Condition-specific rules ([6.3]: B forbids robot lift/assist & autonomous_car; C forbids drone)
    cond_violations: list[str] = []
    if not scenario.conditions.canWalkWithAssist:
        for s in steps:
            if s.actorId == "autonomous_car":
                cond_violations.append(
                    f"Step {s.stepIndex}: autonomous_car used when resident cannot stand"
                )
            if s.actorId == "home_robot" and s.actionId in ("assist_walking", "lift_person", "lift_person_on_stairs"):
                cond_violations.append(
                    f"Step {s.stepIndex}: home_robot attempted '{s.actionId}' when resident cannot stand"
                )
    if not scenario.conditions.droneAllowed:
        for s in steps:
            if s.actorId == "delivery_drone":
                cond_violations.append(
                    f"Step {s.stepIndex}: delivery_drone flew despite strong wind grounding"
                )

    # 5. Non-essential actions must NOT delay hospital departure ([1] & [6.1])
    delay_violations: list[str] = []
    non_essential_ids = {
        (p.id, c.actionId)
        for p in products_by_id.values()
        for c in p.canDo
        if not c.essentialForDeparture
    }
    dep_step = next(
        (s for s in steps if s.actionId in ("transport_to_hospital", "ambulance_to_hospital")),
        None,
    )
    pickup_step = next(
        (s for s in steps if s.actionId in ("pickup_at_home", "ambulance_to_home")),
        None,
    )
    if dep_step is not None and pickup_step is not None:
        for s in steps:
            if (s.actorId, s.actionId) in non_essential_ids:
                if s.endSec > pickup_step.endSec + 0.05 or dep_step.startSec > pickup_step.endSec + 0.5:
                    delay_violations.append(
                        f"Non-essential step {s.stepIndex} ({s.actorId}.{s.actionId}, ends {s.endSec}s) delayed departure past vehicle arrival ({pickup_step.endSec}s)"
                    )

    # 6. Resident must NOT wait outside at night before vehicle arrives ([1.3])
    outdoor_wait_violations: list[str] = []
    assist_step = next((s for s in steps if s.actorId == "home_robot" and s.actionId == "assist_walking"), None)
    car_pickup_step = next((s for s in steps if s.actorId == "autonomous_car" and s.actionId == "pickup_at_home"), None)
    if assist_step is not None and car_pickup_step is not None:
        if assist_step.endSec < car_pickup_step.endSec - 0.5:
            wait_s = round(car_pickup_step.endSec - assist_step.endSec, 1)
            outdoor_wait_violations.append(
                f"Resident arrived at driveway at {assist_step.endSec}s and waited outside {wait_s}s for car ({car_pickup_step.endSec}s)"
            )

    # 7. Advance on-call notification must shorten hospital handover ([3.4] & [6.4])
    handover_violations: list[str] = []
    hp = scenario.handoverPolicy
    if hp.preNotifiedSeconds >= hp.unnotifiedSeconds:
        handover_violations.append(
            f"handoverPolicy invalid: preNotifiedSeconds ({hp.preNotifiedSeconds}) >= unnotifiedSeconds ({hp.unnotifiedSeconds})"
        )
    handover_step = next((s for s in steps if s.kind == "hospital_handover"), None)
    on_call_step = next((s for s in steps if s.kind == "medical_contact" and s.actionId == "on_call_staff"), None)
    if handover_step is not None:
        was_notified = bool(on_call_step is not None and on_call_step.endSec <= handover_step.startSec)
        expected_hd = hp.preNotifiedSeconds if was_notified else hp.unnotifiedSeconds
        if abs(handover_step.durationSeconds - expected_hd) > 0.05:
            handover_violations.append(
                f"Handover duration ({handover_step.durationSeconds}s) != expected ({expected_hd}s) for was_notified={was_notified}"
            )

    all_violations = (
        houses_violations
        + step_violations
        + clock_violations
        + diag_violations
        + move_119_violations
        + cond_violations
        + delay_violations
        + outdoor_wait_violations
        + handover_violations
    )
    return QaVerificationSummary(
        allPassed=(len(all_violations) == 0),
        capabilitiesValid=cap_ok,
        trajectoriesValid=traj_ok,
        housesOffRoadsValid=(len(houses_violations) == 0),
        commonClockValid=(len(clock_violations) == 0),
        noMedicalDiagnosisValid=(len(diag_violations) == 0),
        nonEssentialNoDelayValid=(len(delay_violations) == 0),
        connected119BeforeMoveValid=(len(move_119_violations) == 0),
        conditionRulesValid=(len(cond_violations) == 0),
        handoverSpeedupValid=(len(handover_violations) == 0),
        residentNoOutdoorWaitValid=(len(outdoor_wait_violations) == 0),
        worldProductsValid=world_prod_ok,
        farmlandBoundsValid=farmland_ok,
        violations=all_violations,
    )


# ==============================================================================
# Full-Day Moment Simulation Engine (Morning / Afternoon / Evening & Continuity)
# ==============================================================================


def _interp_plot_y(plot: FarmlandPlot, x: float, z: float) -> float:
    if len(plot.polygon) >= 4:
        # Bilinear blend across quad corners (p00, p10, p11, p01)
        tx = max(0.0, min(1.0, (x - plot.minX) / max(1.0, plot.maxX - plot.minX)))
        tz = max(0.0, min(1.0, (z - plot.minZ) / max(1.0, plot.maxZ - plot.minZ)))
        y00 = plot.polygon[0][1]
        y10 = plot.polygon[1][1]
        y11 = plot.polygon[2][1]
        y01 = plot.polygon[3][1]
        y = (1 - tx) * (1 - tz) * y00 + tx * (1 - tz) * y10 + (1 - tx) * tz * y01 + tx * tz * y11
        return round(y, 2)
    return round(plot.baseY, 2)


def compute_farmland_tillage_path(plot: FarmlandPlot) -> tuple[list[list[float]], float]:
    """Compute a 4-row serpentine tillage path strictly inside `plot` (8m inset from borders)."""
    inset_x = min(8.0, (plot.maxX - plot.minX) * 0.18)
    inset_z = min(10.0, (plot.maxZ - plot.minZ) * 0.18)
    x_left = round(plot.minX + inset_x, 2)
    x_right = round(plot.maxX - inset_x, 2)
    num_rows = 4
    pts: list[list[float]] = []
    for r in range(num_rows):
        frac = r / (num_rows - 1)
        zr = round(plot.minZ + inset_z + frac * (plot.maxZ - plot.minZ - 2.0 * inset_z), 2)
        if r % 2 == 0:
            pts.append([x_left, _interp_plot_y(plot, x_left, zr), zr])
            pts.append([x_right, _interp_plot_y(plot, x_right, zr), zr])
        else:
            pts.append([x_right, _interp_plot_y(plot, x_right, zr), zr])
            pts.append([x_left, _interp_plot_y(plot, x_left, zr), zr])
    return pts, polyline_length_3d(pts)


def compute_resident_to_field_walk_path(
    resident_house: HouseItem, plot: FarmlandPlot, map_data: RegionMapData
) -> tuple[list[list[float]], float]:
    """Build a collision-free walking path from front door to `plot.inspectionPoint`."""
    bldg_map = {b.id: b for b in map_data.buildings}
    rb = bldg_map[resident_house.buildingId]
    door = list(resident_house.doorPoint)
    goal = list(plot.inspectionPoint)

    # Clear north or south yard detour around resident house and any neighbor house
    for z_offset in (3.2, -3.2, 6.0, -6.0):
        z_lane = round((rb.maxZ + abs(z_offset)) if z_offset > 0 else (rb.minZ - abs(z_offset)), 2)
        w1 = [round(door[0] - 1.4, 2), door[1], z_lane]
        w2 = [round(rb.maxX + 3.2, 2), round((door[1] + goal[1]) * 0.5, 2), z_lane]
        cand = [door, w1, w2, goal]
        blocked = False
        for pa, pb in zip(cand, cand[1:]):
            for b in map_data.buildings:
                if b.id == resident_house.buildingId:
                    continue
                if segment_intersects_aabb_2d(
                    pa[0], pa[2], pb[0], pb[2], b.minX, b.maxX, b.minZ, b.maxZ, pad=0.25
                ):
                    blocked = True
                    break
            if blocked:
                break
        if not blocked:
            return cand, polyline_length_3d(cand)

    fallback = [door, goal]
    return fallback, polyline_length_3d(fallback)


def compute_resident_to_neighbor_walk_path(
    resident_house: HouseItem, neighbor_house: HouseItem, map_data: RegionMapData
) -> tuple[list[list[float]], float]:
    """Build a collision-free lane walk from my front door to my next-door neighbor's driveway."""
    door = list(resident_house.doorPoint)
    res_drv = list(resident_house.drivewayPolyline[-1])
    nb_drv = list(neighbor_house.drivewayPolyline[-1])
    road_pts, _ = shortest_road_path(map_data, resident_house.roadNodeId, neighbor_house.roadNodeId)

    raw_pts = [door, res_drv]
    # Keep intermediate lane corners up to the point closest to neighbor driveway
    for rp in road_pts[1:]:
        if math.hypot(rp[0] - nb_drv[0], rp[2] - nb_drv[2]) > 8.5:
            raw_pts.append(rp)
        else:
            raw_pts.append(rp)
            break
    raw_pts.append(nb_drv)

    dedup: list[list[float]] = []
    for pt in raw_pts:
        if not dedup or math.hypot(pt[0] - dedup[-1][0], pt[2] - dedup[-1][2]) > 0.35:
            dedup.append(pt)
    return dedup, polyline_length_3d(dedup)


def compute_market_frontage_walk_path(map_data: RegionMapData) -> tuple[list[list[float]], float]:
    """Short stroll right along the street frontage of Goheung Traditional Market."""
    mkt = next(p for p in map_data.pois if p.id == "poi_goheung_traditional_market")
    nodes = {n.id: n for n in map_data.roadNodes}
    rn = nodes[mkt.roadNodeId]
    adj_edges = [e for e in map_data.roadEdges if e.fromNodeId == rn.id or e.toNodeId == rn.id]
    if adj_edges:
        e0 = adj_edges[0]
        other_id = e0.toNodeId if e0.fromNodeId == rn.id else e0.fromNodeId
        on = nodes[other_id]
        mid = [
            round(rn.x + (on.x - rn.x) * 0.45, 2),
            round(rn.y + (on.y - rn.y) * 0.45, 2),
            round(rn.z + (on.z - rn.z) * 0.45, 2),
        ]
        pts = [[round(rn.x, 2), round(rn.y, 2), round(rn.z, 2)], mid, [round(rn.x, 2), round(rn.y, 2), round(rn.z, 2)]]
        return pts, polyline_length_3d(pts)
    p = list(mkt.roadPoint)
    return [p, [round(p[0] + 5.0, 2), p[1], p[2]], p], 10.0


def evaluate_moment_qa(
    steps: list[SimulationStep],
    incident_summary: LocalizedText,
    closing_message: LocalizedText,
    total_elapsed_seconds: float,
    total_cost_krw: int,
    world: WorldData,
    map_data: RegionMapData,
    refused_unrelated: bool = False,
) -> QaVerificationSummary:
    houses_by_id = {h.id: h for h in map_data.houses}
    resident_house = next((h for h in map_data.houses if h.isResidentHome), map_data.houses[0])
    world_products_by_id = {p.id: p for p in world.products}

    houses_violations = check_houses_off_roads(map_data)

    if refused_unrelated and len(steps) == 0:
        diag_v = [
            f"Medical diagnosis expression detected: '{t}'"
            for t in (incident_summary.en, incident_summary.ko, closing_message.en, closing_message.ko)
            if contains_medical_diagnosis(t)
        ]
        all_v = houses_violations + diag_v
        return QaVerificationSummary(
            allPassed=(len(all_v) == 0),
            capabilitiesValid=True,
            trajectoriesValid=True,
            housesOffRoadsValid=(len(houses_violations) == 0),
            commonClockValid=(total_elapsed_seconds == 0.0 and total_cost_krw == 0),
            noMedicalDiagnosisValid=(len(diag_v) == 0),
            worldProductsValid=True,
            farmlandBoundsValid=True,
            violations=all_v,
        )

    cap_ok, traj_ok, world_prod_ok, farmland_ok, step_violations = validate_step_capabilities_and_paths(
        steps=steps,
        products_by_id=world_products_by_id,
        scene_year=world.year,
        resident_house=resident_house,
        map_data=map_data,
        allowed_medical_targets={"119", "on_call_staff"},
    )

    clock_violations: list[str] = []
    if not steps:
        clock_violations.append("Moment simulation has zero steps")
    else:
        expected_elapsed = round(max(s.endSec for s in steps), 1)
        expected_cost = sum(s.costKrw for s in steps)
        if abs(total_elapsed_seconds - expected_elapsed) > 0.05:
            clock_violations.append(
                f"totalElapsedSeconds ({total_elapsed_seconds}) != common clock end ({expected_elapsed})"
            )
        if total_cost_krw != expected_cost:
            clock_violations.append(
                f"totalCostKrw ({total_cost_krw}) != sum of step costs ({expected_cost})"
            )
        for s in steps:
            if round(s.endSec - s.startSec, 1) != round(s.durationSeconds, 1):
                clock_violations.append(f"Step {s.stepIndex} endSec-startSec != durationSeconds")

    diag_violations: list[str] = []
    texts = [incident_summary.en, incident_summary.ko, closing_message.en, closing_message.ko]
    for s in steps:
        texts.extend([s.reason.en, s.reason.ko, s.messageToResident.en, s.messageToResident.ko])
    for t in texts:
        if contains_medical_diagnosis(t):
            diag_violations.append(f"Medical diagnosis expression detected: '{t}'")

    all_violations = houses_violations + step_violations + clock_violations + diag_violations
    return QaVerificationSummary(
        allPassed=(len(all_violations) == 0),
        capabilitiesValid=cap_ok,
        trajectoriesValid=traj_ok,
        housesOffRoadsValid=(len(houses_violations) == 0),
        commonClockValid=(len(clock_violations) == 0),
        noMedicalDiagnosisValid=(len(diag_violations) == 0),
        worldProductsValid=world_prod_ok,
        farmlandBoundsValid=farmland_ok,
        violations=all_violations,
    )


def verify_day_continuity(moment_responses: list[SimulationResponse]) -> list[str]:
    """Automated Check: Fail if time and cost across consecutive moments of the day do not carry over."""
    violations: list[str] = []
    if not moment_responses:
        return ["Empty moment sequence"]
    running_sec = 0.0
    running_cost = 0
    for idx, resp in enumerate(moment_responses):
        if abs(resp.carryOverElapsedSeconds - running_sec) > 0.05:
            violations.append(
                f"Moment {idx} ({resp.momentId}) carryOverElapsedSeconds ({resp.carryOverElapsedSeconds}) != previous cumulative ({running_sec})"
            )
        if resp.carryOverCostKrw != running_cost:
            violations.append(
                f"Moment {idx} ({resp.momentId}) carryOverCostKrw ({resp.carryOverCostKrw}) != previous cumulative ({running_cost})"
            )
        expected_cum_sec = round(running_sec + resp.totalElapsedSeconds, 1)
        expected_cum_cost = running_cost + resp.totalCostKrw
        if abs(resp.cumulativeElapsedSeconds - expected_cum_sec) > 0.05:
            violations.append(
                f"Moment {idx} ({resp.momentId}) cumulativeElapsedSeconds ({resp.cumulativeElapsedSeconds}) != {expected_cum_sec}"
            )
        if resp.cumulativeCostKrw != expected_cum_cost:
            violations.append(
                f"Moment {idx} ({resp.momentId}) cumulativeCostKrw ({resp.cumulativeCostKrw}) != {expected_cum_cost}"
            )
        running_sec = expected_cum_sec
        running_cost = expected_cum_cost
    return violations


@dataclass
class DayMomentSession:
    """Server-authoritative daily moment simulator (Morning / Afternoon / Evening) driven by world data."""

    world: WorldData
    moment: DayMomentConfig
    map_data: RegionMapData
    choice_id: str | None = None
    user_question: str | None = None
    carry_over_sec: float = 0.0
    carry_over_cost_krw: int = 0

    products_by_id: dict[str, ProductSpec] = field(init=False)
    pois_by_id: dict[str, PoiItem] = field(init=False)
    farmlands_by_id: dict[str, FarmlandPlot] = field(init=False)
    resident_house: HouseItem = field(init=False)
    neighbor_house: HouseItem = field(init=False)

    common_clock_sec: float = 0.0
    actor_busy_until: dict[str, float] = field(default_factory=dict)
    car_at_home_sec: float | None = None
    market_arrival_sec: float | None = None
    market_depart_sec: float | None = None
    scene_summary: LocalizedText | None = None
    closing_message: LocalizedText | None = None
    steps: list[SimulationStep] = field(default_factory=list)
    rejected_attempts: list[RejectedAttempt] = field(default_factory=list)
    decision_log: list[DecisionLogEntry] = field(default_factory=list)
    pending_rejection_flag: bool = False
    refused_unrelated: bool = False
    refusal_message: LocalizedText | None = None
    completed: bool = False

    def __post_init__(self) -> None:
        self.products_by_id = {
            p.id: p for p in self.world.products if p.availability.availableFromYear <= self.world.year
        }
        self.pois_by_id = {p.id: p for p in self.map_data.pois}
        self.farmlands_by_id = {f.id: f for f in self.map_data.farmlands}
        self.resident_house = next((h for h in self.map_data.houses if h.isResidentHome), self.map_data.houses[0])
        non_res = [h for h in self.map_data.houses if not h.isResidentHome]
        self.neighbor_house = next(
            (h for h in non_res if h.id == "home_model_002"),
            min(
                non_res,
                key=lambda h: math.hypot(
                    h.doorPoint[0] - self.resident_house.doorPoint[0],
                    h.doorPoint[2] - self.resident_house.doorPoint[2],
                ),
            ),
        )

    def _log_decision(
        self,
        turn: int,
        entry_type: str,
        tool_name: str,
        summary_en: str,
        summary_ko: str,
        detail: str,
        linked_step_index: int | None = None,
    ) -> None:
        is_redecision = False
        if entry_type == "rejected":
            self.pending_rejection_flag = True
        elif entry_type == "accepted":
            is_redecision = self.pending_rejection_flag
            self.pending_rejection_flag = False
        self.decision_log.append(
            DecisionLogEntry(
                seq=len(self.decision_log) + 1,
                turn=turn,
                commonClockSec=round(self.common_clock_sec, 1),
                entryType=entry_type,  # type: ignore[arg-type]
                toolName=tool_name,
                summary=LocalizedText(en=summary_en, ko=summary_ko),
                detail=detail,
                isRedecisionAfterRejection=is_redecision,
                linkedStepIndex=linked_step_index,
            )
        )

    def record_rejection(self, turn: int, tool_name: str, raw_args: dict, reason: str) -> dict:
        safe_args: dict[str, str | int | float | bool | None] = {}
        for k, v in (raw_args or {}).items():
            safe_args[str(k)] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
        self.rejected_attempts.append(
            RejectedAttempt(
                turn=turn,
                commonClockSec=round(self.common_clock_sec, 1),
                toolName=tool_name,
                rawArguments=safe_args,
                reason=reason,
            )
        )
        pair = f"{raw_args.get('product_id') or tool_name}.{raw_args.get('action_id') or ''}".strip(".")
        self._log_decision(
            turn, "rejected", tool_name, f"Rejected {pair}", f"행동 거부됨 ({pair})", reason
        )
        return {"accepted": False, "rejectedReason": reason, "commonClockSec": round(self.common_clock_sec, 1)}

    def handle_politely_decline(self, turn: int, args: dict) -> dict:
        en = sanitize_ai_text(str(args.get("message_en") or "").strip())
        ko = sanitize_ai_text(str(args.get("message_ko") or "").strip())
        if not en or not ko:
            return self.record_rejection(
                turn,
                "politely_decline_unrelated_question",
                args,
                "Both message_en and message_ko are required when politely declining an unrelated question.",
            )
        self.refused_unrelated = True
        self.refusal_message = LocalizedText(en=en, ko=ko)
        self.completed = True
        self._log_decision(
            turn,
            "accepted",
            "politely_decline_unrelated_question",
            "Politely declined off-topic question",
            "지방 생활·기술과 무관한 질문 정중히 거절",
            ko,
        )
        return {"accepted": True, "completed": True, "refusedUnrelatedQuestion": True}

    def handle_report_scene(self, turn: int, args: dict) -> dict:
        en = str(args.get("scene_summary_en") or "").strip()
        ko = str(args.get("scene_summary_ko") or "").strip()
        if not en or not ko:
            return self.record_rejection(turn, "report_moment_scene", args, "Both scene_summary_en and scene_summary_ko are required.")
        if contains_medical_diagnosis(en) or contains_medical_diagnosis(ko):
            return self.record_rejection(turn, "report_moment_scene", args, "Medical diagnosis expressions are forbidden.")
        self.scene_summary = LocalizedText(en=sanitize_ai_text(en), ko=sanitize_ai_text(ko))
        self._log_decision(
            turn, "accepted", "report_moment_scene", "Framed daily moment scene", "하루 순간 배경 소개 작성", self.scene_summary.ko
        )
        return {"accepted": True, "commonClockSec": round(self.common_clock_sec, 1)}

    def _primary_farmland(self) -> FarmlandPlot:
        return self.farmlands_by_id.get("farmland_goheung_01") or self.map_data.farmlands[0]

    def handle_estimate_action(self, turn: int, args: dict) -> dict:
        target = str(args.get("target_or_product_id") or "").strip()
        action_id = str(args.get("action_id") or "").strip()
        dest_id = str(args.get("destination_id") or "").strip()

        if target == "resident_person":
            if action_id == "walk_to_meet_neighbor":
                _, dist = compute_resident_to_neighbor_walk_path(
                    self.resident_house, self.neighbor_house, self.map_data
                )
                dur = round(dist / 1.15 + 22.0, 1)
            elif action_id == "shop_at_traditional_market":
                _, dist = compute_market_frontage_walk_path(self.map_data)
                dur = 24.0
            elif action_id in ("board_shuttle_for_market", "check_driveway_parcel"):
                door = list(self.resident_house.doorPoint)
                drv = list(self.resident_house.drivewayPolyline[-1])
                dist = polyline_length_3d([door, drv])
                dur = round(dist / 1.2 + 5.0, 1)
            else:
                plot = self._primary_farmland()
                _, dist = compute_resident_to_field_walk_path(self.resident_house, plot, self.map_data)
                dur = round(dist / 1.25 + 6.0, 1)
            out = {
                "estimated": True,
                "executed": False,
                "targetOrProductId": "resident_person",
                "actionId": action_id,
                "feasible": True,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": 0,
            }
            self._log_decision(
                turn,
                "estimate",
                "estimate_action",
                f"Estimated resident.{action_id} ({dur}s, 0 KRW)",
                f"예상 조회: 나의 행동 · {action_id} ({dur}초, 0원)",
                f"distance={dist}m",
            )
            return out

        if target not in self.products_by_id:
            return {
                "estimated": True,
                "executed": False,
                "feasible": False,
                "reason": f"Product '{target}' is not in 2035 Goheung world data.",
            }
        product = self.products_by_id[target]
        cap_map = {c.actionId: c for c in product.canDo}
        if action_id not in cap_map:
            return {
                "estimated": True,
                "executed": False,
                "feasible": False,
                "reason": f"Action '{action_id}' is not supported by '{product.id}'. Allowed: {sorted(cap_map.keys())}.",
            }

        if product.id == "autonomous_tractor":
            plot = self.farmlands_by_id.get(dest_id) or (self._primary_farmland() if dest_id in ("", "farmland_goheung_01") else None)
            if plot is None:
                out = {
                    "estimated": True,
                    "executed": False,
                    "feasible": False,
                    "reason": f"Autonomous farm machine cannot leave farmland (invalid destination '{dest_id}').",
                }
            elif action_id == "till_field":
                _, dist = compute_farmland_tillage_path(plot)
                dur = round(dist / max(0.5, product.speedKmh.value / 3.6) + 6.0, 1)
                cost = compute_action_cost_krw(product, self.world.versionMode, dist)
                out = {
                    "estimated": True,
                    "executed": False,
                    "feasible": True,
                    "estimatedDurationSeconds": dur,
                    "estimatedDistanceMeters": dist,
                    "estimatedCostKrw": cost,
                }
            else:
                out = {
                    "estimated": True,
                    "executed": False,
                    "feasible": True,
                    "estimatedDurationSeconds": 10.0,
                    "estimatedDistanceMeters": 0.0,
                    "estimatedCostKrw": 0,
                }
        elif product.id == "home_robot":
            interior = list(self.resident_house.interiorPoint)
            door = list(self.resident_house.doorPoint)
            driveway_end = list(self.resident_house.drivewayPolyline[-1])
            mid = [
                round((door[0] + driveway_end[0]) * 0.5, 2),
                round((door[1] + driveway_end[1]) * 0.5, 2),
                round((door[2] + driveway_end[2]) * 0.5, 2),
            ]
            if action_id == "open_door":
                dist = polyline_length_3d([interior, door])
                dur = round(dist / max(0.5, product.speedKmh.value / 3.6) + 6.0, 1)
            elif action_id == "carry_items":
                dist = polyline_length_3d([door, mid, door, interior, door])
                dur = round(dist / max(0.5, product.speedKmh.value / 3.6) + 14.0, 1)
            else:
                dist = polyline_length_3d([interior, door, driveway_end])
                dur = round(dist / max(0.5, product.speedKmh.value / 3.6) + 6.0, 1)
            cost = compute_action_cost_krw(product, self.world.versionMode, dist)
            out = {
                "estimated": True,
                "executed": False,
                "feasible": True,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": cost,
            }
        elif product.id == "delivery_drone":
            hosp = self.pois_by_id["poi_goheung_general_hospital"]
            drop = list(self.resident_house.drivewayPolyline[-1])
            _, dist = compute_drone_flight_path(self.map_data, hosp.dronePadPoint, drop)
            dur = round(dist / max(1.0, product.speedKmh.value / 3.6) + 15.0, 1)
            cost = compute_action_cost_krw(product, self.world.versionMode, dist)
            out = {
                "estimated": True,
                "executed": False,
                "feasible": True,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": cost,
            }
        elif product.id == "autonomous_car":
            term = self.pois_by_id["poi_goheung_bus_terminal"]
            mkt = self.pois_by_id["poi_goheung_traditional_market"]
            speed_mps = max(1.0, product.speedKmh.value / 3.6)
            if action_id == "visit_market":
                _, d_out = shortest_road_path(self.map_data, self.resident_house.roadNodeId, mkt.roadNodeId)
                _, d_back = shortest_road_path(self.map_data, mkt.roadNodeId, self.resident_house.roadNodeId)
                if self.car_at_home_sec is not None:
                    dist = round(d_out + d_back, 2)
                    dur = round(dist / speed_mps + 25.0, 1)
                else:
                    _, d_pick = shortest_road_path(self.map_data, term.roadNodeId, self.resident_house.roadNodeId)
                    dist = round(d_pick + d_out + d_back, 2)
                    dur = round(dist / speed_mps + 33.0, 1)
            else:
                _, dist = shortest_road_path(self.map_data, term.roadNodeId, self.resident_house.roadNodeId)
                dur = round(dist / speed_mps + 8.0, 1)
            cost = compute_action_cost_krw(product, self.world.versionMode, dist)
            out = {
                "estimated": True,
                "executed": False,
                "feasible": True,
                "estimatedDurationSeconds": dur,
                "estimatedDistanceMeters": dist,
                "estimatedCostKrw": cost,
            }
        else:
            out = {
                "estimated": True,
                "executed": False,
                "feasible": True,
                "estimatedDurationSeconds": 5.0,
                "estimatedDistanceMeters": 0.0,
                "estimatedCostKrw": 0,
            }

        self._log_decision(
            turn,
            "estimate",
            "estimate_action",
            f"Estimated {product.id}.{action_id} -> feasible={out['feasible']}, {out.get('estimatedDurationSeconds', 0)}s, {out.get('estimatedCostKrw', 0)} KRW",
            f"예상 시간·비용 조회: {product.name.ko} · {action_id} ({out.get('estimatedDurationSeconds', 0)}초, {out.get('estimatedCostKrw', 0)}원)",
            str(out.get("reason", "")),
        )
        return out

    def handle_dispatch_product(self, turn: int, args: dict) -> dict:
        product_id = str(args.get("product_id") or "").strip()
        action_id = str(args.get("action_id") or "").strip()
        dest_id = str(args.get("destination_id") or "").strip()
        reason_en = str(args.get("reason_en") or "").strip()
        reason_ko = str(args.get("reason_ko") or "").strip()
        msg_en = str(args.get("message_to_resident_en") or "").strip()
        msg_ko = str(args.get("message_to_resident_ko") or "").strip()

        if product_id not in self.products_by_id:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Product '{product_id}' does not exist in 2035 Goheung world data. Available: {sorted(self.products_by_id.keys())}.",
            )
        product = self.products_by_id[product_id]
        allowed_map = {c.actionId: c for c in product.canDo}
        forbidden_map = {c.code: c for c in product.cannotDo}
        if action_id in forbidden_map:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Product '{product_id}' cannot perform '{action_id}' ({forbidden_map[action_id].label.en}).",
            )
        if action_id not in allowed_map:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Action '{action_id}' is not in '{product_id}' allowed capabilities: {sorted(allowed_map.keys())}.",
            )
        for txt in (reason_en, reason_ko, msg_en, msg_ko):
            if contains_medical_diagnosis(txt):
                return self.record_rejection(turn, "dispatch_product_action", args, "Do not use medical diagnostic expressions.")

        cap_lbl = allowed_map[action_id].label

        if product_id == "autonomous_tractor":
            target_plot_id = dest_id or "farmland_goheung_01"
            if target_plot_id not in self.farmlands_by_id:
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    f"Autonomous farm machine can ONLY operate inside farmland ({sorted(self.farmlands_by_id.keys())}), never at '{target_plot_id}'.",
                )
            plot = self.farmlands_by_id[target_plot_id]
            tillage_pts, tillage_dist = compute_farmland_tillage_path(plot)
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("autonomous_tractor", 0.0)), 1)
            if action_id == "till_field":
                path = tillage_pts
                dist = tillage_dist
                dur = round(dist / max(0.5, product.speedKmh.value / 3.6) + 6.0, 1)
                cost = compute_action_cost_krw(product, self.world.versionMode, dist)
                from_lbl = plot.name
                to_lbl = plot.name
            else:  # report_field_status
                anchor = tillage_pts[-1] if self.actor_busy_until.get("autonomous_tractor", 0.0) > 0 else tillage_pts[0]
                path = [anchor]
                dist = 0.0
                dur = 10.0
                cost = 0
                from_lbl = plot.name
                to_lbl = LocalizedText(en="My Field Status Feed", ko="나의 밭 상태 알림")
            end_s = round(start_s + dur, 1)

        elif product_id == "home_robot":
            if dest_id not in ("", "resident_interior", "resident_door", "resident_driveway", self.resident_house.id):
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    f"Home robot can ONLY move within my house, door, and driveway — cannot go to '{dest_id}'.",
                )
            interior = list(self.resident_house.interiorPoint)
            door = list(self.resident_house.doorPoint)
            driveway_end = list(self.resident_house.drivewayPolyline[-1])
            mid = [
                round((door[0] + driveway_end[0]) * 0.5, 2),
                round((door[1] + driveway_end[1]) * 0.5, 2),
                round((door[2] + driveway_end[2]) * 0.5, 2),
            ]
            speed_mps = max(0.5, product.speedKmh.value / 3.6)
            if action_id == "open_door":
                path = [interior, door]
                dist = polyline_length_3d(path)
                dur = round(dist / speed_mps + 6.0, 1)
            elif action_id == "carry_items":
                path = [door, mid, door, interior, door]
                dist = polyline_length_3d(path)
                dur = round(dist / speed_mps + 14.0, 1)
            else:
                path = [interior, door, driveway_end]
                dist = polyline_length_3d(path)
                dur = round(dist / speed_mps + 6.0, 1)
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            cost = compute_action_cost_krw(product, self.world.versionMode, dist)
            from_lbl = self.resident_house.name
            to_lbl = LocalizedText(en="Front Porch & Driveway", ko="내 집 현관과 진입로")

        elif product_id == "delivery_drone":
            if dest_id not in ("", "resident_driveway", self.resident_house.id):
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    f"Delivery drone drops small goods at my driveway ('resident_driveway' or '{self.resident_house.id}'), not '{dest_id}'.",
                )
            hub = self.pois_by_id["poi_goheung_general_hospital"]
            door = self.resident_house.doorPoint
            road_pt = self.resident_house.drivewayPolyline[-1]
            drop = [round((door[0] + road_pt[0]) * 0.5, 2), round((door[1] + road_pt[1]) * 0.5, 2), round((door[2] + road_pt[2]) * 0.5, 2)]
            path, dist = compute_drone_flight_path(self.map_data, hub.dronePadPoint, drop)
            dur = round(dist / max(1.0, product.speedKmh.value / 3.6) + 15.0, 1)
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("delivery_drone", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            cost = compute_action_cost_krw(product, self.world.versionMode, dist)
            from_lbl = LocalizedText(en="Goheung Drone Hub", ko="고흥 드론 배송 거점")
            to_lbl = LocalizedText(en="My Driveway Drop Spot", ko="내 집 앞 진입로")

        elif product_id == "autonomous_car":
            term = self.pois_by_id["poi_goheung_bus_terminal"]
            mkt = self.pois_by_id["poi_goheung_traditional_market"]
            speed_mps = max(1.0, product.speedKmh.value / 3.6)

            if action_id == "pickup_at_home":
                if dest_id not in ("", "resident_driveway", self.resident_house.id):
                    return self.record_rejection(
                        turn,
                        "dispatch_product_action",
                        args,
                        f"pickup_at_home must target my house ('{self.resident_house.id}' or 'resident_driveway'), not '{dest_id}'.",
                    )
                path, dist = shortest_road_path(self.map_data, term.roadNodeId, self.resident_house.roadNodeId)
                dur = round(dist / speed_mps + 8.0, 1)
                start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("autonomous_car", 0.0)), 1)
                end_s = round(start_s + dur, 1)
                self.car_at_home_sec = end_s
                from_lbl = term.name
                to_lbl = LocalizedText(en="Front of My Driveway", ko="내 집 진입로 앞")
            elif action_id == "visit_market":
                if dest_id not in ("", "poi_goheung_traditional_market", self.resident_house.id, "resident_driveway"):
                    return self.record_rejection(
                        turn,
                        "dispatch_product_action",
                        args,
                        f"visit_market targets 'poi_goheung_traditional_market', not '{dest_id}'.",
                    )
                p_out, d_out = shortest_road_path(self.map_data, self.resident_house.roadNodeId, mkt.roadNodeId)
                p_back, d_back = shortest_road_path(self.map_data, mkt.roadNodeId, self.resident_house.roadNodeId)
                market_stop_s = 25.0
                if self.car_at_home_sec is not None:
                    start_s = round(
                        max(
                            self.common_clock_sec,
                            self.actor_busy_until.get("autonomous_car", 0.0),
                            self.car_at_home_sec,
                        ),
                        1,
                    )
                    path = p_out + p_back[1:]
                    dist = round(d_out + d_back, 2)
                    dur = round(dist / speed_mps + market_stop_s, 1)
                    self.market_arrival_sec = round(start_s + d_out / speed_mps, 1)
                    self.market_depart_sec = round(self.market_arrival_sec + market_stop_s, 1)
                    from_lbl = LocalizedText(en="Front of My Driveway", ko="내 집 진입로 앞")
                    to_lbl = LocalizedText(
                        en="Goheung Traditional Market & Return Home",
                        ko="고흥전통시장 장보기 왕복",
                    )
                else:
                    p_pick, d_pick = shortest_road_path(self.map_data, term.roadNodeId, self.resident_house.roadNodeId)
                    start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("autonomous_car", 0.0)), 1)
                    path = p_pick + p_out[1:] + p_back[1:]
                    dist = round(d_pick + d_out + d_back, 2)
                    dur = round(dist / speed_mps + 8.0 + market_stop_s, 1)
                    self.car_at_home_sec = round(start_s + d_pick / speed_mps + 8.0, 1)
                    self.market_arrival_sec = round(self.car_at_home_sec + d_out / speed_mps, 1)
                    self.market_depart_sec = round(self.market_arrival_sec + market_stop_s, 1)
                    from_lbl = term.name
                    to_lbl = LocalizedText(
                        en="My Home → Goheung Traditional Market → My Home",
                        ko="내 집 → 고흥전통시장 → 내 집",
                    )
                end_s = round(start_s + dur, 1)
            else:
                hosp = self.pois_by_id["poi_goheung_general_hospital"]
                path, dist = shortest_road_path(self.map_data, self.resident_house.roadNodeId, hosp.roadNodeId)
                dur = round(dist / speed_mps + 8.0, 1)
                start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("autonomous_car", 0.0)), 1)
                end_s = round(start_s + dur, 1)
                from_lbl = LocalizedText(en="Front of My Driveway", ko="내 집 진입로 앞")
                to_lbl = hosp.name
            cost = compute_action_cost_krw(product, self.world.versionMode, dist)
        else:
            return self.record_rejection(turn, "dispatch_product_action", args, f"Action '{action_id}' is not applicable in this moment.")

        step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="product_action",
            actorId=product.id,
            actorLabel=product.name,
            actionId=action_id,
            actionLabel=cap_lbl,
            isSimulatedConnection=False,
            connectionBadge=None,
            assumptionBadge="assumption",
            assumptionNote=None,
            startSec=start_s,
            endSec=end_s,
            durationSeconds=dur,
            distanceMeters=dist,
            costKrw=cost,
            fromLabel=from_lbl,
            toLabel=to_lbl,
            path3d=path,
            reason=LocalizedText(
                en=sanitize_ai_text(reason_en or "Support morning village work."),
                ko=sanitize_ai_text(reason_ko or "아침 마을 일과를 돕습니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "Working alongside you in the morning village."),
                ko=sanitize_ai_text(msg_ko or "아침 일과에 맞춰 함께 움직입니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until[product.id] = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
        self._log_decision(
            turn,
            "accepted",
            "dispatch_product_action",
            f"Dispatched {product.id}.{action_id} [{start_s}s -> {end_s}s]",
            f"{product.name.ko} 실행: {cap_lbl.ko} [{start_s}초 → {end_s}초]",
            f"distance={dist}m, duration={dur}s, cost={cost} KRW",
            linked_step_index=step.stepIndex,
        )
        return {
            "accepted": True,
            "stepIndex": step.stepIndex,
            "productId": product.id,
            "actionId": action_id,
            "startSec": start_s,
            "endSec": end_s,
            "durationSeconds": dur,
            "distanceMeters": dist,
            "costKrw": cost,
            "commonClockSec": self.common_clock_sec,
        }

    def handle_guide_resident(self, turn: int, args: dict) -> dict:
        activity_id = str(args.get("activity_id") or "walk_to_inspect_field").strip()
        dest_id = str(args.get("destination_id") or "").strip()
        reason_en = str(args.get("reason_en") or "").strip()
        reason_ko = str(args.get("reason_ko") or "").strip()
        msg_en = str(args.get("message_to_resident_en") or "").strip()
        msg_ko = str(args.get("message_to_resident_ko") or "").strip()

        for txt in (reason_en, reason_ko, msg_en, msg_ko):
            if contains_medical_diagnosis(txt):
                return self.record_rejection(
                    turn, "guide_resident_activity", args, "Do not use medical diagnostic expressions."
                )

        door = list(self.resident_house.doorPoint)
        drv_end = list(self.resident_house.drivewayPolyline[-1])
        mid_drv = [
            round((door[0] + drv_end[0]) * 0.5, 2),
            round((door[1] + drv_end[1]) * 0.5, 2),
            round((door[2] + drv_end[2]) * 0.5, 2),
        ]

        if activity_id == "walk_to_meet_neighbor":
            path, dist = compute_resident_to_neighbor_walk_path(
                self.resident_house, self.neighbor_house, self.map_data
            )
            dur = round(dist / 1.15 + 22.0, 1)
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("resident_person", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            act_lbl = LocalizedText(
                en="Walk along our village lane to greet and chat with my next-door neighbor",
                ko="마을 골목길을 걸어가 옆집 이웃과 저녁 인사 나누기",
            )
            from_lbl = self.resident_house.name
            to_lbl = LocalizedText(en="Next-Door Neighbor's House (Model)", ko="옆집 이웃의 집 앞 (모형)")
            default_msg_en = "While the home robot tidies the porch, you stroll down the warm sunset lane to chat with your neighbor."
            default_msg_ko = "가정용 로봇이 마당 짐을 정리하는 동안, 노을 진 골목으로 걸어 나가 옆집 이웃과 담소를 나눕니다."
            summary_en = f"Resident walked to greet neighbor [{start_s}s -> {end_s}s]"
            summary_ko = f"나의 이동: 골목길 옆집 이웃 만나기 [{start_s}초 → {end_s}초]"

        elif activity_id == "shop_at_traditional_market":
            if self.market_arrival_sec is None:
                return self.record_rejection(
                    turn,
                    "guide_resident_activity",
                    args,
                    "Dispatch 'autonomous_car' with 'visit_market' first so the road trip to Goheung Traditional Market is scheduled before 'shop_at_traditional_market'.",
                )
            mkt = self.pois_by_id["poi_goheung_traditional_market"]
            path, dist = compute_market_frontage_walk_path(self.map_data)
            dur = 24.0
            start_s = round(max(self.market_arrival_sec, self.actor_busy_until.get("resident_person", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            act_lbl = LocalizedText(
                en="Step out at Goheung Traditional Market, pick fresh local produce, and board the shuttle home",
                ko="고흥전통시장에서 내려 신선한 장거리를 고르고 무인차에 오르기",
            )
            from_lbl = mkt.name
            to_lbl = mkt.name
            default_msg_en = "You step out in front of Goheung Traditional Market, pick up fresh greens and fish, and load them into the waiting shuttle."
            default_msg_ko = "고흥전통시장 앞에 내려 신선한 채소와 반찬거리를 고른 뒤 대기 중인 무인차에 실어 집으로 돌아옵니다."
            summary_en = f"Resident shopped at Goheung Traditional Market [{start_s}s -> {end_s}s]"
            summary_ko = f"나의 장보기: 고흥전통시장 방문 [{start_s}초 → {end_s}초]"

        elif activity_id == "board_shuttle_for_market":
            path = [door, drv_end]
            dist = polyline_length_3d(path)
            dur = round(dist / 1.2 + 5.0, 1)
            target_t = (self.car_at_home_sec - dur) if self.car_at_home_sec is not None else self.common_clock_sec
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("resident_person", 0.0), target_t), 1)
            end_s = round(start_s + dur, 1)
            act_lbl = LocalizedText(
                en="Walk from my front porch to the driveway to board the autonomous shuttle",
                ko="현관을 나서 집 앞 진입로에서 무인차에 탑승하기",
            )
            from_lbl = self.resident_house.name
            to_lbl = LocalizedText(en="Front of My Driveway", ko="내 집 진입로 앞")
            default_msg_en = "You step out from your front porch right as the autonomous car pulls up at your driveway."
            default_msg_ko = "집 앞 진입로에 도착한 무인차에 맞춰 가볍게 현관을 나섭니다."
            summary_en = f"Resident walked to driveway shuttle [{start_s}s -> {end_s}s]"
            summary_ko = f"나의 이동: 집 앞 무인차 탑승 [{start_s}초 → {end_s}초]"

        elif activity_id == "check_driveway_parcel":
            path = [door, mid_drv, door]
            dist = polyline_length_3d(path)
            dur = round(dist / 1.2 + 6.0, 1)
            drone_end = self.actor_busy_until.get("delivery_drone", 0.0)
            return_home_sec = (
                self.actor_busy_until.get("autonomous_car", 0.0)
                if self.market_arrival_sec is not None
                else 0.0
            )
            start_s = round(
                max(
                    self.common_clock_sec,
                    self.actor_busy_until.get("resident_person", 0.0),
                    drone_end,
                    return_home_sec,
                ),
                1,
            )
            end_s = round(start_s + dur, 1)
            act_lbl = LocalizedText(
                en="Step out to my driveway and pick up the drone-delivered parcel",
                ko="마당 앞 진입로에 나가 드론이 내려놓은 생필품 상자 확인하기",
            )
            from_lbl = self.resident_house.name
            to_lbl = LocalizedText(en="My Driveway Drop Spot", ko="내 집 앞 진입로")
            default_msg_en = "You step out onto your sunlit driveway and pick up the neat parcel delivered by drone."
            default_msg_ko = "햇살 비치는 마당 진입로로 나가 드론이 내려놓고 간 작은 생필품 상자를 받아 듭니다."
            summary_en = f"Resident checked drone parcel [{start_s}s -> {end_s}s]"
            summary_ko = f"나의 이동: 마당 드론 배송품 수령 [{start_s}초 → {end_s}초]"

        else:
            plot = self.farmlands_by_id.get(dest_id) or self._primary_farmland()
            path, dist = compute_resident_to_field_walk_path(self.resident_house, plot, self.map_data)
            dur = round(dist / 1.25 + 6.0, 1)
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("resident_person", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            act_lbl = LocalizedText(
                en="Walk from my front porch to the field edge and inspect the furrows",
                ko="내 집 마당을 나서 밭가로 걸어가 갈아 놓은 이랑 살피기",
            )
            from_lbl = self.resident_house.name
            to_lbl = plot.name
            default_msg_en = "You walk out along the lane beside your house to inspect the freshly tilled rows."
            default_msg_ko = "집 옆 오솔길을 따라 밭가로 나가 방금 갈아 놓은 고른 이랑을 직접 살펴봅니다."
            summary_en = f"Resident walked to field edge [{start_s}s -> {end_s}s]"
            summary_ko = f"나의 이동: 집 마당 → 밭가 결과 확인 [{start_s}초 → {end_s}초]"

        step = SimulationStep(
            stepIndex=len(self.steps) + 1,
            kind="resident_action",
            actorId="resident_person",
            actorLabel=LocalizedText(en="Me (New Resident)", ko="나 (고흥에 온 주민)"),
            actionId=activity_id,
            actionLabel=act_lbl,
            isSimulatedConnection=False,
            connectionBadge=None,
            assumptionBadge=None,
            assumptionNote=None,
            startSec=start_s,
            endSec=end_s,
            durationSeconds=dur,
            distanceMeters=dist,
            costKrw=0,
            fromLabel=from_lbl,
            toLabel=to_lbl,
            path3d=path,
            reason=LocalizedText(
                en=sanitize_ai_text(reason_en or "Live through the moment firsthand in the village."),
                ko=sanitize_ai_text(reason_ko or "마을 안에서 직접 움직이며 하루를 보냅니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or default_msg_en),
                ko=sanitize_ai_text(msg_ko or default_msg_ko),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["resident_person"] = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
        self._log_decision(
            turn,
            "accepted",
            "guide_resident_activity",
            summary_en,
            summary_ko,
            f"distance={dist}m, duration={dur}s, cost=0 KRW",
            linked_step_index=step.stepIndex,
        )
        return {
            "accepted": True,
            "stepIndex": step.stepIndex,
            "actorId": "resident_person",
            "activityId": activity_id,
            "startSec": start_s,
            "endSec": end_s,
            "durationSeconds": dur,
            "distanceMeters": dist,
            "costKrw": 0,
            "commonClockSec": self.common_clock_sec,
        }

    def handle_finish_moment(self, turn: int, args: dict) -> dict:
        en = str(args.get("closing_message_en") or "").strip()
        ko = str(args.get("closing_message_ko") or "").strip()
        if not self.steps:
            return self.record_rejection(
                turn,
                "finish_moment",
                args,
                "Cannot finish the moment before at least one village action has occurred.",
            )
        if contains_medical_diagnosis(en) or contains_medical_diagnosis(ko):
            return self.record_rejection(turn, "finish_moment", args, "Do not use diagnostic expressions.")
        self.closing_message = LocalizedText(
            en=sanitize_ai_text(en or "Your morning field work in Goheung wrapped up smoothly."),
            ko=sanitize_ai_text(ko or "고흥에서의 첫날 아침 밭일이 가볍게 마무리되었습니다."),
        )
        self.completed = True
        tot_s = self.total_elapsed_seconds()
        tot_c = self.total_cost_krw()
        self._log_decision(
            turn,
            "accepted",
            "finish_moment",
            f"Finished {self.moment.momentId} moment ({tot_s}s, {tot_c} KRW)",
            f"{self.moment.title.ko} 마무리 ({tot_s}초, {tot_c}원)",
            self.closing_message.ko,
        )
        return {
            "accepted": True,
            "completed": True,
            "totalElapsedSeconds": tot_s,
            "totalCostKrw": tot_c,
            "cumulativeElapsedSeconds": round(self.carry_over_sec + tot_s, 1),
            "cumulativeCostKrw": self.carry_over_cost_krw + tot_c,
        }

    def total_elapsed_seconds(self) -> float:
        if not self.steps:
            return 0.0
        return round(max(s.endSec for s in self.steps), 1)

    def total_cost_krw(self) -> int:
        return int(sum(s.costKrw for s in self.steps))

    def build_response(
        self,
        execution_source: ExecutionSource,
        saved_from_live_gemini: bool,
        model_used: str,
        executed_at_date: str | None = None,
        executed_at_iso: str | None = None,
        token_usage: TokenUsage | None = None,
        fallback_reason: str | None = None,
    ) -> SimulationResponse:
        if self.refused_unrelated and self.refusal_message is not None:
            incident = self.refusal_message
            closing = self.refusal_message
        else:
            if self.moment.momentId == "afternoon":
                default_inc = LocalizedText(
                    en="Midday sun shines over Goheung-eup as you set out for market shopping and afternoon errands.",
                    ko="한낮의 밝은 햇살 아래 고흥전통시장 장보기와 오후 심부름이 시작됩니다.",
                )
                default_close = LocalizedText(
                    en="Your autonomous market trip and doorstep drone delivery wrapped up smoothly.",
                    ko="무인차로 고흥전통시장에 다녀오고 드론 배달까지 여유롭게 마쳤습니다.",
                )
            elif self.moment.momentId == "evening":
                default_inc = LocalizedText(
                    en="Warm sunset light settles over your village lane as evening chores and neighborly greetings begin.",
                    ko="마을 골목길에 따뜻한 저녁노을이 내려앉으며 마당 정리와 이웃 인사가 시작됩니다.",
                )
                default_close = LocalizedText(
                    en="While the home robot tidied your porch, you enjoyed a warm evening chat with your neighbor.",
                    ko="가정용 로봇이 마당 물건을 정리하는 동안 옆집 이웃과 정겨운 저녁 인사를 나누었습니다.",
                )
            else:
                default_inc = LocalizedText(
                    en="Sunlight fills the lane in front of your new home in Goheung as morning field work begins.",
                    ko="새로 자리 잡은 고흥 집 앞 골목과 밭 위로 밝은 아침 햇살이 번지며 하루가 시작됩니다.",
                )
                default_close = LocalizedText(
                    en="The autonomous farm machine tilled the rows while you checked the fresh soil beside your home.",
                    ko="자율 농기계가 고르게 갈아 놓은 밭 상태를 직접 살피며 아침 일과를 마쳤습니다.",
                )
            incident = self.scene_summary or default_inc
            closing = self.closing_message or default_close

        tot_s = self.total_elapsed_seconds()
        tot_c = self.total_cost_krw()
        qa = evaluate_moment_qa(
            steps=self.steps,
            incident_summary=incident,
            closing_message=closing,
            total_elapsed_seconds=tot_s,
            total_cost_krw=tot_c,
            world=self.world,
            map_data=self.map_data,
            refused_unrelated=self.refused_unrelated,
        )
        return SimulationResponse(
            scenarioId=f"{self.world.worldId}_{self.moment.momentId}",
            momentId=self.moment.momentId,
            timeOfDay=self.moment.timeOfDay,
            choiceId=self.choice_id,
            userQuestion=self.user_question,
            refusedUnrelatedQuestion=self.refused_unrelated,
            refusalMessage=self.refusal_message,
            conditionCode=None,
            regionId=self.world.regionId,
            year=self.world.year,
            versionMode=self.world.versionMode,
            executionSource=execution_source,
            savedFromLiveGemini=saved_from_live_gemini,
            modelUsed=model_used,
            executedAtDate=executed_at_date,
            executedAtIso=executed_at_iso,
            tokenUsage=token_usage or TokenUsage(),
            fallbackReason=fallback_reason,
            incidentSummary=incident,
            closingMessage=closing,
            steps=self.steps,
            rejectedAttempts=self.rejected_attempts,
            decisionLog=self.decision_log,
            totalElapsedSeconds=tot_s,
            totalCostKrw=tot_c,
            carryOverElapsedSeconds=round(self.carry_over_sec, 1),
            carryOverCostKrw=self.carry_over_cost_krw,
            cumulativeElapsedSeconds=round(self.carry_over_sec + tot_s, 1),
            cumulativeCostKrw=self.carry_over_cost_krw + tot_c,
            handoverDurationSeconds=0.0,
            onCallPreNotified=False,
            qaSummary=qa,
        )
