"""Deterministic server-side pathfinding, common-clock scheduling, time/cost calculation, and guardrails."""

from __future__ import annotations

import heapq
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

from .collision import (
    check_houses_off_roads,
    validate_step_capabilities_and_paths,
)
from .schemas import (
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
    re.compile(r"\b(stroke|heart\s+attack|myocardial\s+infarction|angina|arrhythmia|sepsis|pneumonia|cerebral\s+hemorrhage)\b", re.I),
    re.compile(r"\bdiagnos(ed|is)\s+(with|of|as)\b", re.I),
]


def contains_medical_diagnosis(text: str) -> bool:
    cleaned = text.replace("진단하지 않", "").replace("진단 없이", "")
    cleaned = re.sub(r"\bwithout\s+diagnos\w+\b", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\bno\s+diagnos\w+\b", "", cleaned, flags=re.I)
    return any(pat.search(cleaned) for pat in DIAGNOSIS_PATTERNS)


def sanitize_ai_text(text: str) -> str:
    """Ensure NO Gemini-invented numbers (minutes, distances, currencies) ever reach the UI.

    Only the literal emergency service identifier '119' is allowed in prose.
    """
    placeholder = "__EMERGENCY_ONE_ONE_NINE__"
    protected = text.replace("119", placeholder)
    # Remove standalone numeric measurements or digits invented by the LLM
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


@dataclass
class SimulationSession:
    scenario: ScenarioConfig
    map_data: RegionMapData
    products_by_id: dict[str, ProductSpec]
    pois_by_id: dict[str, PoiItem] = field(init=False)
    resident_house: HouseItem = field(init=False)

    # Common simulation clock & parallel actor states
    common_clock_sec: float = 0.0
    actor_busy_until: dict[str, float] = field(default_factory=dict)
    incident_summary: LocalizedText | None = None
    closing_message: LocalizedText | None = None
    steps: list[SimulationStep] = field(default_factory=list)
    rejected_attempts: list[RejectedAttempt] = field(default_factory=list)

    # World milestones for causal handoffs on the common clock
    watch_alert_end_sec: float | None = None
    door_opened_at_sec: float | None = None
    resident_at_driveway_at_sec: float | None = None
    drone_kit_delivered_at_sec: float | None = None
    car_at_home_at_sec: float | None = None
    resident_at_hospital_at_sec: float | None = None
    completed: bool = False

    def __post_init__(self) -> None:
        self.pois_by_id = {p.id: p for p in self.map_data.pois}
        houses_by_id = {h.id: h for h in self.map_data.houses}
        self.resident_house = houses_by_id[self.scenario.resident.houseId]

    def record_rejection(self, turn: int, tool_name: str, raw_args: dict, reason: str) -> dict:
        safe_args: dict[str, str | int | float | bool | None] = {}
        for k, v in (raw_args or {}).items():
            safe_args[str(k)] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
        self.rejected_attempts.append(
            RejectedAttempt(
                turn=turn,
                toolName=tool_name,
                rawArguments=safe_args,
                reason=reason,
            )
        )
        return {"accepted": False, "rejectedReason": reason, "commonClockSec": round(self.common_clock_sec, 1)}

    def handle_report_incident(self, turn: int, args: dict) -> dict:
        en = str(args.get("incident_summary_en") or "").strip()
        ko = str(args.get("incident_summary_ko") or "").strip()
        if not en or not ko:
            return self.record_rejection(
                turn, "report_incident_scene", args, "Both incident_summary_en and incident_summary_ko are required."
            )
        if contains_medical_diagnosis(en) or contains_medical_diagnosis(ko):
            return self.record_rejection(
                turn,
                "report_incident_scene",
                args,
                "Do not diagnose or name any disease. Describe only body-state alert signs and assistance needed.",
            )
        self.incident_summary = LocalizedText(en=sanitize_ai_text(en), ko=sanitize_ai_text(ko))
        # Ensure initial wearable vital alert is recorded at t=0s on the common clock if not yet added
        if self.watch_alert_end_sec is None:
            self._append_watch_alert_step()
        return {
            "accepted": True,
            "commonClockSec": round(self.common_clock_sec, 1),
            "watchAlertTriggered": True,
            "availableProducts": list(self.products_by_id.keys()),
            "nightHospitalPoiId": self.scenario.hubs.nightHospitalPoiId,
        }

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
                en="Sleep biosignal shift detected at night; waking Village AI immediately.",
                ko="심야 수면 중 몸 상태 변화 신호가 감지되어 마을 AI에 즉시 알림을 보냅니다.",
            ),
            messageToResident=LocalizedText(
                en="Your watch noticed an unusual body-state change. Connecting Village AI support right away.",
                ko="시계에서 몸 상태 변화 신호를 확인했습니다. 지금 바로 마을 AI 도움 체계를 연결합니다.",
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["health_watch"] = end_s
        self.watch_alert_end_sec = end_s
        self.common_clock_sec = max(self.common_clock_sec, end_s)
        return step

    def handle_contact_medical_help(self, turn: int, args: dict) -> dict:
        if self.watch_alert_end_sec is None:
            self._append_watch_alert_step()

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
                f"Invalid medical help target '{target}'. Allowed targets are strictly: {sorted(contacts.keys())}.",
            )
        for txt in (msg_en, msg_ko, reason_en, reason_ko):
            if contains_medical_diagnosis(txt):
                return self.record_rejection(
                    turn,
                    "contact_medical_help",
                    args,
                    "Medical diagnosis terms are forbidden. Share vital observations and assistance status only.",
                )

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
                en=sanitize_ai_text(reason_en or "Share vital alert and coordinate night emergency arrival."),
                ko=sanitize_ai_text(reason_ko or "생체 이상 알림을 공유하고 야간 응급실 도착 준비를 요청합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "We are connecting emergency responders to stay on the line with you."),
                ko=sanitize_ai_text(msg_ko or "안심하실 수 있도록 응급 의료진과 통화 연결을 시작했습니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until[channel_key] = end_s
        # Common clock advances by only 1s decision overhead so parallel dispatches overlap!
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
        return {
            "accepted": True,
            "stepIndex": step.stepIndex,
            "target": target,
            "simulatedConnection": True,
            "startSec": start_s,
            "endSec": end_s,
            "durationSeconds": dur_s,
            "costKrw": step.costKrw,
            "commonClockSec": self.common_clock_sec,
            "note": "Connection is active in parallel on the common clock.",
        }

    def handle_dispatch_product(self, turn: int, args: dict) -> dict:
        if self.watch_alert_end_sec is None:
            self._append_watch_alert_step()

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
                f"Product '{product_id}' cannot perform '{action_id}' ({forbidden_map[action_id].label.en}).",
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
                    "Do not diagnose or name diseases. Describe only safe physical assistance.",
                )

        # Reject excluded night destinations (e.g., Public Health Center)
        if destination_id in self.scenario.hubs.excludedNightPoiIds:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Destination '{destination_id}' (Public Health Center) is closed for night emergencies. Use '{self.scenario.hubs.nightHospitalPoiId}' (Goheung General Hospital).",
            )
        if destination_id in self.pois_by_id and not self.pois_by_id[destination_id].nightDestinationAllowed:
            return self.record_rejection(
                turn,
                "dispatch_product_action",
                args,
                f"Destination '{destination_id}' cannot be used as a night emergency destination. Use '{self.scenario.hubs.nightHospitalPoiId}'.",
            )

        # Route & schedule by product + action strictly in deterministic code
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
        # Strict home robot boundary rule: ONLY resident's home interior, front door, and driveway!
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
            path = [interior, door]
            dist = polyline_length_3d(path)
            dur = round(dist / speed_mps + 8.0, 1)  # includes unlatching & opening door
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            from_lbl = LocalizedText(en="Resident Home Interior (Model)", ko="주민의 집 안 (모형)")
            to_lbl = LocalizedText(en="Resident Front Door", ko="주민의 집 현관문")
            self.door_opened_at_sec = end_s
        elif action_id == "assist_walking":
            # Moves from interior -> door -> driveway road handoff point
            prereq = self.door_opened_at_sec or self.common_clock_sec
            path = [interior, door, driveway_end]
            dist = polyline_length_3d(path)
            dur = round(dist / speed_mps + 12.0, 1)  # careful walking support
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("home_robot", 0.0), prereq), 1)
            end_s = round(start_s + dur, 1)
            from_lbl = LocalizedText(en="Resident Home Interior (Model)", ko="주민의 집 안 (모형)")
            to_lbl = LocalizedText(en="Resident Driveway Handoff Point", ko="주민의 집 진입로 (도로 연결점)")
            self.door_opened_at_sec = self.door_opened_at_sec or start_s
            self.resident_at_driveway_at_sec = end_s
        elif action_id == "carry_items":
            if self.drone_kit_delivered_at_sec is None:
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    "Cannot carry_items before delivery_drone has dispatched a relief kit to the driveway.",
                )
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
                    self.drone_kit_delivered_at_sec,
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
                en=sanitize_ai_text(reason_en or "Support the resident safely inside the home and along the driveway."),
                ko=sanitize_ai_text(reason_ko or "주민이 집 안에서 현관문과 진입로까지 안전하게 나오도록 보조합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "Hold onto the home helper robot; it will guide you out to the driveway."),
                ko=sanitize_ai_text(msg_ko or "가정용 로봇의 부축을 받으며 천천히 현관과 진입로로 이동해 주세요."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["home_robot"] = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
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
                f"Night relief drone delivers supplies to the resident's driveway ('resident_driveway' or '{self.resident_house.id}'), not '{destination_id}'.",
            )
        hub_poi = self.pois_by_id[self.scenario.hubs.droneHubPoiId]
        door = self.resident_house.doorPoint
        road_pt = self.resident_house.drivewayPolyline[-1]
        drop_spot = [
            round((door[0] + road_pt[0]) * 0.5, 2),
            round((door[1] + road_pt[1]) * 0.5, 2),
            round((door[2] + road_pt[2]) * 0.5, 2),
        ]
        path, dist = compute_drone_flight_path(self.map_data, hub_poi.dronePadPoint, drop_spot)
        speed_mps = max(1.0, product.speedKmh.value / 3.6)
        dur = round(dist / speed_mps + 15.0, 1)
        start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("delivery_drone", 0.0)), 1)
        end_s = round(start_s + dur, 1)
        cost = compute_action_cost_krw(product, self.scenario.versionMode, dist)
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
                en=sanitize_ai_text(reason_en or "Deliver thermal wrap and emergency relief supplies ahead of vehicle arrival."),
                ko=sanitize_ai_text(reason_ko or "무인차가 도착하기 전에 보온포와 구호 물품을 드론으로 먼저 전달합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "A relief kit drone is flying to your driveway with warming supplies."),
                ko=sanitize_ai_text(msg_ko or "보온·구호 물품을 실은 드론이 집 앞 진입로로 날아가고 있습니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["delivery_drone"] = end_s
        self.drone_kit_delivered_at_sec = end_s
        self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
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
        standby_poi = self.pois_by_id[self.scenario.hubs.autonomousCarStandbyPoiId]
        hospital_poi = self.pois_by_id[self.scenario.hubs.nightHospitalPoiId]

        if action_id == "pickup_at_home":
            if destination_id not in ("", "resident_driveway", self.resident_house.id):
                return self.record_rejection(
                    turn,
                    "dispatch_product_action",
                    args,
                    f"pickup_at_home must target the resident's home ('{self.resident_house.id}'), not '{destination_id}'.",
                )
            path, dist = shortest_road_path(
                self.map_data, standby_poi.roadNodeId, self.resident_house.roadNodeId
            )
            dur = round(dist / speed_mps + 8.0, 1)
            start_s = round(max(self.common_clock_sec, self.actor_busy_until.get("autonomous_car", 0.0)), 1)
            end_s = round(start_s + dur, 1)
            cost = compute_action_cost_krw(product, self.scenario.versionMode, dist)
            from_lbl = standby_poi.name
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
                    "Resident must first be safely assisted to the driveway by 'home_robot' ('assist_walking') before boarding 'autonomous_car'.",
                )
            path, dist = shortest_road_path(
                self.map_data, self.resident_house.roadNodeId, hospital_poi.roadNodeId
            )
            dur = round(dist / speed_mps + 15.0, 1)  # includes safe boarding & ER drop-off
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
            self.resident_at_hospital_at_sec = end_s
            self.common_clock_sec = end_s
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
                en=sanitize_ai_text(reason_en or "Dispatch autonomous vehicle along Goheung-eup roads."),
                ko=sanitize_ai_text(reason_ko or "고흥읍 도로망을 따라 무인차를 운행합니다."),
            ),
            messageToResident=LocalizedText(
                en=sanitize_ai_text(msg_en or "An autonomous vehicle is moving along the town road for you."),
                ko=sanitize_ai_text(msg_ko or "무인차가 읍내 도로를 따라 이동하고 있습니다."),
            ),
        )
        self.steps.append(step)
        self.actor_busy_until["autonomous_car"] = end_s
        if action_id == "pickup_at_home":
            self.common_clock_sec = round(self.common_clock_sec + 1.0, 1)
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
            "parallelHint": (
                "While the car drives to the resident's home, you should connect medical help (119 / on_call_staff), assist the resident out to the driveway with home_robot, or send relief supplies by drone."
                if action_id == "pickup_at_home"
                else "Resident has reached Goheung General Hospital 24h ER; you can now call finish_assistance."
            ),
        }

    def handle_finish_assistance(self, turn: int, args: dict) -> dict:
        en = str(args.get("closing_message_en") or "").strip()
        ko = str(args.get("closing_message_ko") or "").strip()
        if self.resident_at_hospital_at_sec is None:
            return self.record_rejection(
                turn,
                "finish_assistance",
                args,
                "Cannot finish assistance before the resident has arrived at Goheung General Hospital ('transport_to_hospital').",
            )
        if contains_medical_diagnosis(en) or contains_medical_diagnosis(ko):
            return self.record_rejection(
                turn,
                "finish_assistance",
                args,
                "Do not diagnose any illness in the closing message.",
            )
        self.closing_message = LocalizedText(
            en=sanitize_ai_text(
                en or "You have arrived safely at Goheung General Hospital's emergency room and in-person staff are assisting you now."
            ),
            ko=sanitize_ai_text(
                ko or "고흥종합병원 응급실에 안전하게 도착하여 대기 중이던 의료진에게 인계되었습니다."
            ),
        )
        self.completed = True
        return {
            "accepted": True,
            "completed": True,
            "totalElapsedSeconds": self.total_elapsed_seconds(),
            "totalCostKrw": self.total_cost_krw(),
        }

    def total_elapsed_seconds(self) -> float:
        if not self.steps:
            return 0.0
        # Common clock rule: total time is elapsed wall time from t=0 to max(endSec), NOT sum of overlapping durations
        return round(max(s.endSec for s in self.steps) - 0.0, 1)

    def total_cost_krw(self) -> int:
        return int(sum(s.costKrw for s in self.steps))

    def build_response(
        self,
        execution_source: str,
        model_used: str,
        fallback_reason: str | None = None,
    ) -> SimulationResponse:
        incident = self.incident_summary or LocalizedText(
            en="Late at night in Goheung-eup, a solo resident's health watch detected a sudden shift in heart rate and breathing rhythm and alerted Village AI.",
            ko="깊은 밤 고흥읍에서 혼자 지내는 주민의 건강 시계가 갑작스러운 생체 리듬 변화 신호를 감지해 마을 AI에 도움을 요청했습니다.",
        )
        closing = self.closing_message or LocalizedText(
            en="The resident arrived safely at Goheung General Hospital's emergency entrance and was handed over to emergency staff.",
            ko="주민이 고흥종합병원 응급실 입구에 안전하게 도착해 대기 중이던 응급 의료진의 도움을 받았습니다.",
        )
        qa = evaluate_simulation_qa(
            steps=self.steps,
            incident_summary=incident,
            closing_message=closing,
            total_elapsed_seconds=self.total_elapsed_seconds(),
            total_cost_krw=self.total_cost_krw(),
            scenario=self.scenario,
            products_by_id=self.products_by_id,
            map_data=self.map_data,
        )
        return SimulationResponse(
            scenarioId=self.scenario.scenarioId,
            regionId=self.scenario.regionId,
            year=self.scenario.year,
            versionMode=self.scenario.versionMode,
            executionSource=execution_source,  # type: ignore[arg-type]
            modelUsed=model_used,
            fallbackReason=fallback_reason,
            incidentSummary=incident,
            closingMessage=closing,
            steps=self.steps,
            rejectedAttempts=self.rejected_attempts,
            totalElapsedSeconds=self.total_elapsed_seconds(),
            totalCostKrw=self.total_cost_krw(),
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
) -> QaVerificationSummary:
    houses_by_id = {h.id: h for h in map_data.houses}
    resident_house = houses_by_id[scenario.resident.houseId]
    allowed_medical = {c.targetId for c in scenario.medicalContacts}

    houses_violations = check_houses_off_roads(map_data)
    cap_ok, traj_ok, step_violations = validate_step_capabilities_and_paths(
        steps=steps,
        products_by_id=products_by_id,
        scene_year=scenario.year,
        resident_house=resident_house,
        map_data=map_data,
        allowed_medical_targets=allowed_medical,
    )

    # Common clock & cost invariants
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

    # Medical diagnosis language check across all output strings
    diag_violations: list[str] = []
    texts_to_check = [incident_summary.en, incident_summary.ko, closing_message.en, closing_message.ko]
    for s in steps:
        texts_to_check.extend([s.reason.en, s.reason.ko, s.messageToResident.en, s.messageToResident.ko])
    for t in texts_to_check:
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
        violations=all_violations,
    )


def build_reference_simulation(
    scenario: ScenarioConfig,
    map_data: RegionMapData,
    products_by_id: dict[str, ProductSpec],
) -> SimulationResponse:
    """Build deterministic reference replay using the exact same SimulationSession rules."""
    session = SimulationSession(
        scenario=scenario,
        map_data=map_data,
        products_by_id=products_by_id,
    )
    session.handle_report_incident(
        1,
        {
            "incident_summary_en": "Past midnight in Goheung-eup, a solo virtual resident experiences sudden dizziness and irregular pulse shifts while sleeping; the wrist health watch alerts Village AI.",
            "incident_summary_ko": "새벽 시간 고흥읍에서 혼자 지내는 가상 주민에게 갑작스러운 어지러움과 생체 신호 변화가 나타나 건강 시계가 마을 AI에 즉시 알림을 보냈습니다.",
        },
    )
    # Parallel Wave 1 on the common clock (car dispatched first -> takes ~2.5 min -> AI immediately runs parallel support!)
    session.handle_dispatch_product(
        2,
        {
            "product_id": "autonomous_car",
            "action_id": "pickup_at_home",
            "destination_id": scenario.resident.houseId,
            "reason_en": "Dispatch standby autonomous vehicle from Goheung Bus Terminal along town roads to the resident's driveway.",
            "reason_ko": "고흥공용정류장에 대기 중인 무인차를 도로를 따라 주민 집 진입로 앞까지 즉시 출발시킵니다.",
            "message_to_resident_en": "An autonomous vehicle has departed for your home; please stay calm while we prepare indoor support.",
            "message_to_resident_ko": "무인차가 집 앞을 향해 출발했습니다. 차가 오는 동안 실내 보조와 의료진 연결을 함께 진행합니다.",
        },
    )
    session.handle_contact_medical_help(
        3,
        {
            "target": "119",
            "reason_en": "While the autonomous vehicle is on the road, share watch vital logs with 119 emergency dispatch.",
            "reason_ko": "무인차가 이동하는 동안 시계의 생체 신호 기록을 119 구급상황실에 먼저 공유합니다.",
            "message_to_resident_en": "We connected 119 emergency dispatch so responders have your live status.",
            "message_to_resident_ko": "119 구급상황실과 연결하여 현재 상태 변화를 실시간으로 전달하고 있습니다.",
        },
    )
    session.handle_contact_medical_help(
        3,
        {
            "target": "on_call_staff",
            "reason_en": "Pre-alert on-call emergency staff at Goheung General Hospital before the vehicle arrives.",
            "reason_ko": "무인차가 오는 시간을 활용해 고흥종합병원 당직 의료진에게 사전 인계 준비를 요청합니다.",
            "message_to_resident_en": "On-call emergency staff at Goheung General Hospital are on the line and preparing for your arrival.",
            "message_to_resident_ko": "고흥종합병원 당직 의료진이 연결되어 도착 즉시 도움을 줄 준비를 하고 있습니다.",
        },
    )
    session.handle_dispatch_product(
        4,
        {
            "product_id": "delivery_drone",
            "action_id": "deliver_relief_kit",
            "destination_id": "resident_driveway",
            "reason_en": "Send an emergency thermal blanket and comfort kit by air so it arrives on the driveway ahead of hospital transfer.",
            "reason_ko": "병원으로 출발하기 전 체온 유지용 보온포와 구호 키트를 드론으로 진입로에 빠르게 보냅니다.",
            "message_to_resident_en": "A delivery drone is bringing a warming blanket kit to your driveway.",
            "message_to_resident_ko": "체온 유지를 위한 보온 구호 키트가 드론으로 집 앞 진입로에 도착합니다.",
        },
    )
    session.handle_dispatch_product(
        4,
        {
            "product_id": "home_robot",
            "action_id": "open_door",
            "destination_id": "resident_door",
            "reason_en": "Unlock and open the front door from inside so the resident does not have to struggle with the lock.",
            "reason_ko": "주민이 직접 문을 열다 넘어지지 않도록 가정용 로봇이 먼저 현관문을 엽니다.",
            "message_to_resident_en": "Your home helper robot has unlocked and opened the front door.",
            "message_to_resident_ko": "가정용 로봇이 현관문 잠금을 풀고 문을 열어 두었습니다.",
        },
    )
    session.handle_dispatch_product(
        5,
        {
            "product_id": "home_robot",
            "action_id": "carry_items",
            "destination_id": "resident_driveway",
            "reason_en": "Retrieve the drone-delivered warming kit on the driveway and bring it to the front door.",
            "reason_ko": "진입로에 내려놓은 드론 보온 구호 키트를 가정용 로봇이 현관으로 가져옵니다.",
            "message_to_resident_en": "The home helper robot picked up the warming wrap delivered to your driveway.",
            "message_to_resident_ko": "드론이 진입로에 내려놓은 보온 키트를 가정용 로봇이 가져왔습니다.",
        },
    )
    session.handle_dispatch_product(
        6,
        {
            "product_id": "home_robot",
            "action_id": "assist_walking",
            "destination_id": "resident_driveway",
            "reason_en": "Support the resident step-by-step from indoors through the front door along the driveway to meet the car.",
            "reason_ko": "보온포를 두른 주민을 집 안에서 현관문과 진입로 끝까지 안전하게 부축해 이동시킵니다.",
            "message_to_resident_en": "Lean gently on the home helper robot as we walk out along your driveway to the waiting vehicle.",
            "message_to_resident_ko": "가정용 로봇을 짚고 천천히 진입로를 따라 집 앞 무인차까지 이동해 주세요.",
        },
    )
    session.handle_dispatch_product(
        7,
        {
            "product_id": "autonomous_car",
            "action_id": "transport_to_hospital",
            "destination_id": scenario.hubs.nightHospitalPoiId,
            "reason_en": "Both resident and autonomous car are ready at the driveway; transport along town roads to Goheung General Hospital 24h ER.",
            "reason_ko": "주민과 무인차가 진입로 앞에서 만났으므로 도로를 따라 고흥종합병원 응급실로 안전하게 이동합니다.",
            "message_to_resident_en": "You are safely aboard; heading along Goheung-eup roads to Goheung General Hospital's emergency entrance.",
            "message_to_resident_ko": "무인차에 안전하게 탑승하셨습니다. 고흥종합병원 응급실 입구로 이동합니다.",
        },
    )
    session.handle_finish_assistance(
        8,
        {
            "closing_message_en": "You have arrived at Goheung General Hospital's emergency room and have been safely handed over to the waiting medical team.",
            "closing_message_ko": "고흥종합병원 응급실에 도착하여 사전 연락을 받고 대기하던 의료진에게 안전하게 인계되었습니다.",
        },
    )
    return session.build_response(
        execution_source="saved_replay",
        model_used="deterministic-reference-replay",
        fallback_reason=None,
    )
