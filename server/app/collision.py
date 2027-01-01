"""Server-only geometry, road-adherence, farmland-containment, home-robot zone, and 2D/3D building collision checks."""

from __future__ import annotations

import math
from collections import defaultdict
from .schemas import BuildingBox, FarmlandPlot, HouseItem, ProductSpec, RegionMapData, SimulationStep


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


def point_in_polygon_2d(px: float, pz: float, poly3d: list[list[float]]) -> bool:
    inside = False
    n = len(poly3d)
    if n < 3:
        return False
    for i in range(n):
        x1, z1 = poly3d[i][0], poly3d[i][2]
        x2, z2 = poly3d[(i + 1) % n][0], poly3d[(i + 1) % n][2]
        if ((z1 > pz) != (z2 > pz)) and (px < (x2 - x1) * (pz - z1) / (z2 - z1 + 1e-12) + x1):
            inside = not inside
    return inside


def point_in_farmland(px: float, pz: float, plot: FarmlandPlot, tol: float = 0.05) -> bool:
    if not (
        (plot.minX - tol) <= px <= (plot.maxX + tol)
        and (plot.minZ - tol) <= pz <= (plot.maxZ + tol)
    ):
        return False
    if plot.polygon and len(plot.polygon) >= 3:
        if point_in_polygon_2d(px, pz, plot.polygon):
            return True
        # Allow boundary tolerance along polygon edges
        n = len(plot.polygon)
        for i in range(n):
            a = plot.polygon[i]
            b = plot.polygon[(i + 1) % n]
            if point_to_segment_distance_2d(px, pz, a[0], a[2], b[0], b[2]) <= tol:
                return True
        return False
    return True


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
    """Ensure NO model house footprint (including all ~300 houses) overlaps any road segment."""
    violations: list[str] = []
    nodes = {n.id: n for n in map_data.roadNodes}
    cell_size = 64.0
    road_grid: dict[tuple[int, int], list] = defaultdict(list)
    for edge in map_data.roadEdges:
        na = nodes[edge.fromNodeId]
        nb = nodes[edge.toNodeId]
        gx0 = int(math.floor((min(na.x, nb.x) - 8.0) / cell_size))
        gx1 = int(math.floor((max(na.x, nb.x) + 8.0) / cell_size))
        gz0 = int(math.floor((min(na.z, nb.z) - 8.0) / cell_size))
        gz1 = int(math.floor((max(na.z, nb.z) + 8.0) / cell_size))
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                road_grid[(gx, gz)].append(edge)

    model_buildings = [b for b in map_data.buildings if b.isModelHouse]
    for bldg in model_buildings:
        gx0 = int(math.floor((bldg.minX - 8.0) / cell_size))
        gx1 = int(math.floor((bldg.maxX + 8.0) / cell_size))
        gz0 = int(math.floor((bldg.minZ - 8.0) / cell_size))
        gz1 = int(math.floor((bldg.maxZ + 8.0) / cell_size))
        seen_edges: set[str] = set()
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                for edge in road_grid.get((gx, gz), ()):
                    if edge.id in seen_edges:
                        continue
                    seen_edges.add(edge.id)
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


def _build_road_grid(map_data: RegionMapData, nodes: dict, cell_size: float = 64.0) -> dict[tuple[int, int], list]:
    road_grid: dict[tuple[int, int], list] = defaultdict(list)
    for edge in map_data.roadEdges:
        na = nodes[edge.fromNodeId]
        nb = nodes[edge.toNodeId]
        gx0 = int(math.floor((min(na.x, nb.x) - 10.0) / cell_size))
        gx1 = int(math.floor((max(na.x, nb.x) + 10.0) / cell_size))
        gz0 = int(math.floor((min(na.z, nb.z) - 10.0) / cell_size))
        gz1 = int(math.floor((max(na.z, nb.z) + 10.0) / cell_size))
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                road_grid[(gx, gz)].append(edge)
    return road_grid


def _build_bldg_grid(buildings: list[BuildingBox], cell_size: float = 64.0) -> dict[tuple[int, int], list[BuildingBox]]:
    bldg_grid: dict[tuple[int, int], list[BuildingBox]] = defaultdict(list)
    for bldg in buildings:
        gx0 = int(math.floor((bldg.minX - 2.0) / cell_size))
        gx1 = int(math.floor((bldg.maxX + 2.0) / cell_size))
        gz0 = int(math.floor((bldg.minZ - 2.0) / cell_size))
        gz1 = int(math.floor((bldg.maxZ + 2.0) / cell_size))
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                bldg_grid[(gx, gz)].append(bldg)
    return bldg_grid


def _point_on_any_road(
    px: float,
    pz: float,
    nodes: dict,
    road_grid: dict[tuple[int, int], list],
    cell_size: float = 64.0,
) -> bool:
    gx = int(math.floor(px / cell_size))
    gz = int(math.floor(pz / cell_size))
    for edge in road_grid.get((gx, gz), ()):
        na = nodes[edge.fromNodeId]
        nb = nodes[edge.toNodeId]
        tol = edge.widthMeters * 0.5 + 0.45
        if point_to_segment_distance_2d(px, pz, na.x, na.z, nb.x, nb.z) <= tol:
            return True
    return False


def _point_in_resident_zone(
    px: float, pz: float, resident_house: HouseItem, resident_bldg: BuildingBox
) -> bool:
    door_pad = 0.45
    if (
        (resident_bldg.minX - door_pad) <= px <= (resident_bldg.maxX + door_pad)
        and (resident_bldg.minZ - door_pad) <= pz <= (resident_bldg.maxZ + door_pad)
    ):
        return True
    tol = resident_house.drivewayWidthMeters * 0.5 + 0.45
    poly = resident_house.drivewayPolyline
    for p_a, p_b in zip(poly, poly[1:]):
        if point_to_segment_distance_2d(px, pz, p_a[0], p_a[2], p_b[0], p_b[2]) <= tol:
            return True
    return False


def validate_car_path(path3d: list[list[float]], map_data: RegionMapData) -> list[str]:
    violations: list[str] = []
    if len(path3d) < 2:
        return ["Road vehicle path must have at least 2 points"]
    nodes = {n.id: n for n in map_data.roadNodes}
    cell_size = 64.0
    road_grid = _build_road_grid(map_data, nodes, cell_size)
    bldg_grid = _build_bldg_grid(map_data.buildings, cell_size)

    for i, (pa, pb) in enumerate(zip(path3d, path3d[1:])):
        seg_len = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
        samples = max(2, int(math.ceil(seg_len / 3.0)) + 1)
        for s in range(samples):
            t = s / (samples - 1)
            sx = pa[0] + (pb[0] - pa[0]) * t
            sz = pa[2] + (pb[2] - pa[2]) * t
            if not _point_on_any_road(sx, sz, nodes, road_grid, cell_size):
                violations.append(
                    f"Car left road network at segment {i} ({sx:.1f}, {sz:.1f})"
                )
                break

        gx0 = int(math.floor(min(pa[0], pb[0]) / cell_size))
        gx1 = int(math.floor(max(pa[0], pb[0]) / cell_size))
        gz0 = int(math.floor(min(pa[2], pb[2]) / cell_size))
        gz1 = int(math.floor(max(pa[2], pb[2]) / cell_size))
        seen_b: set[str] = set()
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                for bldg in bldg_grid.get((gx, gz), ()):
                    if bldg.id in seen_b:
                        continue
                    seen_b.add(bldg.id)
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


def validate_farm_machine_path(
    path3d: list[list[float]], farmlands: list[FarmlandPlot]
) -> list[str]:
    """Autonomous farm machine MUST remain strictly inside a single farmland polygon at all times."""
    if not path3d:
        return ["Autonomous farm machine path cannot be empty"]
    if not farmlands:
        return ["Map contains no farmland plots for autonomous farm machine"]

    p0 = path3d[0]
    active_plot = next((f for f in farmlands if point_in_farmland(p0[0], p0[2], f)), None)
    if active_plot is None:
        return [
            f"Autonomous farm machine started outside farmland at ({p0[0]:.1f}, {p0[2]:.1f})"
        ]

    if len(path3d) == 1:
        return []

    violations: list[str] = []
    for i, (pa, pb) in enumerate(zip(path3d, path3d[1:])):
        seg_len = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
        samples = max(2, int(math.ceil(seg_len / 1.0)) + 1)
        for s in range(samples):
            t = s / (samples - 1)
            sx = pa[0] + (pb[0] - pa[0]) * t
            sz = pa[2] + (pb[2] - pa[2]) * t
            if not point_in_farmland(sx, sz, active_plot):
                violations.append(
                    f"Autonomous farm machine left farmland {active_plot.id} at segment {i} ({sx:.1f}, {sz:.1f})"
                )
                break
    return violations


def validate_resident_walk_path(
    path3d: list[list[float]], resident_house: HouseItem, map_data: RegionMapData
) -> list[str]:
    """Ensure the walking resident never passes through any other building."""
    violations: list[str] = []
    if len(path3d) < 2:
        return []
    for i, (pa, pb) in enumerate(zip(path3d, path3d[1:])):
        for bldg in map_data.buildings:
            if bldg.id == resident_house.buildingId:
                continue
            if segment_intersects_aabb_2d(
                pa[0], pa[2], pb[0], pb[2], bldg.minX, bldg.maxX, bldg.minZ, bldg.maxZ, pad=0.05
            ):
                violations.append(
                    f"Resident walking path passed through building {bldg.id} at segment {i}"
                )
    return violations


def validate_step_capabilities_and_paths(
    steps: list[SimulationStep],
    products_by_id: dict[str, ProductSpec],
    scene_year: int,
    resident_house: HouseItem,
    map_data: RegionMapData,
    allowed_medical_targets: set[str],
) -> tuple[bool, bool, bool, bool, list[str]]:
    cap_violations: list[str] = []
    traj_violations: list[str] = []
    world_prod_violations: list[str] = []
    farmland_violations: list[str] = []

    for step in steps:
        if step.kind == "medical_contact":
            if step.actionId not in allowed_medical_targets:
                cap_violations.append(
                    f"Step {step.stepIndex}: unauthorized medical contact target '{step.actionId}'"
                )
            continue

        if step.kind == "hospital_handover":
            continue

        if step.kind == "ambulance_dispatch":
            traj_violations.extend(validate_car_path(step.path3d, map_data))
            continue

        if step.kind == "resident_action":
            traj_violations.extend(validate_resident_walk_path(step.path3d, resident_house, map_data))
            continue

        product = products_by_id.get(step.actorId)
        if product is None:
            msg = f"Step {step.stepIndex}: product '{step.actorId}' is not present in world data"
            world_prod_violations.append(msg)
            cap_violations.append(msg)
            continue
        if product.availability.availableFromYear > scene_year:
            msg = f"Step {step.stepIndex}: product '{product.id}' not available in {scene_year}"
            world_prod_violations.append(msg)
            cap_violations.append(msg)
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
        elif product.movementDomain == "farmland_only":
            f_viols = validate_farm_machine_path(step.path3d, map_data.farmlands)
            farmland_violations.extend(f_viols)
            traj_violations.extend(f_viols)

    all_v = cap_violations + traj_violations
    return (
        len(cap_violations) == 0,
        len(traj_violations) == 0,
        len(world_prod_violations) == 0,
        len(farmland_violations) == 0,
        all_v,
    )
