from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

EpistemicBasis = Literal["fact", "plan", "assumption"]
VersionMode = Literal["ideal", "reality"]
ConditionCode = Literal["A", "B", "C"]
MomentId = Literal["morning", "afternoon", "evening", "night"]
TimeOfDay = Literal["morning", "afternoon", "evening", "night", "day"]
StepKind = Literal[
    "product_action",
    "resident_action",
    "medical_contact",
    "ambulance_dispatch",
    "hospital_handover",
]
ExecutionSource = Literal["live_gemini", "saved_gemini_replay", "deterministic_test_fixture"]


class LocalizedText(BaseModel):
    en: str
    ko: str


class SourceLink(BaseModel):
    title: LocalizedText
    url: str


class MapSourceItem(BaseModel):
    name: str
    attribution: str
    url: str


class HouseModelSourceInfo(BaseModel):
    name: str
    badge: LocalizedText
    note: LocalizedText


class MapSources(BaseModel):
    roadsAndPois: MapSourceItem
    terrain: MapSourceItem
    houses: HouseModelSourceInfo


class PrivacyAndSecurityFlags(BaseModel):
    coordinatesHidden: bool
    contoursHidden: bool
    securityZonesCleared: bool
    personalNamesRemoved: bool
    commercialMartBrandsExcluded: bool


class MapBounds(BaseModel):
    minX: float
    maxX: float
    minZ: float
    maxZ: float


class RoadNode(BaseModel):
    id: str
    x: float
    y: float
    z: float


class RoadEdge(BaseModel):
    id: str
    fromNodeId: str
    toNodeId: str
    highway: str
    widthMeters: float
    lengthMeters: float


class Waterway(BaseModel):
    type: str
    points: list[list[float]]


class FarmlandPlot(BaseModel):
    id: str
    name: LocalizedText
    isModel: bool
    source: Literal["osm", "model"]
    crop: str
    minX: float
    maxX: float
    minZ: float
    maxZ: float
    baseY: float
    polygon: list[list[float]]
    inspectionPoint: list[float]


class VillageStopItem(BaseModel):
    id: str
    name: LocalizedText
    roadNodeId: str
    x: float
    y: float
    z: float
    yawRad: float


class StreetlightItem(BaseModel):
    x: float
    y: float
    z: float
    yawRad: float


class TreePlacementItem(BaseModel):
    x: float
    y: float
    z: float
    variant: int
    scale: float
    yawRad: float


class NightEmergencyInfo(BaseModel):
    available: bool
    basis: EpistemicBasis
    note: LocalizedText
    sourceUrl: str | None = None


class PoiItem(BaseModel):
    id: str
    buildingId: str
    category: str
    name: LocalizedText
    x: float
    y: float
    z: float
    roadNodeId: str
    roadPoint: list[float]
    dronePadPoint: list[float]
    nightDestinationAllowed: bool
    nightEmergency: NightEmergencyInfo | None = None


class HouseItem(BaseModel):
    id: str
    buildingId: str
    isModel: bool
    isResidentHome: bool
    houseVariant: int = 0
    yawRad: float = 0.0
    modelBadge: LocalizedText
    name: LocalizedText
    roadNodeId: str
    interiorPoint: list[float]
    doorPoint: list[float]
    drivewayPolyline: list[list[float]]
    drivewayWidthMeters: float
    drivewayLengthMeters: float


class BuildingBox(BaseModel):
    id: str
    kind: Literal["osm_facility", "osm_building", "model_house"]
    category: str
    isModelHouse: bool
    houseVariant: int | None = None
    yawRad: float | None = None
    name: LocalizedText | None = None
    minX: float
    maxX: float
    minZ: float
    maxZ: float
    baseY: float
    heightMeters: float


class RegionMapData(BaseModel):
    regionId: str
    areaName: LocalizedText
    sources: MapSources
    privacyAndSecurity: PrivacyAndSecurityFlags
    bounds: MapBounds
    roadNodes: list[RoadNode]
    roadEdges: list[RoadEdge]
    waterways: list[Waterway]
    farmlands: list[FarmlandPlot] = Field(default_factory=list)
    stops: list[VillageStopItem] = Field(default_factory=list)
    streetlights: list[StreetlightItem] = Field(default_factory=list)
    trees: list[TreePlacementItem] = Field(default_factory=list)
    pois: list[PoiItem]
    houses: list[HouseItem]
    buildings: list[BuildingBox]


class TerrainSourceInfo(BaseModel):
    name: str
    attribution: str
    resolutionMeters: int


class TerrainData(BaseModel):
    regionId: str
    source: TerrainSourceInfo
    bounds: MapBounds
    gridStepMeters: float
    cols: int
    rows: int
    heights: list[list[float]]


class ProductCapability(BaseModel):
    actionId: str
    essentialForDeparture: bool = True
    label: LocalizedText


class ProductLimitation(BaseModel):
    code: str
    label: LocalizedText


class SpeedSpec(BaseModel):
    value: float
    basis: EpistemicBasis
    source: SourceLink | None = None
    note: LocalizedText


class CostModeSpec(BaseModel):
    perUseKrw: int
    perKmKrw: int
    monthlyReferenceNote: LocalizedText
    basis: EpistemicBasis
    source: SourceLink | None = None


class ProductAvailability(BaseModel):
    availableFromYear: int
    yearBasis: EpistemicBasis
    yearNote: LocalizedText
    regionalBasis: EpistemicBasis
    regionalNote: LocalizedText
    sources: list[SourceLink]


class ProductSpec(BaseModel):
    id: str
    name: LocalizedText
    modelShape: Literal["wrist_ring", "biped_capsule", "quad_rotor", "rounded_pod", "farm_tractor"]
    glbAsset: str | None = None
    canDo: list[ProductCapability]
    cannotDo: list[ProductLimitation]
    movementDomain: Literal[
        "stationary_wearable",
        "resident_home_and_driveway_only",
        "airspace_avoiding_buildings",
        "road_network_only",
        "farmland_only",
    ]
    speedKmh: SpeedSpec
    costPolicy: dict[str, CostModeSpec]
    availability: ProductAvailability


class OsmFacilityRow(BaseModel):
    category: LocalizedText
    presentInOsm: bool
    summary: LocalizedText


class StartedInitiative(BaseModel):
    label: LocalizedText
    basis: EpistemicBasis
    url: str


class MonthlyLivingCostItem(BaseModel):
    amountKrw: int
    basis: EpistemicBasis
    note: LocalizedText


class RegionMeta(BaseModel):
    regionId: str
    name: LocalizedText
    geographyTag: LocalizedText
    alreadyStarted: list[StartedInitiative]
    osmFacilityVerification: list[OsmFacilityRow]
    monthlyLivingCostEstimateKrw: dict[str, dict[str, MonthlyLivingCostItem]]


class PredictionReasons(BaseModel):
    headline: LocalizedText
    points: list[LocalizedText]


class ArrivalIntro(BaseModel):
    headline: LocalizedText
    body: LocalizedText


class WorldFacilityItem(BaseModel):
    id: str
    kind: str
    name: LocalizedText
    basis: EpistemicBasis
    note: LocalizedText


class MomentChoiceItem(BaseModel):
    choiceId: str
    isDefault: bool
    label: LocalizedText
    intentSummary: str


class DayMomentConfig(BaseModel):
    momentId: MomentId
    order: int
    timeOfDay: Literal["morning", "afternoon", "evening", "night"]
    localClockLabel: str
    title: LocalizedText
    prompt: LocalizedText
    questionPlaceholder: LocalizedText
    choices: list[MomentChoiceItem]


class WorldData(BaseModel):
    worldId: str
    regionId: str
    year: int
    versionMode: VersionMode
    worldDataStatus: Literal["human_temporary", "gemini_generated"]
    worldDataBadge: LocalizedText
    worldDataNote: LocalizedText
    isPost2027Prediction: bool
    predictionBanner: LocalizedText
    predictionReasons: PredictionReasons
    arrivalIntro: ArrivalIntro
    monthlyLivingCost: MonthlyLivingCostItem
    products: list[ProductSpec]
    facilities: list[WorldFacilityItem]
    moments: list[DayMomentConfig]


class ResidentProfile(BaseModel):
    id: str
    isVirtual: bool
    label: LocalizedText
    houseId: str


class CarStandbyCondition(BaseModel):
    roadNodeId: str
    label: LocalizedText
    isFartherOutpost: bool


class ScenarioConditions(BaseModel):
    canWalkWithAssist: bool
    mobilitySummary: LocalizedText
    droneAllowed: bool
    weatherSummary: LocalizedText
    carStandby: CarStandbyCondition


class ScenarioHubs(BaseModel):
    nightHospitalPoiId: str
    autonomousCarStandbyPoiId: str
    droneHubPoiId: str
    excludedNightPoiIds: list[str]


class AmbulancePolicy(BaseModel):
    originPoiId: str
    originRoadNodeId: str
    originFoundInOsm: bool
    originBasis: EpistemicBasis
    originNote: LocalizedText
    speedKmh: float
    speedBasis: EpistemicBasis
    stretcherBoardingSeconds: float
    costKrw: int


class HandoverPolicy(BaseModel):
    preNotifiedSeconds: float
    unnotifiedSeconds: float
    basis: EpistemicBasis
    note: LocalizedText


class MedicalContactSpec(BaseModel):
    targetId: Literal["119", "on_call_staff"]
    label: LocalizedText
    badge: LocalizedText
    durationSeconds: float
    costKrw: int


class ScenarioConfig(BaseModel):
    scenarioId: str
    conditionCode: ConditionCode
    regionId: str
    year: int
    versionMode: VersionMode
    timeOfDay: TimeOfDay
    localClockLabel: str
    title: LocalizedText
    conditionBadge: LocalizedText
    isPost2027Prediction: bool
    predictionBanner: LocalizedText
    predictionReasons: PredictionReasons
    resident: ResidentProfile
    conditions: ScenarioConditions
    hubs: ScenarioHubs
    ambulancePolicy: AmbulancePolicy
    handoverPolicy: HandoverPolicy
    medicalContacts: list[MedicalContactSpec]
    maxGeminiTurns: int


class ScenarioSummaryItem(BaseModel):
    scenarioId: str
    conditionCode: ConditionCode
    conditionBadge: LocalizedText
    mobilitySummary: LocalizedText
    weatherSummary: LocalizedText
    carStandbyLabel: LocalizedText
    hasSavedReplay: bool


class RejectedAttempt(BaseModel):
    turn: int
    commonClockSec: float
    toolName: str
    rawArguments: dict[str, str | int | float | bool | None]
    reason: str


class DecisionLogEntry(BaseModel):
    seq: int
    turn: int
    commonClockSec: float
    entryType: Literal["estimate", "accepted", "rejected"]
    toolName: str
    summary: LocalizedText
    detail: str
    isRedecisionAfterRejection: bool = False
    linkedStepIndex: int | None = None


class TokenUsage(BaseModel):
    inputTokens: int = 0
    outputTokens: int = 0
    thoughtTokens: int = 0
    totalTokens: int = 0
    turnCount: int = 0


class SimulationStep(BaseModel):
    stepIndex: int
    kind: StepKind
    actorId: str
    actorLabel: LocalizedText
    actionId: str
    actionLabel: LocalizedText
    isSimulatedConnection: bool
    connectionBadge: LocalizedText | None = None
    assumptionBadge: EpistemicBasis | None = None
    assumptionNote: LocalizedText | None = None
    startSec: float
    endSec: float
    durationSeconds: float
    distanceMeters: float
    costKrw: int
    fromLabel: LocalizedText
    toLabel: LocalizedText
    path3d: list[list[float]]
    reason: LocalizedText
    messageToResident: LocalizedText


class QaVerificationSummary(BaseModel):
    allPassed: bool
    capabilitiesValid: bool
    trajectoriesValid: bool
    housesOffRoadsValid: bool
    commonClockValid: bool
    noMedicalDiagnosisValid: bool
    nonEssentialNoDelayValid: bool = True
    connected119BeforeMoveValid: bool = True
    conditionRulesValid: bool = True
    handoverSpeedupValid: bool = True
    residentNoOutdoorWaitValid: bool = True
    worldProductsValid: bool = True
    farmlandBoundsValid: bool = True
    violations: list[str]


class SimulationResponse(BaseModel):
    scenarioId: str
    momentId: MomentId = "night"
    timeOfDay: Literal["morning", "afternoon", "evening", "night"] = "night"
    choiceId: str | None = None
    userQuestion: str | None = None
    refusedUnrelatedQuestion: bool = False
    refusalMessage: LocalizedText | None = None
    conditionCode: ConditionCode | None = None
    regionId: str
    year: int
    versionMode: VersionMode
    executionSource: ExecutionSource
    savedFromLiveGemini: bool
    modelUsed: str
    executedAtDate: str | None = None
    executedAtIso: str | None = None
    tokenUsage: TokenUsage = Field(default_factory=TokenUsage)
    fallbackReason: str | None = None
    incidentSummary: LocalizedText
    closingMessage: LocalizedText
    steps: list[SimulationStep]
    rejectedAttempts: list[RejectedAttempt]
    decisionLog: list[DecisionLogEntry]
    totalElapsedSeconds: float
    totalCostKrw: int
    carryOverElapsedSeconds: float = 0.0
    carryOverCostKrw: int = 0
    cumulativeElapsedSeconds: float = 0.0
    cumulativeCostKrw: int = 0
    handoverDurationSeconds: float = 0.0
    onCallPreNotified: bool = False
    qaSummary: QaVerificationSummary


class BootstrapResponse(BaseModel):
    world: WorldData
    region: RegionMeta
    scenario: ScenarioConfig
    availableScenarios: list[ScenarioSummaryItem]
    products: list[ProductSpec]
    map: RegionMapData
    terrain: TerrainData
    activeMomentId: MomentId = "morning"
    savedMorningReplay: SimulationResponse | None = None
    savedReplay: SimulationResponse | None = None
    savedMomentReplays: dict[str, SimulationResponse] = Field(default_factory=dict)


class SimulateRequest(BaseModel):
    regionId: str = Field(default="goheung")
    year: int = Field(default=2035)
    versionMode: VersionMode = Field(default="ideal")
    scenarioId: str = Field(default="goheung_2035_ideal_night_a")
    userQuestion: str | None = None
    carryOverElapsedSeconds: float = 0.0
    carryOverCostKrw: int = 0


class SimulateMomentRequest(BaseModel):
    regionId: str = Field(default="goheung")
    year: int = Field(default=2035)
    versionMode: VersionMode = Field(default="ideal")
    momentId: MomentId = Field(default="morning")
    choiceId: str | None = Field(default="morning_till_and_inspect")
    userQuestion: str | None = None
    carryOverElapsedSeconds: float = 0.0
    carryOverCostKrw: int = 0


class HealthResponse(BaseModel):
    ok: bool
    geminiConfigured: bool
    vertexEnterpriseMode: bool
    configuredModel: str
