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

export interface ActorFrameState {
  personPos: THREE.Vector3;
  personLookDir: THREE.Vector3;
  tractorPos: THREE.Vector3;
  activeFollowPos: THREE.Vector3 | null;
  tractorProgress01: number;
}

/**
 * GLB-backed 3D village actors ("Me", Autonomous Farm Machine, Home Robot, Autonomous Car, Drone, 119 Ambulance).
 * Every movement follows server-computed SimulationStep paths strictly on the common clock.
 */
export class ProductActorsGroup {
  public readonly root = new THREE.Group();
  private readonly trailGroup = new THREE.Group();

  private readonly residentPerson = new THREE.Group();
  private readonly farmMachine = new THREE.Group();
  private readonly homeRobot = new THREE.Group();
  private readonly autonomousCar = new THREE.Group();
  private readonly droneGroup = new THREE.Group();
  private readonly ambulance119 = new THREE.Group();
  private readonly parcelBox: THREE.Mesh;
  private readonly watchRing: THREE.Mesh;
  private readonly commArc119: THREE.Line;
  private readonly commArcStaff: THREE.Line;

  private readonly residentHouse: HouseItem;
  private readonly primaryField: FarmlandPlot | null;
  private readonly standbyPoi: PoiItem;
  private readonly hospitalPoi: PoiItem;

  private steps: SimulationStep[] = [];
  private currentTimeOfDay: 'morning' | 'afternoon' | 'evening' | 'night' = 'morning';

  constructor(
    residentHouse: HouseItem,
    primaryField: FarmlandPlot | null,
    standbyPoi: PoiItem,
    hospitalPoi: PoiItem,
    models: Record<ModelKey, LoadedMeshPrototype> | null,
  ) {
    this.residentHouse = residentHouse;
    this.primaryField = primaryField;
    this.standbyPoi = standbyPoi;
    this.hospitalPoi = hospitalPoi;
    this.root.add(this.trailGroup);

    if (models) {
      this.residentPerson.add(instantiatePrototypeMesh(models.person));
      this.farmMachine.add(instantiatePrototypeMesh(models.farm_machine));
      this.homeRobot.add(instantiatePrototypeMesh(models.home_robot));
      this.autonomousCar.add(instantiatePrototypeMesh(models.autonomous_car));
      this.droneGroup.add(instantiatePrototypeMesh(models.drone));
      this.ambulance119.add(instantiatePrototypeMesh(models.ambulance));
    } else {
      // Fallback simple geometry if constructed synchronously before async GLB load
      this.residentPerson.add(new THREE.Mesh(new THREE.CapsuleGeometry(0.32, 1.1, 6, 12)));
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
      this.farmMachine,
      this.homeRobot,
      this.autonomousCar,
      this.droneGroup,
      this.ambulance119,
      this.parcelBox,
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
      // Morning/Day/Evening: standing warmly right outside my front porch facing the sunny lane!
      const porchX = door[0] + (driveEnd[0] - door[0]) * 0.14;
      const porchZ = door[2] + (driveEnd[2] - door[2]) * 0.14;
      this.residentPerson.position.set(porchX, door[1], porchZ);
      this.residentPerson.lookAt(driveEnd[0], door[1], driveEnd[2]);

      this.homeRobot.position.set(door[0] + 0.4, door[1], door[2] - 1.3);
      this.homeRobot.lookAt(driveEnd[0], door[1], driveEnd[2]);
    }
    this.residentPerson.visible = true;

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
    let tractorProgress01 = 0;
    let personWalking = false;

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
        tractorProgress01 = Math.max(tractorProgress01, progress);
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.farmMachine.position.copy(pos);
        this.farmMachine.lookAt(pos.clone().add(tangent));
        if (isActive && !activeFollowPos) activeFollowPos = pos.clone();
      } else if (step.kind === 'resident_action' && clockSec >= step.startSec) {
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        // Subtle natural walking bob while moving
        const bob = isActive ? Math.abs(Math.sin(animPhase * 7.5)) * 0.06 : 0;
        this.residentPerson.position.set(pos.x, pos.y + bob, pos.z);
        if (isActive) {
          personWalking = true;
          this.residentPerson.lookAt(pos.clone().add(tangent));
        } else if (clockSec >= step.endSec) {
          // Once arrived at field edge, turn toward the autonomous farm machine to inspect!
          this.residentPerson.lookAt(
            this.farmMachine.position.x,
            pos.y,
            this.farmMachine.position.z,
          );
        }
        activeFollowPos = pos.clone();
      } else if (step.kind === 'ambulance_dispatch' && clockSec >= step.startSec) {
        this.ambulance119.visible = true;
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.ambulance119.position.copy(pos);
        this.ambulance119.lookAt(pos.clone().add(tangent));
        if (step.actionId === 'ambulance_to_hospital') {
          this.residentPerson.visible = clockSec >= step.endSec;
          if (clockSec >= step.endSec) {
            this.residentPerson.position.set(pos.x + 2.2, pos.y, pos.z);
          }
        }
        if (isActive) activeFollowPos = pos.clone();
      } else if (step.actorId === 'home_robot' && clockSec >= step.startSec) {
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.homeRobot.position.copy(pos);
        this.homeRobot.lookAt(pos.clone().add(tangent));
        if (step.actionId === 'assist_walking') {
          this.residentPerson.position.set(pos.x - 0.65, pos.y, pos.z);
          this.residentPerson.lookAt(pos.clone().add(tangent));
        }
        if (step.actionId === 'carry_items' && clockSec >= step.endSec) {
          this.parcelBox.visible = false;
        }
      } else if (step.actorId === 'delivery_drone' && clockSec >= step.startSec) {
        this.droneGroup.visible = true;
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.droneGroup.position.copy(pos);
        const horiz = new THREE.Vector3(pos.x + tangent.x, pos.y, pos.z + tangent.z);
        if (horiz.distanceToSquared(pos) > 1e-4) this.droneGroup.lookAt(horiz);
        if (clockSec >= step.endSec) {
          const drop = step.path3d[step.path3d.length - 1];
          this.parcelBox.position.set(drop[0], drop[1] - 1.25, drop[2]);
          this.parcelBox.visible = true;
        }
      } else if (step.actorId === 'autonomous_car' && clockSec >= step.startSec) {
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.autonomousCar.position.copy(pos);
        this.autonomousCar.lookAt(pos.clone().add(tangent));
        if (step.actionId === 'transport_to_hospital') {
          this.residentPerson.visible = clockSec >= step.endSec;
          if (clockSec >= step.endSec) {
            this.residentPerson.position.set(pos.x + 2.2, pos.y, pos.z);
          }
        }
        if (isActive && this.currentTimeOfDay === 'night') activeFollowPos = pos.clone();
      }
    }

    const lookDir = new THREE.Vector3(0, 0, 1).applyQuaternion(this.residentPerson.quaternion);
    if (!personWalking && this.currentTimeOfDay === 'morning' && clockSec > 30) {
      lookDir.copy(this.farmMachine.position).sub(this.residentPerson.position).setY(0).normalize();
    }

    return {
      personPos: this.residentPerson.position.clone(),
      personLookDir: lookDir,
      tractorPos: this.farmMachine.position.clone(),
      activeFollowPos,
      tractorProgress01,
    };
  }
}
