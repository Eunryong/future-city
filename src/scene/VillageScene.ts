import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { components } from '../types';
import { pickText, type Locale } from '../i18n/messages';
import { ProductActorsGroup } from './ProductActors';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationStep = components['schemas']['SimulationStep'];

interface PinEntry {
  worldPos: THREE.Vector3;
  el: HTMLElement;
  getText: (locale: Locale) => string;
  getBadge?: (locale: Locale) => string;
  variant: 'hospital' | 'facility' | 'resident' | 'model';
}

export type CameraPreset = 'overview' | 'resident' | 'hospital' | 'follow';

export class VillageScene {
  private readonly container: HTMLElement;
  private readonly labelLayer: HTMLElement;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly controls: OrbitControls;
  private readonly actors: ProductActorsGroup;
  private readonly pins: PinEntry[] = [];

  private residentDoorPivot: THREE.Group | null = null;
  private doorOpenedAfterSec: number | null = null;

  private locale: Locale = 'en';
  private cameraPreset: CameraPreset = 'overview';
  private currentClockSec = 0;
  private animId = 0;
  private startPerfMs = performance.now();

  private readonly residentFocusPos = new THREE.Vector3();
  private readonly hospitalFocusPos = new THREE.Vector3();

  constructor(container: HTMLElement, bootstrap: BootstrapResponse, initialLocale: Locale) {
    this.container = container;
    this.locale = initialLocale;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x070c15);
    this.scene.fog = new THREE.FogExp2(0x080f1c, 0.00028);

    const w = Math.max(320, container.clientWidth || 960);
    const h = Math.max(240, container.clientHeight || 600);

    this.camera = new THREE.PerspectiveCamera(46, w / h, 2, 9500);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.12;
    container.appendChild(this.renderer.domElement);

    this.labelLayer = document.createElement('div');
    this.labelLayer.className = 'scene-label-layer';
    container.appendChild(this.labelLayer);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.07;
    this.controls.maxPolarAngle = Math.PI * 0.47;
    this.controls.minDistance = 35;
    this.controls.maxDistance = 3400;

    // Night illumination (moonlight + ambient sky hemisphere, no contour lines)
    const hemi = new THREE.HemisphereLight(0x527bbd, 0x101c2e, 1.35);
    this.scene.add(hemi);
    const moon = new THREE.DirectionalLight(0xaad0ff, 1.28);
    moon.position.set(-650, 1100, -450);
    this.scene.add(moon);

    this.buildNightSkyStars();
    this.buildCopernicusTerrain(bootstrap.terrain);
    this.buildWaterways(bootstrap.map);
    this.buildOsmRoads(bootstrap.map);
    this.buildBuildingsAndModelHouses(bootstrap);

    const residentHouse = bootstrap.map.houses.find((hs) => hs.isResidentHome) || bootstrap.map.houses[0];
    const hospitalPoi =
      bootstrap.map.pois.find((p) => p.id === bootstrap.scenario.hubs.nightHospitalPoiId) || bootstrap.map.pois[0];
    const standbyPoi =
      bootstrap.map.pois.find((p) => p.id === bootstrap.scenario.hubs.autonomousCarStandbyPoiId) || hospitalPoi;

    this.residentFocusPos.set(
      residentHouse.interiorPoint[0],
      residentHouse.interiorPoint[1],
      residentHouse.interiorPoint[2],
    );
    this.hospitalFocusPos.set(hospitalPoi.x, hospitalPoi.y, hospitalPoi.z);

    this.actors = new ProductActorsGroup(residentHouse, standbyPoi, hospitalPoi);
    this.scene.add(this.actors.root);

    this.setCameraPreset('overview');
    this.refreshPinLabels();

    window.addEventListener('resize', this.handleResize);
    this.animate();
  }

  private buildNightSkyStars(): void {
    const count = 420;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const theta = (i * 2.39996) % (Math.PI * 2);
      const radius = 2600 + (i % 7) * 240;
      positions[i * 3] = Math.cos(theta) * radius;
      positions[i * 3 + 1] = 480 + ((i * 37) % 950);
      positions[i * 3 + 2] = Math.sin(theta) * radius;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const mat = new THREE.PointsMaterial({ color: 0xbdd6f7, size: 4.5, sizeAttenuation: true });
    this.scene.add(new THREE.Points(geo, mat));
  }

  private buildCopernicusTerrain(terrain: BootstrapResponse['terrain']): void {
    const width = terrain.bounds.maxX - terrain.bounds.minX;
    const depth = terrain.bounds.maxZ - terrain.bounds.minZ;
    const geo = new THREE.PlaneGeometry(width, depth, terrain.cols - 1, terrain.rows - 1);
    geo.rotateX(-Math.PI / 2);

    const pos = geo.attributes.position;
    const colors = new Float32Array(pos.count * 3);
    const lowCol = new THREE.Color(0x0f1c2e);
    const midCol = new THREE.Color(0x182c45);
    const highCol = new THREE.Color(0x274261);

    for (let r = 0; r < terrain.rows; r++) {
      for (let c = 0; c < terrain.cols; c++) {
        const idx = r * terrain.cols + c;
        const h = terrain.heights[r][c];
        pos.setX(idx, terrain.bounds.minX + c * terrain.gridStepMeters);
        pos.setY(idx, h);
        pos.setZ(idx, terrain.bounds.minZ + r * terrain.gridStepMeters);

        const t = Math.min(1, h / 140);
        const col = t < 0.45 ? lowCol.clone().lerp(midCol, t / 0.45) : midCol.clone().lerp(highCol, (t - 0.45) / 0.55);
        colors[idx * 3] = col.r;
        colors[idx * 3 + 1] = col.g;
        colors[idx * 3 + 2] = col.b;
      }
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.computeVertexNormals();

    const mat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.94,
      metalness: 0.04,
    });
    this.scene.add(new THREE.Mesh(geo, mat));
  }

  private buildWaterways(mapData: BootstrapResponse['map']): void {
    const mat = new THREE.LineBasicMaterial({ color: 0x1b456b, transparent: true, opacity: 0.75 });
    for (const ww of mapData.waterways) {
      if (ww.points.length < 2) continue;
      const pts = ww.points.map((p) => new THREE.Vector3(p[0], p[1] + 0.25, p[2]));
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      this.scene.add(new THREE.Line(geo, mat));
    }
  }

  private buildOsmRoads(mapData: BootstrapResponse['map']): void {
    const nodes = new Map(mapData.roadNodes.map((n) => [n.id, n]));
    const positions: number[] = [];
    const colors: number[] = [];

    const majorColor = new THREE.Color(0x4b6a8e);
    const localColor = new THREE.Color(0x334b68);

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
      const col = isMajor ? majorColor : localColor;

      // Two triangles forming road ribbon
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

    const roadGeo = new THREE.BufferGeometry();
    roadGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    roadGeo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    roadGeo.computeVertexNormals();
    const roadMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.85,
      metalness: 0.08,
      side: THREE.DoubleSide,
    });
    this.scene.add(new THREE.Mesh(roadGeo, roadMat));
  }

  private buildBuildingsAndModelHouses(bootstrap: BootstrapResponse): void {
    const { map, scenario } = bootstrap;
    const houseByBldgId = new Map(map.houses.map((h) => [h.buildingId, h]));
    const poiByBldgId = new Map(map.pois.map((p) => [p.buildingId, p]));

    const osmBldgMat = new THREE.MeshStandardMaterial({
      color: 0x1e2c3e,
      roughness: 0.78,
      emissive: 0x09111d,
    });
    const civicMat = new THREE.MeshStandardMaterial({
      color: 0x2b3f59,
      roughness: 0.65,
      emissive: 0x102036,
    });
    const hospitalMat = new THREE.MeshStandardMaterial({
      color: 0x364f6e,
      roughness: 0.5,
      emissive: 0x211824,
    });
    const modelHouseWallMat = new THREE.MeshStandardMaterial({
      color: 0x2d3a4b,
      roughness: 0.72,
      emissive: 0x141b24,
    });
    const residentWallMat = new THREE.MeshStandardMaterial({
      color: 0x3b4d63,
      roughness: 0.6,
      emissive: 0x242c1e,
    });
    const roofMat = new THREE.MeshStandardMaterial({
      color: 0x1a2432,
      roughness: 0.8,
    });
    const drivewayMat = new THREE.MeshStandardMaterial({
      color: 0x4a5d73,
      roughness: 0.75,
      emissive: 0x14202e,
      side: THREE.DoubleSide,
    });

    for (const bldg of map.buildings) {
      const w = bldg.maxX - bldg.minX;
      const d = bldg.maxZ - bldg.minZ;
      const cx = (bldg.minX + bldg.maxX) * 0.5;
      const cz = (bldg.minZ + bldg.maxZ) * 0.5;

      if (bldg.isModelHouse) {
        const house = houseByBldgId.get(bldg.id);
        const isResident = Boolean(house?.isResidentHome);
        const wallH = bldg.heightMeters * 0.68;

        const houseGroup = new THREE.Group();
        const walls = new THREE.Mesh(
          new THREE.BoxGeometry(w, wallH, d),
          isResident ? residentWallMat : modelHouseWallMat,
        );
        walls.position.set(cx, bldg.baseY + wallH * 0.5, cz);

        const roof = new THREE.Mesh(
          new THREE.ConeGeometry(Math.max(w, d) * 0.74, bldg.heightMeters * 0.42, 4),
          roofMat,
        );
        roof.rotation.y = Math.PI / 4;
        roof.position.set(cx, bldg.baseY + wallH + bldg.heightMeters * 0.21, cz);

        // Warm nocturnal porch/window glow
        const winMesh = new THREE.Mesh(
          new THREE.BoxGeometry(1.4, 1.0, 0.25),
          new THREE.MeshBasicMaterial({ color: isResident ? 0xffcf75 : 0xdba55c }),
        );
        winMesh.position.set(cx + 1.5, bldg.baseY + 1.8, bldg.maxZ + 0.05);
        houseGroup.add(walls, roof, winMesh);

        if (house) {
          // Visible front door + driveway connecting house door to OSM road
          const [dx, dy, dz] = house.doorPoint;
          const doorPivot = new THREE.Group();
          doorPivot.position.set(dx, dy, dz);
          const doorPanel = new THREE.Mesh(
            new THREE.BoxGeometry(1.25, 2.1, 0.18),
            new THREE.MeshStandardMaterial({
              color: isResident ? 0x6cd4a0 : 0x8ba0b8,
              emissive: isResident ? 0x1b4d34 : 0x101820,
            }),
          );
          doorPanel.position.set(0.55, 1.05, 0);
          doorPivot.add(doorPanel);
          houseGroup.add(doorPivot);

          if (isResident) {
            this.residentDoorPivot = doorPivot;
            const homeLight = new THREE.PointLight(0xffcb74, 24, 38);
            homeLight.position.set(dx, dy + 3.6, dz);
            houseGroup.add(homeLight);
          }

          // Render driveway ribbon from doorPoint to road connection node
          const p0 = house.drivewayPolyline[0];
          const p1 = house.drivewayPolyline[house.drivewayPolyline.length - 1];
          const vx = p1[0] - p0[0];
          const vz = p1[2] - p0[2];
          const dlen = Math.hypot(vx, vz);
          if (dlen > 0.2) {
            const hw = house.drivewayWidthMeters * 0.5;
            const nx = (-vz / dlen) * hw;
            const nz = (vx / dlen) * hw;
            const y0 = p0[1] + 0.26;
            const y1 = p1[1] + 0.26;
            const dGeo = new THREE.BufferGeometry();
            dGeo.setAttribute(
              'position',
              new THREE.Float32BufferAttribute(
                [
                  p0[0] + nx, y0, p0[2] + nz,
                  p0[0] - nx, y0, p0[2] - nz,
                  p1[0] + nx, y1, p1[2] + nz,
                  p0[0] - nx, y0, p0[2] - nz,
                  p1[0] - nx, y1, p1[2] - nz,
                  p1[0] + nx, y1, p1[2] + nz,
                ],
                3,
              ),
            );
            dGeo.computeVertexNormals();
            houseGroup.add(new THREE.Mesh(dGeo, drivewayMat));
          }
        }

        this.scene.add(houseGroup);
      } else {
        const poi = poiByBldgId.get(bldg.id);
        const isNightHospital = poi?.id === scenario.hubs.nightHospitalPoiId;
        const mat = isNightHospital ? hospitalMat : poi ? civicMat : osmBldgMat;
        const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, bldg.heightMeters, d), mat);
        mesh.position.set(cx, bldg.baseY + bldg.heightMeters * 0.5, cz);
        this.scene.add(mesh);

        if (isNightHospital && poi) {
          const erBeacon = new THREE.PointLight(0xf0786c, 42, 95);
          erBeacon.position.set(cx, bldg.baseY + bldg.heightMeters + 5, cz);
          this.scene.add(erBeacon);

          const padRing = new THREE.Mesh(
            new THREE.RingGeometry(2.6, 3.4, 24),
            new THREE.MeshBasicMaterial({ color: 0x5ec2e6, side: THREE.DoubleSide }),
          );
          padRing.rotation.x = -Math.PI / 2;
          padRing.position.set(poi.dronePadPoint[0], poi.dronePadPoint[1] + 0.32, poi.dronePadPoint[2]);
          this.scene.add(padRing);
        }
      }
    }

    // Create floating pins for verified OSM key facilities + Resident Model Home + sample Model House badge
    for (const poi of map.pois) {
      const isHospital = poi.id === scenario.hubs.nightHospitalPoiId;
      // Show key landmarks cleanly without visual clutter (Hospital, Terminal, Market, County Office, 1 Elem/High school, Health Center)
      const featuredPoiIds = new Set([
        'poi_goheung_general_hospital',
        'poi_goheung_bus_terminal',
        'poi_goheung_traditional_market',
        'poi_goheung_dong_elementary',
        'poi_goheung_high_school',
        'poi_goheung_health_center',
        'poi_goheung_county_office',
      ]);
      if (!featuredPoiIds.has(poi.id)) continue;

      this.addPin({
        worldPos: new THREE.Vector3(poi.x, poi.y + (isHospital ? 22 : 15), poi.z),
        variant: isHospital ? 'hospital' : 'facility',
        getText: (loc) => pickText(poi.name, loc),
      });
    }

    const resHouse = map.houses.find((h) => h.isResidentHome);
    if (resHouse) {
      this.addPin({
        worldPos: new THREE.Vector3(
          resHouse.interiorPoint[0],
          resHouse.interiorPoint[1] + 9.5,
          resHouse.interiorPoint[2],
        ),
        variant: 'resident',
        getText: (loc) => pickText(resHouse.name, loc),
        getBadge: (loc) => pickText(resHouse.modelBadge, loc),
      });
    }

    // Also badge sample village houses explicitly as "Model" / "모형" directly in the 3D view
    const sampleModelHouses = map.houses.filter((h) => !h.isResidentHome).slice(0, 3);
    for (const mh of sampleModelHouses) {
      this.addPin({
        worldPos: new THREE.Vector3(mh.interiorPoint[0], mh.interiorPoint[1] + 7.2, mh.interiorPoint[2]),
        variant: 'model',
        getText: (loc) => pickText(mh.name, loc),
        getBadge: (loc) => pickText(mh.modelBadge, loc),
      });
    }
  }

  private addPin(opts: Omit<PinEntry, 'el'>): void {
    const el = document.createElement('div');
    el.className = `scene-pin scene-pin--${opts.variant}`;
    this.labelLayer.appendChild(el);
    this.pins.push({ ...opts, el });
  }

  public setLocale(locale: Locale): void {
    this.locale = locale;
    this.refreshPinLabels();
  }

  private refreshPinLabels(): void {
    for (const pin of this.pins) {
      const badge = pin.getBadge ? `<span class="scene-pin__badge">${pin.getBadge(this.locale)}</span>` : '';
      pin.el.innerHTML = `${badge}<span>${pin.getText(this.locale)}</span>`;
    }
  }

  public setSimulationSteps(steps: SimulationStep[]): void {
    this.actors.setSteps(steps);
    const openDoorStep = steps.find((s) => s.actorId === 'home_robot' && s.actionId === 'open_door');
    this.doorOpenedAfterSec = openDoorStep ? openDoorStep.endSec : null;
  }

  public setClockSeconds(clockSec: number): void {
    this.currentClockSec = clockSec;
    if (this.residentDoorPivot) {
      const isOpen = this.doorOpenedAfterSec !== null && clockSec >= this.doorOpenedAfterSec - 3;
      this.residentDoorPivot.rotation.y = isOpen ? -Math.PI * 0.45 : 0;
    }
  }

  public setCameraPreset(preset: CameraPreset): void {
    this.cameraPreset = preset;
    if (preset === 'overview') {
      this.camera.position.set(-280, 1280, 1680);
      this.controls.target.set(220, 10, -240);
    } else if (preset === 'resident') {
      const p = this.residentFocusPos;
      this.camera.position.set(p.x - 42, p.y + 38, p.z + 52);
      this.controls.target.set(p.x + 4, p.y + 2, p.z - 4);
    } else if (preset === 'hospital') {
      const h = this.hospitalFocusPos;
      this.camera.position.set(h.x - 85, h.y + 68, h.z + 95);
      this.controls.target.set(h.x, h.y + 6, h.z);
    }
    this.controls.update();
  }

  private updatePinProjections(): void {
    const w = this.renderer.domElement.clientWidth;
    const h = this.renderer.domElement.clientHeight;
    const temp = new THREE.Vector3();

    for (const pin of this.pins) {
      if (pin.variant === 'model' && this.camera.position.distanceTo(pin.worldPos) > 900) {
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
      pin.el.style.display = 'inline-flex';
      pin.el.style.transform = `translate(-50%, -100%) translate(${sx.toFixed(1)}px, ${sy.toFixed(1)}px)`;
    }
  }

  private handleResize = (): void => {
    const w = Math.max(320, this.container.clientWidth);
    const h = Math.max(240, this.container.clientHeight);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  };

  private animate = (): void => {
    this.animId = requestAnimationFrame(this.animate);
    const phase = (performance.now() - this.startPerfMs) / 1000;
    const followTarget = this.actors.updateAtClock(this.currentClockSec, phase);

    if (this.cameraPreset === 'follow' && followTarget) {
      this.controls.target.lerp(followTarget, 0.08);
      const desiredCam = followTarget.clone().add(new THREE.Vector3(-58, 52, 68));
      this.camera.position.lerp(desiredCam, 0.05);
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
