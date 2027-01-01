import * as THREE from 'three';
import type { components } from '../types';
import { instantiatePrototypeMesh, type LoadedMeshPrototype, type ModelKey } from './AssetLoader';

type SimulationStep = components['schemas']['SimulationStep'];
type HouseItem = components['schemas']['HouseItem'];
type PoiItem = components['schemas']['PoiItem'];
type FarmlandPlot = components['schemas']['FarmlandPlot'];

export function samplePolylineAtProgress(
  path3d: number[][],
  progress01: number,
): { pos: THREE.Vector3; tangent: THREE.Vector3 } {
  if (path3d.length === 0) {
    return { pos: new THREE.Vector3(0, 0, 0), tangent: new THREE.Vector3(0, 0, 1) };
  }
  if (path3d.length === 1) {
    const p = path3d[0];
    return { pos: new THREE.Vector3(p[0], p[1], p[2]), tangent: new THREE.Vector3(0, 0, 1) };
  }
  const segLengths: number[] = [];
  let totalLen = 0;
  for (let i = 0; i < path3d.length - 1; i++) {
    const a = path3d[i];
    const b = path3d[i + 1];
    const d = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    segLengths.push(d);
    totalLen += d;
  }
  if (totalLen <= 1e-6) {
    const p = path3d[0];
    return { pos: new THREE.Vector3(p[0], p[1], p[2]), tangent: new THREE.Vector3(0, 0, 1) };
  }
  const target = Math.max(0, Math.min(1, progress01)) * totalLen;
  let acc = 0;
  for (let i = 0; i < segLengths.length; i++) {
    const seg = segLengths[i];
    if (acc + seg >= target || i === segLengths.length - 1) {
      const localT = seg > 1e-6 ? (target - acc) / seg : 0;
      const a = path3d[i];
      const b = path3d[i + 1];
      const pos = new THREE.Vector3(
        a[0] + (b[0] - a[0]) * localT,
        a[1] + (b[1] - a[1]) * localT,
        a[2] + (b[2] - a[2]) * localT,
      );
      const tangent = new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
      if (tangent.lengthSq() < 1e-6) tangent.set(0, 0, 1);
      tangent.normalize();
      return { pos, tangent };
    }
    acc += seg;
  }
  const last = path3d[path3d.length - 1];
  return { pos: new THREE.Vector3(last[0], last[1], last[2]), tangent: new THREE.Vector3(0, 0, 1) };
}

function findClosestArcFraction(path3d: number[][], targetX: number, targetZ: number): number {
  if (path3d.length < 2) return 0.5;
  let totalLen = 0;
  const cum: number[] = [0];
  for (let i = 0; i < path3d.length - 1; i++) {
    const a = path3d[i];
    const b = path3d[i + 1];
    totalLen += Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    cum.push(totalLen);
  }
  if (totalLen <= 1e-6) return 0.5;
  let bestIdx = 0;
  let bestDist = Infinity;
  for (let i = 0; i < path3d.length; i++) {
    const d = Math.hypot(path3d[i][0] - targetX, path3d[i][2] - targetZ);
    if (d < bestDist) {
      bestDist = d;
      bestIdx = i;
    }
  }
  return cum[bestIdx] / totalLen;
}

export interface ActorFrameState {
  personPos: THREE.Vector3;
  personLookDir: THREE.Vector3;
  tractorPos: THREE.Vector3;
  tractorActive: boolean;
  carPos: THREE.Vector3;
  carActive: boolean;
  dronePos: THREE.Vector3;
  droneActive: boolean;
  robotPos: THREE.Vector3;
  robotActive: boolean;
  ambulancePos: THREE.Vector3;
  ambulanceActive: boolean;
  neighborPos: THREE.Vector3;
  neighborVisible: boolean;
  personAboardVehicle: boolean;
  activeFollowPos: THREE.Vector3 | null;
  activeFollowTangent: THREE.Vector3 | null;
  tractorProgress01: number;
}

/**
 * GLB-backed 3D village actors ("Me", Next-Door Neighbor, Autonomous Farm Machine, Home Robot, Autonomous Car, Drone, 119 Ambulance).
 * Every movement follows server-computed SimulationStep paths strictly on the common clock.
 */
export class ProductActorsGroup {
  public readonly root = new THREE.Group();
  private readonly trailGroup = new THREE.Group();

  private readonly residentPerson = new THREE.Group();
  private readonly neighborPerson = new THREE.Group();
  private readonly farmMachine = new THREE.Group();
  private readonly homeRobot = new THREE.Group();
  private readonly autonomousCar = new THREE.Group();
  private readonly droneGroup = new THREE.Group();
  private readonly ambulance119 = new THREE.Group();
  private readonly parcelBox: THREE.Mesh;
  private readonly eveningCrate: THREE.Mesh;
  private readonly watchRing: THREE.Mesh;
  private readonly commArc119: THREE.Line;
  private readonly commArcStaff: THREE.Line;

  private readonly residentHouse: HouseItem;
  private readonly neighborHouse: HouseItem | null;
  private readonly primaryField: FarmlandPlot | null;
  private readonly standbyPoi: PoiItem;
  private readonly marketPoi: PoiItem | null;
  private readonly hospitalPoi: PoiItem;

  private steps: SimulationStep[] = [];
  private currentTimeOfDay: 'morning' | 'afternoon' | 'evening' | 'night' = 'morning';

  constructor(
    residentHouse: HouseItem,
    neighborHouse: HouseItem | null,
    primaryField: FarmlandPlot | null,
    standbyPoi: PoiItem,
    marketPoi: PoiItem | null,
    hospitalPoi: PoiItem,
    models: Record<ModelKey, LoadedMeshPrototype> | null,
  ) {
    this.residentHouse = residentHouse;
    this.neighborHouse = neighborHouse;
    this.primaryField = primaryField;
    this.standbyPoi = standbyPoi;
    this.marketPoi = marketPoi;
    this.hospitalPoi = hospitalPoi;
    this.root.add(this.trailGroup);

    if (models) {
      this.residentPerson.add(instantiatePrototypeMesh(models.person));
      const nbMesh = instantiatePrototypeMesh(models.person);
      nbMesh.scale.set(0.98, 0.96, 0.98);
      this.neighborPerson.add(nbMesh);
      this.farmMachine.add(instantiatePrototypeMesh(models.farm_machine));
      this.homeRobot.add(instantiatePrototypeMesh(models.home_robot));
      this.autonomousCar.add(instantiatePrototypeMesh(models.autonomous_car));
      this.droneGroup.add(instantiatePrototypeMesh(models.drone));
      this.ambulance119.add(instantiatePrototypeMesh(models.ambulance));
    } else {
      this.residentPerson.add(new THREE.Mesh(new THREE.CapsuleGeometry(0.32, 1.1, 6, 12)));
      this.neighborPerson.add(new THREE.Mesh(new THREE.CapsuleGeometry(0.32, 1.05, 6, 12)));
      this.farmMachine.add(new THREE.Mesh(new THREE.BoxGeometry(1.6, 1.5, 2.8)));
      this.homeRobot.add(new THREE.Mesh(new THREE.CapsuleGeometry(0.35, 1.0, 6, 12)));
      this.autonomousCar.add(new THREE.Mesh(new THREE.BoxGeometry(2.2, 1.6, 4.1)));
      this.droneGroup.add(new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.4, 1.6)));
      this.ambulance119.add(new THREE.Mesh(new THREE.BoxGeometry(2.5, 2.2, 5.2)));
    }

    this.parcelBox = new THREE.Mesh(
      new THREE.BoxGeometry(0.68, 0.5, 0.68),
      new THREE.MeshStandardMaterial({ color: 0xd99248, roughness: 0.65 }),
    );
    this.parcelBox.visible = false;

    this.eveningCrate = new THREE.Mesh(
      new THREE.BoxGeometry(0.72, 0.48, 0.56),
      new THREE.MeshStandardMaterial({ color: 0xc8884a, roughness: 0.7 }),
    );
    this.eveningCrate.visible = false;

    const watchGeo = new THREE.TorusGeometry(2.2, 0.22, 10, 28);
    watchGeo.rotateX(Math.PI / 2);
    this.watchRing = new THREE.Mesh(
      watchGeo,
      new THREE.MeshBasicMaterial({ color: 0xe06d58, transparent: true, opacity: 0.78 }),
    );
    this.watchRing.visible = false;

    this.commArc119 = this.buildArc(
      residentHouse.interiorPoint,
      [standbyPoi.x, standbyPoi.y + 8, standbyPoi.z],
      46,
      0xe06d58,
    );
    this.commArcStaff = this.buildArc(
      residentHouse.interiorPoint,
      hospitalPoi.dronePadPoint,
      60,
      0x5e9aa8,
    );
    this.commArc119.visible = false;
    this.commArcStaff.visible = false;

    this.root.add(
      this.residentPerson,
      this.neighborPerson,
      this.farmMachine,
      this.homeRobot,
      this.autonomousCar,
      this.droneGroup,
      this.ambulance119,
      this.parcelBox,
      this.eveningCrate,
      this.watchRing,
      this.commArc119,
      this.commArcStaff,
    );

    this.resetIdlePositions();
  }

  private buildArc(a: number[], b: number[], apexLift: number, colorHex: number): THREE.Line {
    const start = new THREE.Vector3(a[0], a[1] + 4.2, a[2]);
    const end = new THREE.Vector3(b[0], b[1] + 7.5, b[2]);
    const mid = start.clone().lerp(end, 0.5);
    mid.y = Math.max(start.y, end.y) + apexLift;
    const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
    const pts = curve.getPoints(44);
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineDashedMaterial({
      color: colorHex,
      dashSize: 5,
      gapSize: 3.5,
      transparent: true,
      opacity: 0.8,
    });
    const line = new THREE.Line(geo, mat);
    line.computeLineDistances();
    return line;
  }

  public setTimeOfDay(tod: 'morning' | 'afternoon' | 'evening' | 'night'): void {
    this.currentTimeOfDay = tod;
  }

  public setSteps(steps: SimulationStep[]): void {
    this.steps = steps;
    while (this.trailGroup.children.length > 0) {
      this.trailGroup.remove(this.trailGroup.children[0]);
    }

    for (const step of steps) {
      if (step.path3d.length < 2) continue;
      if (step.kind !== 'product_action' && step.kind !== 'ambulance_dispatch' && step.kind !== 'resident_action') {
        continue;
      }
      let color = 0xd98f3c;
      let lift = 0.25;
      if (step.actorId === 'autonomous_tractor') {
        color = 0x6e8c4a;
        lift = 0.18;
      } else if (step.kind === 'resident_action') {
        color = 0xc97f45;
        lift = 0.16;
      } else if (step.kind === 'ambulance_dispatch') {
        color = 0xe06d58;
        lift = 0.35;
      } else if (step.actorId === 'delivery_drone') {
        color = 0x568f9c;
        lift = 0.0;
      } else if (step.actorId === 'home_robot') {
        color = 0x689e82;
        lift = 0.2;
      }
      const pts = step.path3d.map((p) => new THREE.Vector3(p[0], p[1] + lift, p[2]));
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const mat = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.52 });
      this.trailGroup.add(new THREE.Line(geo, mat));
    }
  }

  private resetIdlePositions(): void {
    const door = this.residentHouse.doorPoint;
    const driveEnd = this.residentHouse.drivewayPolyline[this.residentHouse.drivewayPolyline.length - 1];

    if (this.currentTimeOfDay === 'night') {
      const ip = this.residentHouse.interiorPoint;
      this.residentPerson.position.set(ip[0] - 0.5, ip[1], ip[2]);
      this.residentPerson.lookAt(door[0], ip[1], door[2]);
      this.homeRobot.position.set(ip[0] + 0.8, ip[1], ip[2]);
      this.homeRobot.lookAt(door[0], ip[1], door[2]);
    } else {
      const porchX = door[0] + (driveEnd[0] - door[0]) * 0.14;
      const porchZ = door[2] + (driveEnd[2] - door[2]) * 0.14;
      this.residentPerson.position.set(porchX, door[1], porchZ);
      this.residentPerson.lookAt(driveEnd[0], door[1], driveEnd[2]);

      this.homeRobot.position.set(door[0] + 0.4, door[1], door[2] - 1.3);
      this.homeRobot.lookAt(driveEnd[0], door[1], driveEnd[2]);
    }
    this.residentPerson.visible = true;

    // Next-door neighbor standing warmly by their front yard in the evening!
    if (this.neighborHouse && this.currentTimeOfDay === 'evening') {
      const nbDoor = this.neighborHouse.doorPoint;
      const nbDrv = this.neighborHouse.drivewayPolyline[this.neighborHouse.drivewayPolyline.length - 1];
      const nx = nbDrv[0] + (nbDoor[0] - nbDrv[0]) * 0.26;
      const nz = nbDrv[2] + (nbDoor[2] - nbDrv[2]) * 0.26;
      this.neighborPerson.position.set(nx, nbDrv[1], nz);
      this.neighborPerson.lookAt(driveEnd[0], nbDrv[1], driveEnd[2]);
      this.neighborPerson.visible = true;

      // Crate on driveway waiting to be tidied in evening
      const midX = (door[0] + driveEnd[0]) * 0.5;
      const midY = (door[1] + driveEnd[1]) * 0.5 + 0.24;
      const midZ = (door[2] + driveEnd[2]) * 0.5;
      this.eveningCrate.position.set(midX, midY, midZ);
      this.eveningCrate.visible = true;
    } else {
      this.neighborPerson.visible = false;
      this.eveningCrate.visible = false;
    }

    // Farm machine parked neatly inside the primary farmland plot
    const tractorStep = this.steps.find((s) => s.actorId === 'autonomous_tractor' && s.path3d.length > 0);
    if (tractorStep) {
      const p0 = tractorStep.path3d[0];
      this.farmMachine.position.set(p0[0], p0[1], p0[2]);
      if (tractorStep.path3d.length > 1) {
        const p1 = tractorStep.path3d[1];
        this.farmMachine.lookAt(p1[0], p1[1], p1[2]);
      }
      this.farmMachine.visible = true;
    } else if (this.primaryField) {
      const fx = this.primaryField.minX + 10;
      const fz = this.primaryField.minZ + 14;
      this.farmMachine.position.set(fx, this.primaryField.baseY, fz);
      this.farmMachine.lookAt(fx + 20, this.primaryField.baseY, fz);
      this.farmMachine.visible = this.currentTimeOfDay !== 'night';
    } else {
      this.farmMachine.visible = false;
    }

    const firstCar = this.steps.find((s) => s.actorId === 'autonomous_car' && s.path3d.length > 0);
    const sb = firstCar ? firstCar.path3d[0] : this.standbyPoi.roadPoint;
    this.autonomousCar.position.set(sb[0], sb[1], sb[2]);
    this.autonomousCar.visible = this.steps.some((s) => s.actorId === 'autonomous_car');

    const hasAmb = this.steps.some((s) => s.kind === 'ambulance_dispatch');
    this.ambulance119.visible = hasAmb;
    if (hasAmb) {
      const firstAmb = this.steps.find((s) => s.kind === 'ambulance_dispatch' && s.path3d.length > 0);
      const ab = firstAmb ? firstAmb.path3d[0] : this.standbyPoi.roadPoint;
      this.ambulance119.position.set(ab[0], ab[1], ab[2]);
    }

    const pad = this.hospitalPoi.dronePadPoint;
    this.droneGroup.position.set(pad[0], pad[1] + 0.5, pad[2]);
    this.droneGroup.visible = this.steps.some((s) => s.actorId === 'delivery_drone');

    this.watchRing.visible = this.steps.some((s) => s.actorId === 'health_watch') && this.currentTimeOfDay === 'night';
    const ip = this.residentHouse.interiorPoint;
    this.watchRing.position.set(ip[0], ip[1] + 5.2, ip[2]);

    this.parcelBox.visible = false;
    this.commArc119.visible = false;
    this.commArcStaff.visible = false;
  }

  public updateAtClock(clockSec: number, animPhase: number): ActorFrameState {
    this.resetIdlePositions();

    if (this.watchRing.visible) {
      const pulse = 1 + Math.sin(animPhase * 4.5) * (clockSec <= 12 ? 0.28 : 0.07);
      this.watchRing.scale.set(pulse, 1, pulse);
    }

    let activeFollowPos: THREE.Vector3 | null = null;
    let activeFollowTangent: THREE.Vector3 | null = null;
    let tractorProgress01 = 0;
    let personWalking = false;
    let personAboardVehicle = false;
    let tractorActive = false;
    let carActive = false;
    let droneActive = false;
    let robotActive = false;
    let ambulanceActive = false;

    for (const step of this.steps) {
      if (step.kind === 'medical_contact') {
        const active = clockSec >= step.startSec && clockSec <= step.endSec + 18;
        if (step.actionId === '119') this.commArc119.visible = active;
        if (step.actionId === 'on_call_staff') this.commArcStaff.visible = active;
        continue;
      }
      if (step.kind === 'hospital_handover') {
        continue;
      }

      const dur = Math.max(0.1, step.endSec - step.startSec);
      const progress =
        clockSec <= step.startSec ? 0 : clockSec >= step.endSec ? 1 : (clockSec - step.startSec) / dur;
      const isActive = clockSec >= step.startSec && clockSec <= step.endSec;

      if (step.actorId === 'autonomous_tractor' && step.actionId === 'till_field' && clockSec >= step.startSec) {
        tractorActive = true;
        tractorProgress01 = Math.max(tractorProgress01, progress);
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.farmMachine.position.copy(pos);
        this.farmMachine.lookAt(pos.clone().add(tangent));
        if (isActive && !activeFollowPos) activeFollowPos = pos.clone();
      } else if (step.actorId === 'autonomous_car' && clockSec >= step.startSec) {
        carActive = true;
        this.autonomousCar.visible = true;

        if (step.actionId === 'visit_market' && this.marketPoi) {
          const mktFrac = findClosestArcFraction(step.path3d, this.marketPoi.x, this.marketPoi.z);
          const stopHalf = 0.06;
          let mappedProg = progress;
          let parkedAtMarket = false;
          if (progress < mktFrac - stopHalf) {
            mappedProg = (progress / Math.max(0.05, mktFrac - stopHalf)) * mktFrac;
          } else if (progress <= mktFrac + stopHalf) {
            mappedProg = mktFrac;
            parkedAtMarket = true;
          } else {
            mappedProg =
              mktFrac +
              ((progress - (mktFrac + stopHalf)) / Math.max(0.05, 1 - (mktFrac + stopHalf))) *
                (1 - mktFrac);
          }
          const { pos, tangent } = samplePolylineAtProgress(step.path3d, mappedProg);
          this.autonomousCar.position.copy(pos);
          this.autonomousCar.lookAt(pos.clone().add(tangent));

          if (isActive) {
            if (parkedAtMarket) {
              // Stepped out right in front of Goheung Traditional Market!
              this.residentPerson.visible = true;
              this.residentPerson.position.set(pos.x + 2.2, pos.y, pos.z - 1.2);
              this.residentPerson.lookAt(this.marketPoi.x, pos.y, this.marketPoi.z);
              activeFollowPos = this.residentPerson.position.clone();
            } else {
              // Check if car has reached home yet (if visit_market included pickup leg)
              const homeDrv = this.residentHouse.drivewayPolyline[this.residentHouse.drivewayPolyline.length - 1];
              const homeFrac =
                step.path3d.length > 4 &&
                Math.hypot(step.path3d[0][0] - homeDrv[0], step.path3d[0][2] - homeDrv[2]) > 80
                  ? findClosestArcFraction(step.path3d, homeDrv[0], homeDrv[2])
                  : 0;
              if (mappedProg >= homeFrac) {
                personAboardVehicle = true;
                this.residentPerson.visible = false;
                this.residentPerson.position.copy(pos);
                activeFollowPos = pos.clone();
                activeFollowTangent = tangent.clone();
              }
            }
          } else if (clockSec >= step.endSec) {
            const drv = this.residentHouse.drivewayPolyline[this.residentHouse.drivewayPolyline.length - 1];
            this.residentPerson.visible = true;
            this.residentPerson.position.set(drv[0] + 1.4, drv[1], drv[2] - 0.8);
            this.residentPerson.lookAt(this.residentHouse.doorPoint[0], drv[1], this.residentHouse.doorPoint[2]);
          }
        } else {
          const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
          this.autonomousCar.position.copy(pos);
          this.autonomousCar.lookAt(pos.clone().add(tangent));
          if (step.actionId === 'transport_to_hospital') {
            if (isActive) {
              personAboardVehicle = true;
              this.residentPerson.visible = false;
              this.residentPerson.position.copy(pos);
              activeFollowPos = pos.clone();
              activeFollowTangent = tangent.clone();
            } else if (clockSec >= step.endSec) {
              this.residentPerson.visible = true;
              this.residentPerson.position.set(pos.x + 2.2, pos.y, pos.z);
            }
          }
          if (isActive && this.currentTimeOfDay === 'night') {
            activeFollowPos = pos.clone();
            activeFollowTangent = tangent.clone();
          }
        }
      } else if (step.kind === 'resident_action' && clockSec >= step.startSec) {
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        const bob = isActive ? Math.abs(Math.sin(animPhase * 7.5)) * 0.06 : 0;
        this.residentPerson.visible = true;
        personAboardVehicle = false;
        this.residentPerson.position.set(pos.x, pos.y + bob, pos.z);
        if (isActive) {
          personWalking = true;
          this.residentPerson.lookAt(pos.clone().add(tangent));
        } else if (clockSec >= step.endSec) {
          if (step.actionId === 'walk_to_meet_neighbor' && this.neighborPerson.visible) {
            this.residentPerson.lookAt(
              this.neighborPerson.position.x,
              pos.y,
              this.neighborPerson.position.z,
            );
          } else if (step.actionId === 'shop_at_traditional_market' && this.marketPoi) {
            this.residentPerson.lookAt(this.marketPoi.x, pos.y, this.marketPoi.z);
          } else {
            this.residentPerson.lookAt(
              this.farmMachine.position.x,
              pos.y,
              this.farmMachine.position.z,
            );
          }
        }
        if (isActive || step.actionId === 'walk_to_meet_neighbor' || step.actionId === 'walk_to_inspect_field') {
          activeFollowPos = pos.clone();
        }
      } else if (step.kind === 'ambulance_dispatch' && clockSec >= step.startSec) {
        ambulanceActive = true;
        this.ambulance119.visible = true;
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.ambulance119.position.copy(pos);
        this.ambulance119.lookAt(pos.clone().add(tangent));
        if (step.actionId === 'ambulance_to_hospital') {
          if (isActive) {
            personAboardVehicle = true;
            this.residentPerson.visible = false;
            this.residentPerson.position.copy(pos);
          } else if (clockSec >= step.endSec) {
            this.residentPerson.visible = true;
            this.residentPerson.position.set(pos.x + 2.2, pos.y, pos.z);
          }
        }
        if (isActive) {
          activeFollowPos = pos.clone();
          activeFollowTangent = tangent.clone();
        }
      } else if (step.actorId === 'home_robot' && clockSec >= step.startSec) {
        robotActive = true;
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.homeRobot.position.copy(pos);
        this.homeRobot.lookAt(pos.clone().add(tangent));
        if (step.actionId === 'assist_walking') {
          this.residentPerson.position.set(pos.x - 0.65, pos.y, pos.z);
          this.residentPerson.lookAt(pos.clone().add(tangent));
        }
        if (step.actionId === 'carry_items') {
          if (progress >= 0.35 && progress < 0.85) {
            // Robot is carrying the box from driveway into porch!
            this.eveningCrate.visible = true;
            this.eveningCrate.position.set(pos.x, pos.y + 0.92, pos.z);
          } else if (progress >= 0.85) {
            this.eveningCrate.visible = false;
            this.parcelBox.visible = false;
          }
        }
      } else if (step.actorId === 'delivery_drone' && clockSec >= step.startSec) {
        droneActive = isActive;
        this.droneGroup.visible = true;
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.droneGroup.position.copy(pos);
        const horiz = new THREE.Vector3(pos.x + tangent.x, pos.y, pos.z + tangent.z);
        if (horiz.distanceToSquared(pos) > 1e-4) this.droneGroup.lookAt(horiz);
        if (clockSec >= step.endSec) {
          const drop = step.path3d[step.path3d.length - 1];
          this.parcelBox.position.set(drop[0], drop[1] - 1.25, drop[2]);
          this.parcelBox.visible = true;
          this.droneGroup.visible = false;
        }
      }
    }

    if (this.neighborPerson.visible) {
      this.neighborPerson.lookAt(
        this.residentPerson.position.x,
        this.neighborPerson.position.y,
        this.residentPerson.position.z,
      );
    }

    const lookDir = new THREE.Vector3(0, 0, 1).applyQuaternion(this.residentPerson.quaternion);
    if (!personWalking && this.currentTimeOfDay === 'morning' && clockSec > 30) {
      lookDir.copy(this.farmMachine.position).sub(this.residentPerson.position).setY(0).normalize();
    } else if (!personWalking && this.currentTimeOfDay === 'evening' && this.neighborPerson.visible && clockSec > 10) {
      lookDir.copy(this.neighborPerson.position).sub(this.residentPerson.position).setY(0).normalize();
    }

    return {
      personPos: this.residentPerson.position.clone(),
      personLookDir: lookDir,
      tractorPos: this.farmMachine.position.clone(),
      tractorActive,
      carPos: this.autonomousCar.position.clone(),
      carActive,
      dronePos: this.droneGroup.position.clone(),
      droneActive,
      robotPos: this.homeRobot.position.clone(),
      robotActive,
      ambulancePos: this.ambulance119.position.clone(),
      ambulanceActive,
      neighborPos: this.neighborPerson.position.clone(),
      neighborVisible: this.neighborPerson.visible,
      personAboardVehicle,
      activeFollowPos,
      activeFollowTangent,
      tractorProgress01,
    };
  }
}
