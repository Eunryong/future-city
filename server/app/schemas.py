from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

EpistemicBasis = Literal["fact", "plan", "assumption"]
VersionMode = Literal["ideal", "reality"]
StepKind = Literal["product_action", "medical_contact"]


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
    modelShape: Literal["wrist_ring", "biped_capsule", "quad_rotor", "rounded_pod"]
    canDo: list[ProductCapability]
    cannotDo: list[ProductLimitation]
    movementDomain: Literal[
        "stationary_wearable",
        "resident_home_and_driveway_only",
        "airspace_avoiding_buildings",
        "road_network_only",
    ]
    speedKmh: SpeedSpec
    costPolicy: dict[str, CostModeSpec]
    availability: ProductAvailability


class ProductCatalog(BaseModel):
    catalogVersion: str
    products: list[ProductSpec]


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


class ResidentProfile(BaseModel):
    id: str
    isVirtual: bool
    label: LocalizedText
    houseId: str


class ScenarioHubs(BaseModel):
    nightHospitalPoiId: str
    autonomousCarStandbyPoiId: str
    droneHubPoiId: str
    excludedNightPoiIds: list[str]


class MedicalContactSpec(BaseModel):
    targetId: Literal["119", "on_call_staff"]
    label: LocalizedText
    badge: LocalizedText
    durationSeconds: float
    costKrw: int


class ScenarioConfig(BaseModel):
    scenarioId: str
    regionId: str
    year: int
    versionMode: VersionMode
    timeOfDay: Literal["night", "day"]
    localClockLabel: str
    title: LocalizedText
    isPost2027Prediction: bool
    predictionBanner: LocalizedText
    predictionReasons: PredictionReasons
    resident: ResidentProfile
    hubs: ScenarioHubs
    medicalContacts: list[MedicalContactSpec]
    maxGeminiTurns: int


class BootstrapResponse(BaseModel):
    region: RegionMeta
    scenario: ScenarioConfig
    products: list[ProductSpec]
    map: RegionMapData
    terrain: TerrainData


class SimulateRequest(BaseModel):
    regionId: str = Field(default="goheung")
    year: int = Field(default=2035)
    versionMode: VersionMode = Field(default="ideal")
    scenarioId: str = Field(default="goheung_2035_ideal_night_illness")
    forceReplay: bool = Field(default=False)


class RejectedAttempt(BaseModel):
    turn: int
    toolName: str
    rawArguments: dict[str, str | int | float | bool | None]
    reason: str


class SimulationStep(BaseModel):
    stepIndex: int
    kind: StepKind
    actorId: str
    actorLabel: LocalizedText
    actionId: str
    actionLabel: LocalizedText
    isSimulatedConnection: bool
    connectionBadge: LocalizedText | None = None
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
    violations: list[str]


class SimulationResponse(BaseModel):
    scenarioId: str
    regionId: str
    year: int
    versionMode: VersionMode
    executionSource: Literal["live_gemini", "saved_replay"]
    modelUsed: str
    fallbackReason: str | None = None
    incidentSummary: LocalizedText
    closingMessage: LocalizedText
    steps: list[SimulationStep]
    rejectedAttempts: list[RejectedAttempt]
    totalElapsedSeconds: float
    totalCostKrw: int
    qaSummary: QaVerificationSummary


class HealthResponse(BaseModel):
    ok: bool
    geminiKeyConfigured: bool
    configuredModel: str
