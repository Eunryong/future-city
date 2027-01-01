import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { components } from '../types';
import { pickText, type Locale } from '../i18n/messages';
import {
  instantiatePrototypeMesh,
  loadAllVillageModels,
  type LoadedMeshPrototype,
  type ModelKey,
} from './AssetLoader';
import { ProductActorsGroup, type ActorFrameState } from './ProductActors';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationStep = components['schemas']['SimulationStep'];

interface PinEntry {
  id: string;
  worldPos: THREE.Vector3;
  el: HTMLElement;
  getText: (locale: Locale) => string;
  getBadge?: (locale: Locale) => string;
  variant: 'hospital' | 'facility' | 'resident' | 'farmland' | 'model';
  isVisible: (ctx: {
    tod: SceneTimeOfDay;
    preset: CameraPreset;
    clockSec: number;
    dist: number;
    frame: ActorFrameState | null;
  }) => boolean;
}

export type CameraPreset = 'follow' | 'home' | 'field' | 'map';
export type SceneTimeOfDay = 'morning' | 'afternoon' | 'evening' | 'night';

const SKY_PALETTES: Record<
  SceneTimeOfDay,
  {
    skyHex: number;
    fogHex: number;
    fogDensity: number;
    hemiSky: number;
    hemiGround: number;
    hemiIntensity: number;
    sunColor: number;
    sunIntensity: number;
    sunPos: [number, number, number];
    terrainTint: number;
    exposure: number;
  }
> = {
  morning: {
    skyHex: 0xdcecf7,
    fogHex: 0xe7efe7,
    fogDensity: 0.00016,
    hemiSky: 0xfff8eb,
    hemiGround: 0x7c9666,
    hemiIntensity: 1.35,
    sunColor: 0xfff0cc,
    sunIntensity: 1.85,
    sunPos: [620, 520, 280],
    terrainTint: 0xffffff,
    exposure: 1.06,
  },
  afternoon: {
    skyHex: 0xc4e2fa,
    fogHex: 0xddecf7,
    fogDensity: 0.00013,
    hemiSky: 0xffffff,
    hemiGround: 0x769262,
    hemiIntensity: 1.44,
    sunColor: 0xfffdf5,
    sunIntensity: 2.0,
    sunPos: [180, 920, 140],
    terrainTint: 0xffffff,
    exposure: 1.09,
  },
  evening: {
    skyHex: 0xf0c299,
    fogHex: 0xeacbb0,
    fogDensity: 0.00018,
    hemiSky: 0xffd7b0,
    hemiGround: 0x6e7555,
    hemiIntensity: 1.2,
    sunColor: 0xffa454,
    sunIntensity: 1.72,
    sunPos: [-680, 270, 320],
    terrainTint: 0xf7e0c8,
    exposure: 1.03,
  },
  night: {
    skyHex: 0x0b1320,
    fogHex: 0x0d1726,
    fogDensity: 0.00024,
    hemiSky: 0x5c82bf,
    hemiGround: 0x162438,
    hemiIntensity: 0.95,
    sunColor: 0xb6d8ff,
    sunIntensity: 1.05,
    sunPos: [-520, 860, -380],
    terrainTint: 0x2c4058,
    exposure: 1.0,
  },
};

export class VillageScene {
  private readonly container: HTMLElement;
  private readonly labelLayer: HTMLElement;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly controls: OrbitControls;
  private readonly pins = new Map<string, PinEntry>();

  private readonly bootstrap: BootstrapResponse;
  private readonly hemiLight: THREE.HemisphereLight;
  private readonly sunLight: THREE.DirectionalLight;
  private terrainMat: THREE.MeshStandardMaterial | null = null;
  private nightStars: THREE.Points | null = null;
  private actors: ProductActorsGroup | null = null;
  private latestFrame: ActorFrameState | null = null;

  private locale: Locale = 'en';
  private timeOfDay: SceneTimeOfDay = 'morning';
  private cameraPreset: CameraPreset = 'follow';
  private currentClockSec = 0;
  private pendingSteps: SimulationStep[] = [];
  private animId = 0;
  private startPerfMs = performance.now();

  private readonly residentDoorPos = new THREE.Vector3();
  private readonly residentDriveEndPos = new THREE.Vector3();
  private readonly neighborDriveEndPos = new THREE.Vector3();
  private readonly fieldInspectPos = new THREE.Vector3();
  private readonly fieldCenterPos = new THREE.Vector3();
  private readonly marketRoadPos = new THREE.Vector3();
  private readonly marketBldgPos = new THREE.Vector3();
  private readonly hospitalBldgPos = new THREE.Vector3();

  public instancedHouseCount = 0;
  public instancedTreeCount = 0;

  constructor(container: HTMLElement, bootstrap: BootstrapResponse, initialLocale: Locale) {
    this.container = container;
    this.bootstrap = bootstrap;
    this.locale = initialLocale;

    this.scene = new THREE.Scene();
    const w = Math.max(320, container.clientWidth || 980);
    const h = Math.max(260, container.clientHeight || 620);

    this.camera = new THREE.PerspectiveCamera(48, w / h, 0.6, 9000);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    container.appendChild(this.renderer.domElement);

    this.labelLayer = document.createElement('div');
    this.labelLayer.className = 'scene-label-layer';
    container.appendChild(this.labelLayer);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.485;
    this.controls.minDistance = 4;
    this.controls.maxDistance = 3200;

    this.hemiLight = new THREE.HemisphereLight(0xfff8eb, 0x7c9666, 1.35);
    this.sunLight = new THREE.DirectionalLight(0xfff0cc, 1.85);
    this.scene.add(this.hemiLight, this.sunLight);

    const resHouse = bootstrap.map.houses.find((hs) => hs.isResidentHome) || bootstrap.map.houses[0];
    const dPt = resHouse.doorPoint;
    const drvEnd = resHouse.drivewayPolyline[resHouse.drivewayPolyline.length - 1];
    this.residentDoorPos.set(dPt[0], dPt[1], dPt[2]);
    this.residentDriveEndPos.set(drvEnd[0], drvEnd[1], drvEnd[2]);

    const nbHouse =
      bootstrap.map.houses.find((hs) => hs.id === 'home_model_002') ||
      bootstrap.map.houses.find((hs) => !hs.isResidentHome) ||
      resHouse;
    const nbDrv = nbHouse.drivewayPolyline[nbHouse.drivewayPolyline.length - 1];
    this.neighborDriveEndPos.set(nbDrv[0], nbDrv[1], nbDrv[2]);

    const primaryField = (bootstrap.map.farmlands ?? [])[0];
    if (primaryField) {
      this.fieldInspectPos.set(
        primaryField.inspectionPoint[0],
        primaryField.inspectionPoint[1],
        primaryField.inspectionPoint[2],
      );
      this.fieldCenterPos.set(
        (primaryField.minX + primaryField.maxX) * 0.5,
        primaryField.baseY,
        (primaryField.minZ + primaryField.maxZ) * 0.5,
      );
    } else {
      this.fieldInspectPos.set(dPt[0] + 18, dPt[1], dPt[2]);
      this.fieldCenterPos.set(dPt[0] + 45, dPt[1], dPt[2]);
    }

    const mktPoi = bootstrap.map.pois.find((p) => p.id === 'poi_goheung_traditional_market');
    if (mktPoi) {
      this.marketRoadPos.set(mktPoi.roadPoint[0], mktPoi.roadPoint[1], mktPoi.roadPoint[2]);
      this.marketBldgPos.set(mktPoi.x, mktPoi.y, mktPoi.z);
    }
    const hospPoi =
      bootstrap.map.pois.find((p) => p.id === bootstrap.scenario.hubs.nightHospitalPoiId) ||
      bootstrap.map.pois[0];
    this.hospitalBldgPos.set(hospPoi.x, hospPoi.y, hospPoi.z);

    this.buildNightSkyStars();
    this.buildCopernicusTerrain(bootstrap.terrain);
    this.buildWaterways(bootstrap.map);
    this.buildFarmlands(bootstrap.map);
    this.buildOsmRoadsAndDriveways(bootstrap.map);
    this.registerLandmarkPins(bootstrap);

    this.setTimeOfDay('morning');
    this.setCameraPreset('follow', true);
    this.refreshPinLabels();

    window.addEventListener('resize', this.handleResize);
    this.animate();
  }

  public async loadModelsAndPopulate(): Promise<void> {
    const models = await loadAllVillageModels('/models');
    this.buildInstancedVillageAndFacilities(this.bootstrap, models);

    const resHouse = this.bootstrap.map.houses.find((hs) => hs.isResidentHome) || this.bootstrap.map.houses[0];
    const nbHouse =
      this.bootstrap.map.houses.find((hs) => hs.id === 'home_model_002') ||
      this.bootstrap.map.houses.find((hs) => !hs.isResidentHome) ||
      null;
    const primaryField = (this.bootstrap.map.farmlands ?? [])[0] ?? null;
    const hospitalPoi =
      this.bootstrap.map.pois.find((p) => p.id === this.bootstrap.scenario.hubs.nightHospitalPoiId) ||
      this.bootstrap.map.pois[0];
    const standbyPoi =
      this.bootstrap.map.pois.find((p) => p.id === this.bootstrap.scenario.hubs.autonomousCarStandbyPoiId) ||
      hospitalPoi;
    const marketPoi =
      this.bootstrap.map.pois.find((p) => p.id === 'poi_goheung_traditional_market') ?? null;

    this.actors = new ProductActorsGroup(
      resHouse,
      nbHouse,
      primaryField,
      standbyPoi,
      marketPoi,
      hospitalPoi,
      models,
    );
    this.actors.setTimeOfDay(this.timeOfDay);
    this.actors.setSteps(this.pendingSteps);
    this.latestFrame = this.actors.updateAtClock(this.currentClockSec, 0);
    this.scene.add(this.actors.root);

    this.setCameraPreset(this.cameraPreset, true);
    this.renderer.render(this.scene, this.camera);
    this.updatePinProjections();
  }

  public setTimeOfDay(tod: SceneTimeOfDay): void {
    this.timeOfDay = tod;
    const pal = SKY_PALETTES[tod];
    this.scene.background = new THREE.Color(pal.skyHex);
    this.scene.fog = new THREE.FogExp2(pal.fogHex, pal.fogDensity);
    this.hemiLight.color.setHex(pal.hemiSky);
    this.hemiLight.groundColor.setHex(pal.hemiGround);
    this.hemiLight.intensity = pal.hemiIntensity;
    this.sunLight.color.setHex(pal.sunColor);
    this.sunLight.intensity = pal.sunIntensity;
    this.sunLight.position.set(pal.sunPos[0], pal.sunPos[1], pal.sunPos[2]);
    this.renderer.toneMappingExposure = pal.exposure;

    if (this.terrainMat) {
      this.terrainMat.color.setHex(pal.terrainTint);
    }
    if (this.nightStars) {
      this.nightStars.visible = tod === 'night';
    }
    this.actors?.setTimeOfDay(tod);
  }

  private buildNightSkyStars(): void {
    const count = 360;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const theta = (i * 2.39996) % (Math.PI * 2);
      const radius = 2500 + (i % 7) * 230;
      positions[i * 3] = Math.cos(theta) * radius;
      positions[i * 3 + 1] = 480 + ((i * 37) % 920);
      positions[i * 3 + 2] = Math.sin(theta) * radius;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({ color: 0xcbe0fa, size: 4.2, sizeAttenuation: true });
    this.nightStars = new THREE.Points(geo, mat);
    this.nightStars.visible = false;
    this.scene.add(this.nightStars);
  }

  private buildCopernicusTerrain(terrain: BootstrapResponse['terrain']): void {
    const width = terrain.bounds.maxX - terrain.bounds.minX;
    const depth = terrain.bounds.maxZ - terrain.bounds.minZ;
    const geo = new THREE.PlaneGeometry(width, depth, terrain.cols - 1, terrain.rows - 1);
    geo.rotateX(-Math.PI / 2);

    const pos = geo.attributes.position;
    const colors = new Float32Array(pos.count * 3);
    const valleyCol = new THREE.Color(0x98b578);
    const slopeCol = new THREE.Color(0x789860);
    const ridgeCol = new THREE.Color(0x5b7c50);

    for (let r = 0; r < terrain.rows; r++) {
      for (let c = 0; c < terrain.cols; c++) {
        const idx = r * terrain.cols + c;
        const h = terrain.heights[r][c];
        pos.setX(idx, terrain.bounds.minX + c * terrain.gridStepMeters);
        pos.setY(idx, h);
        pos.setZ(idx, terrain.bounds.minZ + r * terrain.gridStepMeters);

        const t = Math.min(1, h / 135);
        const col =
          t < 0.4 ? valleyCol.clone().lerp(slopeCol, t / 0.4) : slopeCol.clone().lerp(ridgeCol, (t - 0.4) / 0.6);
        colors[idx * 3] = col.r;
        colors[idx * 3 + 1] = col.g;
        colors[idx * 3 + 2] = col.b;
      }
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.computeVertexNormals();

    this.terrainMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.94,
      metalness: 0.02,
    });
    this.scene.add(new THREE.Mesh(geo, this.terrainMat));
  }

  private buildWaterways(mapData: BootstrapResponse['map']): void {
    const mat = new THREE.LineBasicMaterial({ color: 0x6ba7c2, transparent: true, opacity: 0.85 });
    for (const ww of mapData.waterways) {
      if (ww.points.length < 2) continue;
      const pts = ww.points.map((p) => new THREE.Vector3(p[0], p[1] + 0.25, p[2]));
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      this.scene.add(new THREE.Line(geo, mat));
    }
  }

  private buildFarmlands(mapData: BootstrapResponse['map']): void {
    const soilMat = new THREE.MeshStandardMaterial({
      color: 0x8c6b4a,
      roughness: 0.92,
      metalness: 0.02,
      side: THREE.DoubleSide,
    });
    const ridgeDarkMat = new THREE.MeshStandardMaterial({
      color: 0x735538,
      roughness: 0.95,
    });
    const sproutMat = new THREE.MeshStandardMaterial({
      color: 0x79a453,
      roughness: 0.88,
    });

    const farmlands = mapData.farmlands ?? [];
    for (let pIdx = 0; pIdx < farmlands.length; pIdx++) {
      const plot = farmlands[pIdx];
      const poly = plot.polygon;
      if (poly.length < 4) continue;

      const p0 = poly[0];
      const p1 = poly[1];
      const p2 = poly[2];
      const p3 = poly[3];
      const lift = 0.18;
      const quadGeo = new THREE.BufferGeometry();
      quadGeo.setAttribute(
        'position',
        new THREE.Float32BufferAttribute(
          [
            p0[0], p0[1] + lift, p0[2],
            p1[0], p1[1] + lift, p1[2],
            p2[0], p2[1] + lift, p2[2],
            p0[0], p0[1] + lift, p0[2],
            p2[0], p2[1] + lift, p2[2],
            p3[0], p3[1] + lift, p3[2],
          ],
          3,
        ),
      );
      quadGeo.computeVertexNormals();
      this.scene.add(new THREE.Mesh(quadGeo, soilMat));

      const w = plot.maxX - plot.minX - 6.0;
      const numRows = Math.max(5, Math.min(18, Math.floor((plot.maxZ - plot.minZ) / 5.2)));
      for (let r = 0; r < numRows; r++) {
        const frac = (r + 0.5) / numRows;
        const zr = plot.minZ + 3.0 + frac * (plot.maxZ - plot.minZ - 6.0);
        const yLeft = p0[1] * (1 - frac) + p3[1] * frac;
        const yRight = p1[1] * (1 - frac) + p2[1] * frac;
        const yMid = (yLeft + yRight) * 0.5 + 0.3;
        const tiltZ = Math.atan2(yRight - yLeft, w);

        const furrowMesh = new THREE.Mesh(
          new THREE.BoxGeometry(w, 0.24, 1.85),
          pIdx === 0 ? ridgeDarkMat : r % 2 === 0 ? sproutMat : ridgeDarkMat,
        );
        furrowMesh.position.set((plot.minX + plot.maxX) * 0.5, yMid, zr);
        furrowMesh.rotation.z = tiltZ;
        this.scene.add(furrowMesh);
      }
    }
  }

  private buildOsmRoadsAndDriveways(mapData: BootstrapResponse['map']): void {
    const nodes = new Map(mapData.roadNodes.map((n) => [n.id, n]));
    const positions: number[] = [];
    const colors: number[] = [];

    const majorCol = new THREE.Color(0xada698);
    const localCol = new THREE.Color(0xc5beb0);
    const drivewayCol = new THREE.Color(0xd5cbb9);

    for (const edge of mapData.roadEdges) {
      const a = nodes.get(edge.fromNodeId);
      const b = nodes.get(edge.toNodeId);
      if (!a || !b) continue;
      const dx = b.x - a.x;
      const dz = b.z - a.z;
      const len = Math.hypot(dx, dz);
      if (len < 0.2) continue;
      const halfW = edge.widthMeters * 0.5;
      const nx = (-dz / len) * halfW;
      const nz = (dx / len) * halfW;
      const ya = a.y + 0.22;
      const yb = b.y + 0.22;
      const isMajor = edge.highway === 'trunk' || edge.highway === 'primary' || edge.highway === 'secondary';
      const col = isMajor ? majorCol : localCol;

      const quad = [
        [a.x + nx, ya, a.z + nz],
        [a.x - nx, ya, a.z - nz],
        [b.x + nx, yb, b.z + nz],
        [a.x - nx, ya, a.z - nz],
        [b.x - nx, yb, b.z - nz],
        [b.x + nx, yb, b.z + nz],
      ];
      for (const v of quad) {
        positions.push(v[0], v[1], v[2]);
        colors.push(col.r, col.g, col.b);
      }
    }

    for (const house of mapData.houses) {
      const p0 = house.drivewayPolyline[0];
      const p1 = house.drivewayPolyline[house.drivewayPolyline.length - 1];
      const vx = p1[0] - p0[0];
      const vz = p1[2] - p0[2];
      const dlen = Math.hypot(vx, vz);
      if (dlen < 0.2) continue;
      const hw = house.drivewayWidthMeters * 0.5;
      const nx = (-vz / dlen) * hw;
      const nz = (vx / dlen) * hw;
      const y0 = p0[1] + 0.24;
      const y1 = p1[1] + 0.24;
      const quad = [
        [p0[0] + nx, y0, p0[2] + nz],
        [p0[0] - nx, y0, p0[2] - nz],
        [p1[0] + nx, y1, p1[2] + nz],
        [p0[0] - nx, y0, p0[2] - nz],
        [p1[0] - nx, y1, p1[2] - nz],
        [p1[0] + nx, y1, p1[2] + nz],
      ];
      for (const v of quad) {
        positions.push(v[0], v[1], v[2]);
        colors.push(drivewayCol.r, drivewayCol.g, drivewayCol.b);
      }
    }

    const roadGeo = new THREE.BufferGeometry();
    roadGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    roadGeo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    roadGeo.computeVertexNormals();
    const roadMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.88,
      metalness: 0.03,
      side: THREE.DoubleSide,
    });
    this.scene.add(new THREE.Mesh(roadGeo, roadMat));
  }

  private buildInstancedVillageAndFacilities(
    bootstrap: BootstrapResponse,
    models: Record<ModelKey, LoadedMeshPrototype>,
  ): void {
    const { map } = bootstrap;
    const dummy = new THREE.Object3D();

    // 1. ~320 Model Houses via 4 InstancedMesh batches
    const houseKeys: ModelKey[] = ['house_01', 'house_02', 'house_03', 'house_04'];
    const modelBldgs = map.buildings.filter((b) => b.isModelHouse);
    const buckets: typeof modelBldgs[] = [[], [], [], []];
    for (const bldg of modelBldgs) {
      const v = Math.abs(bldg.houseVariant ?? 0) % 4;
      buckets[v].push(bldg);
    }

    let houseTotal = 0;
    for (let v = 0; v < 4; v++) {
      const list = buckets[v];
      if (list.length === 0) continue;
      const proto = models[houseKeys[v]];
      const inst = new THREE.InstancedMesh(proto.geometry, proto.material, list.length);
      list.forEach((bldg, idx) => {
        const w = bldg.maxX - bldg.minX;
        const d = bldg.maxZ - bldg.minZ;
        const cx = (bldg.minX + bldg.maxX) * 0.5;
        const cz = (bldg.minZ + bldg.maxZ) * 0.5;
        const yaw = bldg.yawRad ?? 0;
        const quarterTurn = Math.round(yaw / (Math.PI * 0.5)) % 2 !== 0;
        dummy.position.set(cx, bldg.baseY, cz);
        dummy.rotation.set(0, yaw, 0);
        dummy.scale.set(quarterTurn ? d : w, bldg.heightMeters, quarterTurn ? w : d);
        dummy.updateMatrix();
        inst.setMatrixAt(idx, dummy.matrix);
      });
      inst.instanceMatrix.needsUpdate = true;
      this.scene.add(inst);
      houseTotal += list.length;
    }
    this.instancedHouseCount = houseTotal;

    // 2. ~820 Village Trees via 2 InstancedMesh batches
    const treeKeys: ModelKey[] = ['tree_01', 'tree_02'];
    let treeTotal = 0;
    const trees = map.trees ?? [];
    for (let tv = 0; tv < 2; tv++) {
      const tList = trees.filter((t) => Math.abs(t.variant) % 2 === tv);
      if (tList.length === 0) continue;
      const proto = models[treeKeys[tv]];
      const inst = new THREE.InstancedMesh(proto.geometry, proto.material, tList.length);
      tList.forEach((t, idx) => {
        dummy.position.set(t.x, t.y, t.z);
        dummy.rotation.set(0, t.yawRad, 0);
        dummy.scale.set(t.scale, t.scale, t.scale);
        dummy.updateMatrix();
        inst.setMatrixAt(idx, dummy.matrix);
      });
      inst.instanceMatrix.needsUpdate = true;
      this.scene.add(inst);
      treeTotal += tList.length;
    }
    this.instancedTreeCount = treeTotal;

    // 3. Streetlights via InstancedMesh
    const streetlights = map.streetlights ?? [];
    if (streetlights.length > 0) {
      const lampProto = models.streetlight;
      const lampInst = new THREE.InstancedMesh(
        lampProto.geometry,
        lampProto.material,
        streetlights.length,
      );
      streetlights.forEach((l, idx) => {
        dummy.position.set(l.x, l.y, l.z);
        dummy.rotation.set(0, l.yawRad, 0);
        dummy.scale.set(1, 1, 1);
        dummy.updateMatrix();
        lampInst.setMatrixAt(idx, dummy.matrix);
      });
      lampInst.instanceMatrix.needsUpdate = true;
      this.scene.add(lampInst);
    }

    // 4. Village Shuttle Stops
    for (const st of map.stops ?? []) {
      const stopMesh = instantiatePrototypeMesh(models.stop);
      stopMesh.position.set(st.x, st.y, st.z);
      stopMesh.rotation.y = st.yawRad;
      this.scene.add(stopMesh);
    }

    // 5. Key OSM Facilities & Town Buildings
    const osmBldgMat = new THREE.MeshStandardMaterial({
      color: 0xe6ded0,
      roughness: 0.82,
      metalness: 0.02,
    });
    for (const bldg of map.buildings) {
      if (bldg.isModelHouse) continue;
      const w = bldg.maxX - bldg.minX;
      const d = bldg.maxZ - bldg.minZ;
      const cx = (bldg.minX + bldg.maxX) * 0.5;
      const cz = (bldg.minZ + bldg.maxZ) * 0.5;

      let facProto: LoadedMeshPrototype | null = null;
      if (bldg.category === 'hospital' || bldg.category === 'public_health') {
        facProto = models.hospital;
      } else if (bldg.category === 'school' || bldg.category === 'civic') {
        facProto = models.school;
      } else if (bldg.category === 'terminal') {
        facProto = models.terminal;
      } else if (bldg.category === 'market') {
        facProto = models.market;
      }

      if (facProto) {
        const mesh = instantiatePrototypeMesh(facProto);
        mesh.position.set(cx, bldg.baseY, cz);
        mesh.scale.set(w, bldg.heightMeters, d);
        this.scene.add(mesh);
      } else {
        const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, bldg.heightMeters, d), osmBldgMat);
        mesh.position.set(cx, bldg.baseY + bldg.heightMeters * 0.5, cz);
        this.scene.add(mesh);
      }
    }
  }

  private registerLandmarkPins(bootstrap: BootstrapResponse): void {
    const { map, scenario } = bootstrap;
    const resHouse = map.houses.find((h) => h.isResidentHome);
    if (resHouse) {
      this.addPin({
        id: 'my-home',
        worldPos: new THREE.Vector3(
          resHouse.interiorPoint[0],
          resHouse.interiorPoint[1] + 5.8,
          resHouse.interiorPoint[2],
        ),
        variant: 'resident',
        getText: (loc) => pickText(resHouse.name, loc),
        getBadge: (loc) => pickText(resHouse.modelBadge, loc),
        isVisible: ({ preset, dist }) => preset === 'map' || dist < 110,
      });
    }

    const nbHouse = map.houses.find((h) => h.id === 'home_model_002');
    if (nbHouse) {
      this.addPin({
        id: 'neighbor-home',
        worldPos: new THREE.Vector3(
          nbHouse.interiorPoint[0],
          nbHouse.interiorPoint[1] + 5.4,
          nbHouse.interiorPoint[2],
        ),
        variant: 'model',
        getText: (loc) => (loc === 'ko' ? '옆집 이웃의 집' : "Neighbor's House"),
        getBadge: (loc) => (loc === 'ko' ? '모형' : 'Model'),
        isVisible: ({ tod, dist }) => tod === 'evening' && dist < 95,
      });
    }

    const field0 = (map.farmlands ?? [])[0];
    if (field0) {
      this.addPin({
        id: 'primary-field',
        worldPos: new THREE.Vector3(
          field0.minX + (field0.maxX - field0.minX) * 0.5,
          field0.baseY + 4.8,
          (field0.minZ + field0.maxZ) * 0.5,
        ),
        variant: 'farmland',
        getText: (loc) => pickText(field0.name, loc),
        getBadge: field0.isModel ? (loc) => (loc === 'ko' ? '모형' : 'Model') : undefined,
        isVisible: ({ tod, preset, dist }) =>
          preset === 'map' || (tod === 'morning' && preset === 'field' && dist < 180),
      });

      this.addPin({
        id: 'actor-tractor',
        worldPos: new THREE.Vector3(field0.minX + 12, field0.baseY + 2.6, field0.minZ + 14),
        variant: 'resident',
        getText: (loc) => (loc === 'ko' ? '자율 농기계 · 밭 갈기' : 'Autonomous Farm Machine · Tilling'),
        isVisible: ({ tod, preset, clockSec, dist, frame }) =>
          Boolean(
            tod === 'morning' &&
              frame?.tractorActive &&
              preset !== 'home' &&
              clockSec > 1.0 &&
              dist < 95,
          ),
      });
    }

    this.addPin({
      id: 'actor-car',
      worldPos: new THREE.Vector3(),
      variant: 'resident',
      getText: (loc) => (loc === 'ko' ? '무인차' : 'Autonomous Vehicle'),
      isVisible: ({ preset, dist, frame }) =>
        Boolean(frame?.carActive && (preset === 'map' || dist < 120)),
    });

    this.addPin({
      id: 'actor-drone',
      worldPos: new THREE.Vector3(),
      variant: 'farmland',
      getText: (loc) => (loc === 'ko' ? '배송 드론' : 'Delivery Drone'),
      isVisible: ({ preset, dist, frame }) =>
        Boolean(frame?.droneActive && (preset === 'map' || dist < 180)),
    });

    this.addPin({
      id: 'actor-robot',
      worldPos: new THREE.Vector3(),
      variant: 'resident',
      getText: (loc) => (loc === 'ko' ? '가정용 로봇' : 'Home Helper Robot'),
      isVisible: ({ tod, dist, frame }) =>
        Boolean(frame?.robotActive && (tod === 'evening' || tod === 'night') && dist < 55),
    });

    this.addPin({
      id: 'actor-ambulance',
      worldPos: new THREE.Vector3(),
      variant: 'hospital',
      getText: (loc) => (loc === 'ko' ? '119 구급차 (가상 연결)' : '119 Ambulance (Simulated)'),
      isVisible: ({ preset, dist, frame }) =>
        Boolean(frame?.ambulanceActive && (preset === 'map' || dist < 150)),
    });

    const featuredPoiIds = new Set([
      'poi_goheung_general_hospital',
      'poi_goheung_bus_terminal',
      'poi_goheung_traditional_market',
      'poi_goheung_dong_elementary',
      'poi_goheung_high_school',
      'poi_goheung_county_office',
    ]);
    for (const poi of map.pois) {
      if (!featuredPoiIds.has(poi.id)) continue;
      const isHosp = poi.id === scenario.hubs.nightHospitalPoiId;
      this.addPin({
        id: poi.id,
        worldPos: new THREE.Vector3(poi.x, poi.y + (isHosp ? 22 : 16), poi.z),
        variant: isHosp ? 'hospital' : 'facility',
        getText: (loc) => pickText(poi.name, loc),
        isVisible: ({ preset, dist }) => preset === 'map' || dist < 240,
      });
    }
  }

  private addPin(opts: Omit<PinEntry, 'el'>): void {
    const el = document.createElement('div');
    el.className = `scene-pin scene-pin--${opts.variant}`;
    this.labelLayer.appendChild(el);
    this.pins.set(opts.id, { ...opts, el });
  }

  public setLocale(locale: Locale): void {
    this.locale = locale;
    this.refreshPinLabels();
  }

  private refreshPinLabels(): void {
    for (const pin of this.pins.values()) {
      const badge = pin.getBadge ? `<span class="scene-pin__badge">${pin.getBadge(this.locale)}</span>` : '';
      pin.el.innerHTML = `${badge}<span>${pin.getText(this.locale)}</span>`;
    }
  }

  public setSimulationSteps(steps: SimulationStep[]): void {
    this.pendingSteps = steps;
    this.actors?.setSteps(steps);
  }

  public setClockSeconds(clockSec: number): void {
    this.currentClockSec = clockSec;
  }

  public getCameraPreset(): CameraPreset {
    return this.cameraPreset;
  }

  public setCameraPreset(preset: CameraPreset, instant = false): void {
    this.cameraPreset = preset;
    const door = this.residentDoorPos;
    const drv = this.residentDriveEndPos;
    const nbDrv = this.neighborDriveEndPos;
    const fInsp = this.fieldInspectPos;
    const fCtr = this.fieldCenterPos;

    if (preset === 'home' || (preset === 'follow' && instant && this.currentClockSec <= 1.0 && this.timeOfDay !== 'night')) {
      this.camera.position.set(drv.x - 4.5, drv.y + 2.45, drv.z + 4.8);
      this.controls.target.set(door.x + 3.2, door.y + 1.85, door.z - 1.2);
    } else if (preset === 'follow' && instant && this.currentClockSec <= 1.0 && this.timeOfDay === 'night') {
      this.camera.position.set(drv.x - 9.5, drv.y + 4.6, drv.z + 9.2);
      this.controls.target.set(door.x + 2.0, door.y + 1.9, door.z);
    } else if (preset === 'field') {
      if (this.timeOfDay === 'morning') {
        const frame = this.actors?.updateAtClock(this.currentClockSec, 0);
        const tPos = frame ? frame.tractorPos : fCtr;
        this.camera.position.set(fInsp.x - 6.8, fInsp.y + 2.65, fInsp.z + 6.4);
        this.controls.target.set(
          fInsp.x * 0.35 + tPos.x * 0.65,
          fInsp.y + 1.15,
          fInsp.z * 0.35 + tPos.z * 0.65,
        );
      } else if (this.timeOfDay === 'afternoon') {
        // Street-level human view in front of Goheung Traditional Market!
        this.camera.position.set(
          this.marketRoadPos.x - 13.5,
          this.marketRoadPos.y + 3.4,
          this.marketRoadPos.z + 18.5,
        );
        this.controls.target.set(
          this.marketBldgPos.x,
          this.marketBldgPos.y + 2.6,
          this.marketBldgPos.z + 4.0,
        );
      } else if (this.timeOfDay === 'evening') {
        // Warm sunset village lane framing BOTH our porch (with home_robot) AND neighbor greeting!
        this.camera.position.set(drv.x - 9.2, drv.y + 3.2, (drv.z + nbDrv.z) * 0.5 - 8.5);
        this.controls.target.set(
          (door.x + nbDrv.x) * 0.5 + 2.0,
          drv.y + 1.4,
          (door.z + nbDrv.z) * 0.5 + 2.0,
        );
      } else {
        // Night: Hospital arrival view when past pickup, or driveway responder arrival view
        if (this.currentClockSec >= 130) {
          this.camera.position.set(
            this.hospitalBldgPos.x - 32,
            this.hospitalBldgPos.y + 7.5,
            this.hospitalBldgPos.z + 38,
          );
          this.controls.target.set(
            this.hospitalBldgPos.x,
            this.hospitalBldgPos.y + 4.2,
            this.hospitalBldgPos.z,
          );
        } else {
          this.camera.position.set(drv.x - 11.5, drv.y + 4.2, drv.z + 11.0);
          this.controls.target.set(door.x + 1.5, door.y + 1.6, door.z);
        }
      }
    } else if (preset === 'map') {
      this.camera.position.set(-310, 960, 1280);
      this.controls.target.set(-70, 12, 80);
    }
    this.controls.update();
  }

  private updatePinProjections(): void {
    const w = this.renderer.domElement.clientWidth;
    const h = this.renderer.domElement.clientHeight;
    const temp = new THREE.Vector3();

    for (const pin of this.pins.values()) {
      const dist = this.camera.position.distanceTo(pin.worldPos);
      if (
        !pin.isVisible({
          tod: this.timeOfDay,
          preset: this.cameraPreset,
          clockSec: this.currentClockSec,
          dist,
          frame: this.latestFrame,
        })
      ) {
        pin.el.style.display = 'none';
        continue;
      }
      temp.copy(pin.worldPos).project(this.camera);
      if (temp.z > 1 || temp.z < -1) {
        pin.el.style.display = 'none';
        continue;
      }
      const sx = (temp.x * 0.5 + 0.5) * w;
      const sy = (-temp.y * 0.5 + 0.5) * h;
      if (sx < 24 || sx > w - 24 || sy < 24 || sy > h - 20) {
        pin.el.style.display = 'none';
        continue;
      }
      pin.el.style.display = 'inline-flex';
      pin.el.style.transform = `translate(-50%, -100%) translate(${sx.toFixed(1)}px, ${sy.toFixed(1)}px)`;
    }
  }

  private handleResize = (): void => {
    const w = Math.max(320, this.container.clientWidth);
    const h = Math.max(260, this.container.clientHeight);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  };

  private animate = (): void => {
    this.animId = requestAnimationFrame(this.animate);
    const phase = (performance.now() - this.startPerfMs) / 1000;
    const frameState = this.actors?.updateAtClock(this.currentClockSec, phase) ?? null;
    this.latestFrame = frameState;

    if (frameState) {
      this.pins.get('actor-tractor')?.worldPos.set(
        frameState.tractorPos.x,
        frameState.tractorPos.y + 2.5,
        frameState.tractorPos.z,
      );
      this.pins.get('actor-car')?.worldPos.set(
        frameState.carPos.x,
        frameState.carPos.y + 2.4,
        frameState.carPos.z,
      );
      this.pins.get('actor-drone')?.worldPos.set(
        frameState.dronePos.x,
        frameState.dronePos.y + 1.8,
        frameState.dronePos.z,
      );
      this.pins.get('actor-robot')?.worldPos.set(
        frameState.robotPos.x,
        frameState.robotPos.y + 2.1,
        frameState.robotPos.z,
      );
      this.pins.get('actor-ambulance')?.worldPos.set(
        frameState.ambulancePos.x,
        frameState.ambulancePos.y + 2.9,
        frameState.ambulancePos.z,
      );
    }

    if (this.cameraPreset === 'follow' && frameState) {
      if (this.currentClockSec <= 1.2 && this.timeOfDay !== 'night') {
        const desiredPos = new THREE.Vector3(
          this.residentDriveEndPos.x - 4.5,
          this.residentDriveEndPos.y + 2.45,
          this.residentDriveEndPos.z + 4.8,
        );
        const desiredTarget = new THREE.Vector3(
          this.residentDoorPos.x + 3.2,
          this.residentDoorPos.y + 1.85,
          this.residentDoorPos.z - 1.2,
        );
        this.camera.position.lerp(desiredPos, 0.08);
        this.controls.target.lerp(desiredTarget, 0.08);
      } else if (frameState.personAboardVehicle && frameState.activeFollowPos) {
        // Street-level chase view as I ride the autonomous car or ambulance through Goheung-eup!
        const vPos = frameState.activeFollowPos;
        const tan =
          frameState.activeFollowTangent && frameState.activeFollowTangent.lengthSq() > 0.01
            ? frameState.activeFollowTangent
            : new THREE.Vector3(0, 0, 1);
        const right = new THREE.Vector3(-tan.z, 0, tan.x);
        const desiredCam = vPos
          .clone()
          .addScaledVector(tan, -13.5)
          .addScaledVector(right, 4.2)
          .add(new THREE.Vector3(0, 4.4, 0));
        const desiredLook = vPos.clone().addScaledVector(tan, 7.5).add(new THREE.Vector3(0, 1.5, 0));
        this.camera.position.lerp(desiredCam, 0.08);
        this.controls.target.lerp(desiredLook, 0.1);
      } else if (this.timeOfDay === 'night' && frameState.activeFollowPos && this.currentClockSec < 110) {
        // Night responder approaching home along Goheung-eup roads
        const desiredPos = new THREE.Vector3(
          this.residentDriveEndPos.x - 11.5,
          this.residentDriveEndPos.y + 4.5,
          this.residentDriveEndPos.z + 11.0,
        );
        const desiredLook = this.residentDoorPos
          .clone()
          .lerp(frameState.activeFollowPos, 0.25)
          .add(new THREE.Vector3(0, 1.6, 0));
        this.camera.position.lerp(desiredPos, 0.06);
        this.controls.target.lerp(desiredLook, 0.08);
      } else {
        const p = frameState.personPos;
        const dir =
          frameState.personLookDir.lengthSq() > 0.01
            ? frameState.personLookDir
            : new THREE.Vector3(1, 0, 0);
        const right = new THREE.Vector3(-dir.z, 0, dir.x);
        const desiredCam = p
          .clone()
          .addScaledVector(dir, -7.8)
          .addScaledVector(right, 3.2)
          .add(new THREE.Vector3(0, 2.55, 0));
        let desiredLook = p.clone().addScaledVector(dir, 5.5).add(new THREE.Vector3(0, 1.45, 0));
        if (this.timeOfDay === 'morning' && this.currentClockSec >= 28) {
          desiredLook = p.clone().lerp(frameState.tractorPos, 0.48).add(new THREE.Vector3(0, 1.35, 0));
        } else if (this.timeOfDay === 'evening' && frameState.neighborVisible && this.currentClockSec >= 14) {
          desiredLook = p.clone().lerp(frameState.neighborPos, 0.5).add(new THREE.Vector3(0, 1.4, 0));
        }
        this.camera.position.lerp(desiredCam, 0.06);
        this.controls.target.lerp(desiredLook, 0.08);
      }
    }

    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.updatePinProjections();
  };

  public dispose(): void {
    cancelAnimationFrame(this.animId);
    window.removeEventListener('resize', this.handleResize);
    this.renderer.dispose();
  }
}
