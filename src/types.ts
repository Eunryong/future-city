export type EpistemicBasis = 'fact' | 'plan' | 'assumption';
export type VersionMode = 'ideal' | 'reality';
export type StepKind = 'product_action' | 'medical_contact';

export interface LocalizedText {
  en: string;
  ko: string;
}

export interface SourceLink {
  title: LocalizedText;
  url: string;
}

export interface MapSourceItem {
  name: string;
  attribution: string;
  url: string;
}

export interface HouseModelSourceInfo {
  name: string;
  badge: LocalizedText;
  note: LocalizedText;
}

export interface MapSources {
  roadsAndPois: MapSourceItem;
  terrain: MapSourceItem;
  houses: HouseModelSourceInfo;
}

export interface PrivacyAndSecurityFlags {
  coordinatesHidden: boolean;
  contoursHidden: boolean;
  securityZonesCleared: boolean;
  personalNamesRemoved: boolean;
  commercialMartBrandsExcluded: boolean;
}

export interface MapBounds {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

export interface RoadNode {
  id: string;
  x: number;
  y: number;
  z: number;
}

export interface RoadEdge {
  id: string;
  fromNodeId: string;
  toNodeId: string;
  highway: string;
  widthMeters: number;
  lengthMeters: number;
}

export interface Waterway {
  type: string;
  points: number[][];
}

export interface NightEmergencyInfo {
  available: boolean;
  basis: EpistemicBasis;
  note: LocalizedText;
  sourceUrl?: string | null;
}

export interface PoiItem {
  id: string;
  buildingId: string;
  category: string;
  name: LocalizedText;
  x: number;
  y: number;
  z: number;
  roadNodeId: string;
  roadPoint: number[];
  dronePadPoint: number[];
  nightDestinationAllowed: boolean;
  nightEmergency?: NightEmergencyInfo | null;
}

export interface HouseItem {
  id: string;
  buildingId: string;
  isModel: boolean;
  isResidentHome: boolean;
  modelBadge: LocalizedText;
  name: LocalizedText;
  roadNodeId: string;
  interiorPoint: number[];
  doorPoint: number[];
  drivewayPolyline: number[][];
  drivewayWidthMeters: number;
  drivewayLengthMeters: number;
}

export interface BuildingBox {
  id: string;
  kind: 'osm_facility' | 'osm_building' | 'model_house';
  category: string;
  isModelHouse: boolean;
  name?: LocalizedText | null;
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
  baseY: number;
  heightMeters: number;
}

export interface RegionMapData {
  regionId: string;
  areaName: LocalizedText;
  sources: MapSources;
  privacyAndSecurity: PrivacyAndSecurityFlags;
  bounds: MapBounds;
  roadNodes: RoadNode[];
  roadEdges: RoadEdge[];
  waterways: Waterway[];
  pois: PoiItem[];
  houses: HouseItem[];
  buildings: BuildingBox[];
}

export interface TerrainSourceInfo {
  name: string;
  attribution: string;
  resolutionMeters: number;
}

export interface TerrainData {
  regionId: string;
  source: TerrainSourceInfo;
  bounds: MapBounds;
  gridStepMeters: number;
  cols: number;
  rows: number;
  heights: number[][];
}

export interface ProductCapability {
  actionId: string;
  label: LocalizedText;
}

export interface ProductLimitation {
  code: string;
  label: LocalizedText;
}

export interface SpeedSpec {
  value: number;
  basis: EpistemicBasis;
  source?: SourceLink | null;
  note: LocalizedText;
}

export interface CostModeSpec {
  perUseKrw: number;
  perKmKrw: number;
  monthlyReferenceNote: LocalizedText;
  basis: EpistemicBasis;
  source?: SourceLink | null;
}

export interface ProductAvailability {
  availableFromYear: number;
  yearBasis: EpistemicBasis;
  yearNote: LocalizedText;
  regionalBasis: EpistemicBasis;
  regionalNote: LocalizedText;
  sources: SourceLink[];
}

export interface ProductSpec {
  id: string;
  name: LocalizedText;
  modelShape: 'wrist_ring' | 'biped_capsule' | 'quad_rotor' | 'rounded_pod';
  canDo: ProductCapability[];
  cannotDo: ProductLimitation[];
  movementDomain:
    | 'stationary_wearable'
    | 'resident_home_and_driveway_only'
    | 'airspace_avoiding_buildings'
    | 'road_network_only';
  speedKmh: SpeedSpec;
  costPolicy: Record<string, CostModeSpec>;
  availability: ProductAvailability;
}

export interface ProductCatalog {
  catalogVersion: string;
  products: ProductSpec[];
}

export interface OsmFacilityRow {
  category: LocalizedText;
  presentInOsm: boolean;
  summary: LocalizedText;
}

export interface StartedInitiative {
  label: LocalizedText;
  basis: EpistemicBasis;
  url: string;
}

export interface MonthlyLivingCostItem {
  amountKrw: number;
  basis: EpistemicBasis;
  note: LocalizedText;
}

export interface RegionMeta {
  regionId: string;
  name: LocalizedText;
  geographyTag: LocalizedText;
  alreadyStarted: StartedInitiative[];
  osmFacilityVerification: OsmFacilityRow[];
  monthlyLivingCostEstimateKrw: Record<string, Record<string, MonthlyLivingCostItem>>;
}

export interface PredictionReasons {
  headline: LocalizedText;
  points: LocalizedText[];
}

export interface ResidentProfile {
  id: string;
  isVirtual: boolean;
  label: LocalizedText;
  houseId: string;
}

export interface ScenarioHubs {
  nightHospitalPoiId: string;
  autonomousCarStandbyPoiId: string;
  droneHubPoiId: string;
  excludedNightPoiIds: string[];
}

export interface MedicalContactSpec {
  targetId: '119' | 'on_call_staff';
  label: LocalizedText;
  badge: LocalizedText;
  durationSeconds: number;
  costKrw: number;
}

export interface ScenarioConfig {
  scenarioId: string;
  regionId: string;
  year: number;
  versionMode: VersionMode;
  timeOfDay: 'night' | 'day';
  localClockLabel: string;
  title: LocalizedText;
  isPost2027Prediction: boolean;
  predictionBanner: LocalizedText;
  predictionReasons: PredictionReasons;
  resident: ResidentProfile;
  hubs: ScenarioHubs;
  medicalContacts: MedicalContactSpec[];
  maxGeminiTurns: number;
}

export interface BootstrapResponse {
  region: RegionMeta;
  scenario: ScenarioConfig;
  products: ProductSpec[];
  map: RegionMapData;
  terrain: TerrainData;
}

export interface SimulateRequest {
  regionId?: string;
  year?: number;
  versionMode?: VersionMode;
  scenarioId?: string;
  forceReplay?: boolean;
}

export interface RejectedAttempt {
  turn: number;
  toolName: string;
  rawArguments: Record<string, string | number | boolean | null>;
  reason: string;
}

export interface SimulationStep {
  stepIndex: number;
  kind: StepKind;
  actorId: string;
  actorLabel: LocalizedText;
  actionId: string;
  actionLabel: LocalizedText;
  isSimulatedConnection: boolean;
  connectionBadge?: LocalizedText | null;
  startSec: number;
  endSec: number;
  durationSeconds: number;
  distanceMeters: number;
  costKrw: number;
  fromLabel: LocalizedText;
  toLabel: LocalizedText;
  path3d: number[][];
  reason: LocalizedText;
  messageToResident: LocalizedText;
}

export interface QaVerificationSummary {
  allPassed: boolean;
  capabilitiesValid: boolean;
  trajectoriesValid: boolean;
  housesOffRoadsValid: boolean;
  commonClockValid: boolean;
  noMedicalDiagnosisValid: boolean;
  violations: string[];
}

export interface SimulationResponse {
  scenarioId: string;
  regionId: string;
  year: number;
  versionMode: VersionMode;
  executionSource: 'live_gemini' | 'saved_replay';
  modelUsed: string;
  fallbackReason?: string | null;
  incidentSummary: LocalizedText;
  closingMessage: LocalizedText;
  steps: SimulationStep[];
  rejectedAttempts: RejectedAttempt[];
  totalElapsedSeconds: number;
  totalCostKrw: number;
  qaSummary: QaVerificationSummary;
}

export interface HealthResponse {
  ok: boolean;
  geminiKeyConfigured: boolean;
  configuredModel: string;
}

export interface paths {
  [key: string]: unknown;
}

export interface components {
  schemas: {
    LocalizedText: LocalizedText;
    SourceLink: SourceLink;
    MapSourceItem: MapSourceItem;
    HouseModelSourceInfo: HouseModelSourceInfo;
    MapSources: MapSources;
    PrivacyAndSecurityFlags: PrivacyAndSecurityFlags;
    MapBounds: MapBounds;
    RoadNode: RoadNode;
    RoadEdge: RoadEdge;
    Waterway: Waterway;
    NightEmergencyInfo: NightEmergencyInfo;
    PoiItem: PoiItem;
    HouseItem: HouseItem;
    BuildingBox: BuildingBox;
    RegionMapData: RegionMapData;
    TerrainSourceInfo: TerrainSourceInfo;
    TerrainData: TerrainData;
    ProductCapability: ProductCapability;
    ProductLimitation: ProductLimitation;
    SpeedSpec: SpeedSpec;
    CostModeSpec: CostModeSpec;
    ProductAvailability: ProductAvailability;
    ProductSpec: ProductSpec;
    ProductCatalog: ProductCatalog;
    OsmFacilityRow: OsmFacilityRow;
    StartedInitiative: StartedInitiative;
    MonthlyLivingCostItem: MonthlyLivingCostItem;
    RegionMeta: RegionMeta;
    PredictionReasons: PredictionReasons;
    ResidentProfile: ResidentProfile;
    ScenarioHubs: ScenarioHubs;
    MedicalContactSpec: MedicalContactSpec;
    ScenarioConfig: ScenarioConfig;
    BootstrapResponse: BootstrapResponse;
    SimulateRequest: SimulateRequest;
    RejectedAttempt: RejectedAttempt;
    SimulationStep: SimulationStep;
    QaVerificationSummary: QaVerificationSummary;
    SimulationResponse: SimulationResponse;
    HealthResponse: HealthResponse;
  };
}
