import * as THREE from 'three';
import type { components } from '../types';

type SimulationStep = components['schemas']['SimulationStep'];
type HouseItem = components['schemas']['HouseItem'];
type PoiItem = components['schemas']['PoiItem'];

function samplePolylineAtProgress(path3d: number[][], progress01: number): { pos: THREE.Vector3; tangent: THREE.Vector3 } {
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

/**
 * Simple logo-free geometric 3D models for all 4 catalog products + 119 ambulance + simulated medical links.
 * Driven strictly by server-returned SimulationStep trajectories on the common clock.
 */
export class ProductActorsGroup {
  public readonly root = new THREE.Group();
  private readonly trailGroup = new THREE.Group();

  private readonly watchRing: THREE.Mesh;
  private readonly homeRobot: THREE.Group;
  private readonly residentAvatar: THREE.Group;
  private readonly droneGroup: THREE.Group;
  private readonly rotorMeshes: THREE.Mesh[] = [];
  private readonly reliefKitBox: THREE.Mesh;
  private readonly autonomousCar: THREE.Group;
  private readonly ambulance119: THREE.Group;
  private readonly commArc119: THREE.Line;
  private readonly commArcStaff: THREE.Line;

  private residentHouse: HouseItem;
  private standbyPoi: PoiItem;
  private hospitalPoi: PoiItem;
  private steps: SimulationStep[] = [];

  constructor(residentHouse: HouseItem, standbyPoi: PoiItem, hospitalPoi: PoiItem) {
    this.residentHouse = residentHouse;
    this.standbyPoi = standbyPoi;
    this.hospitalPoi = hospitalPoi;
    this.root.add(this.trailGroup);

    // 1. Health Watch: simple glowing coral ring above resident's home interior
    const watchGeo = new THREE.TorusGeometry(3.2, 0.38, 12, 32);
    watchGeo.rotateX(Math.PI / 2);
    const watchMat = new THREE.MeshBasicMaterial({ color: 0xf0786c, transparent: true, opacity: 0.85 });
    this.watchRing = new THREE.Mesh(watchGeo, watchMat);
    this.root.add(this.watchRing);

    // 2. Home Helper Robot: logo-free geometric capsule + sphere head
    this.homeRobot = new THREE.Group();
    const bodyMesh = new THREE.Mesh(
      new THREE.CapsuleGeometry(0.65, 1.2, 8, 16),
      new THREE.MeshStandardMaterial({ color: 0x6cd4a0, roughness: 0.35, metalness: 0.1, emissive: 0x184d35 }),
    );
    bodyMesh.position.y = 1.3;
    const headMesh = new THREE.Mesh(
      new THREE.SphereGeometry(0.5, 16, 12),
      new THREE.MeshStandardMaterial({ color: 0xe6f7ef, roughness: 0.3, emissive: 0x245940 }),
    );
    headMesh.position.y = 2.45;
    this.homeRobot.add(bodyMesh, headMesh);
    this.root.add(this.homeRobot);

    // Virtual Resident simple geometric figure
    this.residentAvatar = new THREE.Group();
    const resBody = new THREE.Mesh(
      new THREE.CapsuleGeometry(0.58, 1.1, 8, 14),
      new THREE.MeshStandardMaterial({ color: 0xf4d590, roughness: 0.5, emissive: 0x3b2c10 }),
    );
    resBody.position.y = 1.2;
    this.residentAvatar.add(resBody);
    this.root.add(this.residentAvatar);

    // 3. Delivery Drone: simple geometric X-frame + 4 flat discs + suspended relief parcel
    this.droneGroup = new THREE.Group();
    const armMat = new THREE.MeshStandardMaterial({ color: 0xd8ecfa, roughness: 0.3, emissive: 0x163c54 });
    const armA = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.28, 0.36), armMat);
    armA.rotation.y = Math.PI / 4;
    const armB = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.28, 0.36), armMat);
    armB.rotation.y = -Math.PI / 4;
    const core = new THREE.Mesh(
      new THREE.CylinderGeometry(0.85, 0.85, 0.55, 16),
      new THREE.MeshStandardMaterial({ color: 0x5ec2e6, emissive: 0x1c5c75, roughness: 0.25 }),
    );
    const parcelOnDrone = new THREE.Mesh(
      new THREE.BoxGeometry(1.0, 0.75, 1.0),
      new THREE.MeshStandardMaterial({ color: 0xf09c52, emissive: 0x4d2808, roughness: 0.4 }),
    );
    parcelOnDrone.position.y = -0.65;
    this.droneGroup.add(armA, armB, core, parcelOnDrone);

    const rotorGeo = new THREE.CylinderGeometry(0.95, 0.95, 0.08, 16);
    const rotorMat = new THREE.MeshBasicMaterial({ color: 0x8be0ff, transparent: true, opacity: 0.65 });
    const offsets = [
      [1.45, 0.25, 1.45],
      [-1.45, 0.25, 1.45],
      [1.45, 0.25, -1.45],
      [-1.45, 0.25, -1.45],
    ];
    for (const [ox, oy, oz] of offsets) {
      const r = new THREE.Mesh(rotorGeo, rotorMat);
      r.position.set(ox, oy, oz);
      this.rotorMeshes.push(r);
      this.droneGroup.add(r);
    }
    const droneBeacon = new THREE.PointLight(0x5ec2e6, 18, 36);
    droneBeacon.position.set(0, -0.5, 0);
    this.droneGroup.add(droneBeacon);
    this.root.add(this.droneGroup);

    this.reliefKitBox = new THREE.Mesh(
      new THREE.BoxGeometry(1.15, 0.85, 1.15),
      new THREE.MeshStandardMaterial({ color: 0xf09c52, emissive: 0x4d2808, roughness: 0.4 }),
    );
    this.reliefKitBox.visible = false;
    this.root.add(this.reliefKitBox);

    // 4. Autonomous Vehicle: simple rounded rectangular pod (no brand styling)
    this.autonomousCar = new THREE.Group();
    const chassis = new THREE.Mesh(
      new THREE.BoxGeometry(2.6, 1.45, 4.6),
      new THREE.MeshStandardMaterial({ color: 0xf0b45a, roughness: 0.32, metalness: 0.15, emissive: 0x4a310a }),
    );
    chassis.position.y = 1.05;
    const cabin = new THREE.Mesh(
      new THREE.BoxGeometry(2.2, 0.95, 2.8),
      new THREE.MeshStandardMaterial({ color: 0xd9ecff, roughness: 0.2, metalness: 0.25, emissive: 0x1d3550 }),
    );
    cabin.position.y = 2.05;
    const headLight = new THREE.PointLight(0xffe2a8, 26, 42);
    headLight.position.set(0, 1.4, 2.8);
    this.autonomousCar.add(chassis, cabin, headLight);
    this.root.add(this.autonomousCar);

    // 5. 119 Ambulance: simple geometric white emergency box van + coral beacon bar
    this.ambulance119 = new THREE.Group();
    const ambBody = new THREE.Mesh(
      new THREE.BoxGeometry(2.8, 2.3, 5.6),
      new THREE.MeshStandardMaterial({ color: 0xf2f6fb, roughness: 0.3, emissive: 0x1f2836 }),
    );
    ambBody.position.y = 1.45;
    const ambBar = new THREE.Mesh(
      new THREE.BoxGeometry(1.9, 0.35, 0.8),
      new THREE.MeshBasicMaterial({ color: 0xf0786c }),
    );
    ambBar.position.set(0, 2.78, 1.4);
    const ambLight = new THREE.PointLight(0xf0786c, 32, 52);
    ambLight.position.set(0, 3.1, 1.4);
    this.ambulance119.add(ambBody, ambBar, ambLight);
    this.ambulance119.visible = false;
    this.root.add(this.ambulance119);

    // 6. Simulated Medical Connection Arcs (119 & On-Call Staff)
    this.commArc119 = this.buildArc(
      residentHouse.interiorPoint,
      [standbyPoi.x, standbyPoi.y + 8, standbyPoi.z],
      48,
      0xf0786c,
    );
    this.commArcStaff = this.buildArc(
      residentHouse.interiorPoint,
      hospitalPoi.dronePadPoint,
      62,
      0x5ec2e6,
    );
    this.commArc119.visible = false;
    this.commArcStaff.visible = false;
    this.root.add(this.commArc119, this.commArcStaff);

    this.resetIdlePositions();
  }

  private buildArc(a: number[], b: number[], apexLift: number, colorHex: number): THREE.Line {
    const start = new THREE.Vector3(a[0], a[1] + 4.5, a[2]);
    const end = new THREE.Vector3(b[0], b[1] + 8.0, b[2]);
    const mid = start.clone().lerp(end, 0.5);
    mid.y = Math.max(start.y, end.y) + apexLift;
    const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
    const pts = curve.getPoints(48);
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineDashedMaterial({
      color: colorHex,
      dashSize: 6,
      gapSize: 4,
      transparent: true,
      opacity: 0.85,
    });
    const line = new THREE.Line(geo, mat);
    line.computeLineDistances();
    return line;
  }

  private resetIdlePositions(): void {
    const ip = this.residentHouse.interiorPoint;
    this.watchRing.position.set(ip[0], ip[1] + 5.6, ip[2]);
    this.homeRobot.position.set(ip[0] + 0.8, ip[1], ip[2]);
    this.residentAvatar.position.set(ip[0] - 0.6, ip[1], ip[2]);
    this.residentAvatar.visible = true;

    const pad = this.hospitalPoi.dronePadPoint;
    this.droneGroup.position.set(pad[0], pad[1] + 0.8, pad[2]);

    // Position car at first car step's origin (handles farther outpost in Case C cleanly!)
    const firstCarStep = this.steps.find((s) => s.actorId === 'autonomous_car' && s.path3d.length > 0);
    const sb = firstCarStep ? firstCarStep.path3d[0] : this.standbyPoi.roadPoint;
    this.autonomousCar.position.set(sb[0], sb[1], sb[2]);

    const hasAmb = this.steps.some((s) => s.kind === 'ambulance_dispatch');
    this.ambulance119.visible = hasAmb;
    if (hasAmb) {
      const firstAmb = this.steps.find((s) => s.kind === 'ambulance_dispatch' && s.path3d.length > 0);
      const ab = firstAmb ? firstAmb.path3d[0] : this.standbyPoi.roadPoint;
      this.ambulance119.position.set(ab[0], ab[1], ab[2]);
    }

    this.reliefKitBox.visible = false;
    this.commArc119.visible = false;
    this.commArcStaff.visible = false;
  }

  public setSteps(steps: SimulationStep[]): void {
    this.steps = steps;
    while (this.trailGroup.children.length > 0) {
      const child = this.trailGroup.children[0];
      this.trailGroup.remove(child);
    }

    for (const step of steps) {
      if ((step.kind !== 'product_action' && step.kind !== 'ambulance_dispatch') || step.path3d.length < 2) {
        continue;
      }
      let color = 0xf0b45a;
      let lift = 0.65;
      if (step.kind === 'ambulance_dispatch') {
        color = 0xf0786c;
        lift = 0.72;
      } else if (step.actorId === 'delivery_drone') {
        color = 0x5ec2e6;
        lift = 0.0;
      } else if (step.actorId === 'home_robot') {
        color = 0x6cd4a0;
        lift = 0.45;
      }
      const pts = step.path3d.map((p) => new THREE.Vector3(p[0], p[1] + lift, p[2]));
      const geo = new THREE.BufferGeometry().setFromPoints(pts);
      const mat = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.65 });
      this.trailGroup.add(new THREE.Line(geo, mat));
    }
  }

  public updateAtClock(clockSec: number, animPhase: number): THREE.Vector3 | null {
    this.resetIdlePositions();

    const watchPulse = 1 + Math.sin(animPhase * 5) * (clockSec <= 12 ? 0.32 : 0.08);
    this.watchRing.scale.set(watchPulse, 1, watchPulse);

    for (const r of this.rotorMeshes) {
      r.rotation.y = animPhase * 18;
    }

    let followTarget: THREE.Vector3 | null = null;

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
      const progress = clockSec <= step.startSec ? 0 : clockSec >= step.endSec ? 1 : (clockSec - step.startSec) / dur;
      const isActive = clockSec >= step.startSec && clockSec <= step.endSec;

      if (step.kind === 'ambulance_dispatch' && clockSec >= step.startSec) {
        this.ambulance119.visible = true;
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.ambulance119.position.copy(pos);
        this.ambulance119.lookAt(pos.clone().add(tangent));
        if (step.actionId === 'ambulance_to_hospital') {
          this.residentAvatar.visible = false;
          if (clockSec >= step.endSec) {
            this.residentAvatar.visible = true;
            this.residentAvatar.position.set(pos.x + 2.4, pos.y, pos.z);
          }
        }
        if (isActive) followTarget = pos.clone();
      } else if (step.actorId === 'home_robot' && clockSec >= step.startSec) {
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.homeRobot.position.copy(pos);
        this.homeRobot.lookAt(pos.clone().add(tangent));

        if (step.actionId === 'carry_items' && clockSec >= step.endSec) {
          this.reliefKitBox.visible = false;
        }
        if (step.actionId === 'assist_walking') {
          this.residentAvatar.position.set(pos.x - 0.7, pos.y, pos.z);
        }
        if (isActive) followTarget = pos.clone();
      } else if (step.actorId === 'delivery_drone' && clockSec >= step.startSec) {
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.droneGroup.position.copy(pos);
        const horizTarget = new THREE.Vector3(pos.x + tangent.x, pos.y, pos.z + tangent.z);
        if (horizTarget.distanceToSquared(pos) > 1e-4) {
          this.droneGroup.lookAt(horizTarget);
        }
        if (clockSec >= step.endSec) {
          const drop = step.path3d[step.path3d.length - 1];
          this.reliefKitBox.position.set(drop[0], drop[1] - 1.1, drop[2]);
          this.reliefKitBox.visible = true;
        }
        if (isActive && !followTarget) followTarget = pos.clone();
      } else if (step.actorId === 'autonomous_car' && clockSec >= step.startSec) {
        const { pos, tangent } = samplePolylineAtProgress(step.path3d, progress);
        this.autonomousCar.position.copy(pos);
        this.autonomousCar.lookAt(pos.clone().add(tangent));

        if (step.actionId === 'transport_to_hospital') {
          this.residentAvatar.visible = false;
          if (clockSec >= step.endSec) {
            this.residentAvatar.visible = true;
            this.residentAvatar.position.set(pos.x + 2.2, pos.y, pos.z);
          }
        }
        if (isActive) followTarget = pos.clone();
      }
    }

    return followTarget;
  }
}
