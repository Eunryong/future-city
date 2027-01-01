"""Server-only geometry, road-adherence, home-robot zone, and 2D/3D building collision checks."""

from __future__ import annotations

import math
from .schemas import BuildingBox, HouseItem, ProductSpec, RegionMapData, SimulationStep


def point_to_segment_distance_2d(
    px: float, pz: float, ax: float, az: float, bx: float, bz: float
) -> float:
    vx, vz = bx - ax, bz - az
    wx, wz = px - ax, pz - az
    seg_len_sq = vx * vx + vz * vz
    if seg_len_sq <= 1e-9:
        return math.hypot(px - ax, pz - az)
    t = max(0.0, min(1.0, (wx * vx + wz * vz) / seg_len_sq))
    return math.hypot(px - (ax + t * vx), pz - (az + t * vz))


def segment_intersects_aabb_2d(
    ax: float,
    az: float,
    bx: float,
    bz: float,
    min_x: float,
    max_x: float,
    min_z: float,
    max_z: float,
    pad: float = 0.0,
) -> bool:
    x0, x1 = min_x - pad, max_x + pad
    z0, z1 = min_z - pad, max_z + pad
    t0, t1 = 0.0, 1.0
    dx, dz = bx - ax, bz - az
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dz, az - z0), (dz, z1 - az)):
        if abs(p) < 1e-12:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def segment_intersects_aabb_3d(
    p0: list[float],
    p1: list[float],
    bldg: BuildingBox,
    pad_xz: float = 0.0,
    pad_y: float = 0.0,
) -> bool:
    bounds = (
        (bldg.minX - pad_xz, bldg.maxX + pad_xz),
        (bldg.baseY - pad_y, bldg.baseY + bldg.heightMeters + pad_y),
        (bldg.minZ - pad_xz, bldg.maxZ + pad_xz),
    )
    t0, t1 = 0.0, 1.0
    for axis in range(3):
        lo, hi = bounds[axis]
        d = p1[axis] - p0[axis]
        if abs(d) < 1e-12:
            if p0[axis] < lo or p0[axis] > hi:
                return False
        else:
            inv = 1.0 / d
            t_near = (lo - p0[axis]) * inv
            t_far = (hi - p0[axis]) * inv
            if t_near > t_far:
                t_near, t_far = t_far, t_near
            if t_near > t0:
                t0 = t_near
            if t_far < t1:
                t1 = t_far
            if t0 > t1:
                return False
    return t0 <= t1


def check_houses_off_roads(map_data: RegionMapData) -> list[str]:
    """Ensure NO model house footprint overlaps any road segment."""
    violations: list[str] = []
    nodes = {n.id: n for n in map_data.roadNodes}
    model_buildings = [b for b in map_data.buildings if b.isModelHouse]
    for bldg in model_buildings:
        for edge in map_data.roadEdges:
            na = nodes[edge.fromNodeId]
            nb = nodes[edge.toNodeId]
            if segment_intersects_aabb_2d(
                na.x,
                na.z,
                nb.x,
                nb.z,
                bldg.minX,
                bldg.maxX,
                bldg.minZ,
                bldg.maxZ,
                pad=edge.widthMeters * 0.5,
            ):
                violations.append(f"Model house {bldg.id} overlaps road {edge.id}")
    return violations


def _point_on_any_road(px: float, pz: float, map_data: RegionMapData, nodes: dict) -> bool:
    for edge in map_data.roadEdges:
        na = nodes[edge.fromNodeId]
        nb = nodes[edge.toNodeId]
        tol = edge.widthMeters * 0.5 + 0.45
        if point_to_segment_distance_2d(px, pz, na.x, na.z, nb.x, nb.z) <= tol:
            return True
    return False


def _point_in_resident_zone(
    px: float, pz: float, resident_house: HouseItem, resident_bldg: BuildingBox
) -> bool:
    # 1. Inside resident's house interior or front door threshold
    door_pad = 0.45
    if (
        (resident_bldg.minX - door_pad) <= px <= (resident_bldg.maxX + door_pad)
        and (resident_bldg.minZ - door_pad) <= pz <= (resident_bldg.maxZ + door_pad)
    ):
        return True
    # 2. On resident's own driveway up to the road connection node
    tol = resident_house.drivewayWidthMeters * 0.5 + 0.45
    poly = resident_house.drivewayPolyline
    for p_a, p_b in zip(poly, poly[1:]):
        if point_to_segment_distance_2d(px, pz, p_a[0], p_a[2], p_b[0], p_b[2]) <= tol:
            return True
    return False


def validate_car_path(path3d: list[list[float]], map_data: RegionMapData) -> list[str]:
    violations: list[str] = []
    if len(path3d) < 2:
        return ["Autonomous car path must have at least 2 points"]
    nodes = {n.id: n for n in map_data.roadNodes}

    for i, (pa, pb) in enumerate(zip(path3d, path3d[1:])):
        # Sample along segment to verify it stays strictly on road segments (never cuts across off-road space)
        seg_len = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
        samples = max(2, int(math.ceil(seg_len / 3.0)) + 1)
        for s in range(samples):
            t = s / (samples - 1)
            sx = pa[0] + (pb[0] - pa[0]) * t
            sz = pa[2] + (pb[2] - pa[2]) * t
            if not _point_on_any_road(sx, sz, map_data, nodes):
                violations.append(
                    f"Car left road network at segment {i} ({sx:.1f}, {sz:.1f})"
                )
                break

        # Check against ALL buildings (OSM facilities + OSM buildings + ALL model houses)
        for bldg in map_data.buildings:
            if segment_intersects_aabb_2d(
                pa[0], pa[2], pb[0], pb[2], bldg.minX, bldg.maxX, bldg.minZ, bldg.maxZ, pad=0.05
            ):
                violations.append(f"Car collided with building {bldg.id} at segment {i}")
    return violations


def validate_home_robot_path(
    path3d: list[list[float]], resident_house: HouseItem, map_data: RegionMapData
) -> list[str]:
    violations: list[str] = []
    if not path3d:
        return ["Home robot path cannot be empty"]
    bldg_map = {b.id: b for b in map_data.buildings}
    resident_bldg = bldg_map[resident_house.buildingId]

    if len(path3d) == 1:
        p = path3d[0]
        if not _point_in_resident_zone(p[0], p[2], resident_house, resident_bldg):
            violations.append("Home robot stationary position is outside resident house/door/driveway")
        return violations

    for i, (pa, pb) in enumerate(zip(path3d, path3d[1:])):
        seg_len = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
        samples = max(2, int(math.ceil(seg_len / 1.0)) + 1)
        for s in range(samples):
            t = s / (samples - 1)
            sx = pa[0] + (pb[0] - pa[0]) * t
            sz = pa[2] + (pb[2] - pa[2]) * t
            if not _point_in_resident_zone(sx, sz, resident_house, resident_bldg):
                violations.append(
                    f"Home robot left resident interior/door/driveway at segment {i} ({sx:.1f}, {sz:.1f})"
                )
                break

        # Must NEVER pass through any OTHER building (including neighbor model houses & OSM buildings)
        for bldg in map_data.buildings:
            if bldg.id == resident_house.buildingId:
                continue
            if segment_intersects_aabb_2d(
                pa[0], pa[2], pb[0], pb[2], bldg.minX, bldg.maxX, bldg.minZ, bldg.maxZ, pad=0.05
            ):
                violations.append(f"Home robot passed through other building {bldg.id} at segment {i}")
    return violations


def validate_drone_path(path3d: list[list[float]], map_data: RegionMapData) -> list[str]:
    """Drone checks ONLY 3D building collision (road adherence is NOT required for drones)."""
    violations: list[str] = []
    if len(path3d) < 2:
        return ["Drone path must have at least 2 points"]
    for i, (pa, pb) in enumerate(zip(path3d, path3d[1:])):
        for bldg in map_data.buildings:
            if segment_intersects_aabb_3d(pa, pb, bldg, pad_xz=0.05, pad_y=0.05):
                violations.append(f"Drone passed through 3D building {bldg.id} at segment {i}")
    return violations


def validate_step_capabilities_and_paths(
    steps: list[SimulationStep],
    products_by_id: dict[str, ProductSpec],
    scene_year: int,
    resident_house: HouseItem,
    map_data: RegionMapData,
    allowed_medical_targets: set[str],
) -> tuple[bool, bool, list[str]]:
    cap_violations: list[str] = []
    traj_violations: list[str] = []

    for step in steps:
        if step.kind == "medical_contact":
            if step.actionId not in allowed_medical_targets:
                cap_violations.append(
                    f"Step {step.stepIndex}: unauthorized medical contact target '{step.actionId}'"
                )
            continue

        product = products_by_id.get(step.actorId)
        if product is None:
            cap_violations.append(f"Step {step.stepIndex}: unknown product '{step.actorId}'")
            continue
        if product.availability.availableFromYear > scene_year:
            cap_violations.append(
                f"Step {step.stepIndex}: product '{product.id}' not available in {scene_year}"
            )
        allowed_actions = {c.actionId for c in product.canDo}
        forbidden_codes = {c.code for c in product.cannotDo}
        if step.actionId in forbidden_codes or step.actionId not in allowed_actions:
            cap_violations.append(
                f"Step {step.stepIndex}: product '{product.id}' executed unlisted/forbidden action '{step.actionId}'"
            )

        if product.movementDomain == "road_network_only":
            traj_violations.extend(validate_car_path(step.path3d, map_data))
        elif product.movementDomain == "resident_home_and_driveway_only":
            traj_violations.extend(validate_home_robot_path(step.path3d, resident_house, map_data))
        elif product.movementDomain == "airspace_avoiding_buildings":
            traj_violations.extend(validate_drone_path(step.path3d, map_data))

    return (len(cap_violations) == 0), (len(traj_violations) == 0), (cap_violations + traj_violations)
