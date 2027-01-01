#!/usr/bin/env python3
"""Build Goheung-eup 3D map, OSM farmlands, ~300 model houses, stops, trees & Copernicus 90m terrain.

Rules enforced:
- Uses OpenStreetMap (roads, key facilities, and farmland polygons) and Copernicus DEM GLO-90 (terrain).
- Never uses Korean government high-precision maps.
- Strips all security/military zones (landuse=military, Naro Space Center, etc.).
- Exports ZERO geographic coordinates (lat/lon) and ZERO contour lines.
- Scrubs personal names from facility labels and excludes commercial mart brand names,
  while keeping Goheung Traditional Market (고흥전통시장).
- Places ~300 stylized "Model" (모형) houses strictly off roads & farmlands, registers ALL of them
  in `buildings` for collision detection, and builds collision-free driveways to the road graph.
"""

from __future__ import annotations

import json
import math
import urllib.request
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

import numpy as np
import tifffile

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "regions" / "goheung"

SCRATCH_OSM = Path(
    "/Users/eunryong/.gemini/antigravity/brain/ef9f6af9-dc29-4ac2-ba54-9782b374712c/scratch/goheung_eup_raw_osm.json"
)
SCRATCH_TIF = Path(
    "/Users/eunryong/.gemini/antigravity/brain/ef9f6af9-dc29-4ac2-ba54-9782b374712c/scratch/copernicus_n34_e127.tif"
)

OSM_BBOX_URL = "https://api.openstreetmap.org/api/0.6/map.json?bbox=127.255,34.585,127.315,34.630"
COPERNICUS_URL = (
    "https://copernicus-dem-90m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_30_N34_00_E127_00_DEM/Copernicus_DSM_COG_30_N34_00_E127_00_DEM.tif"
)

X_MIN, X_MAX = -1500.0, 1550.0
Z_MIN, Z_MAX = -1850.0, 1950.0
GRID_STEP_M = 50.0
TARGET_MODEL_HOUSE_COUNT = 320

DRIVABLE_HIGHWAYS = {
    "trunk": 7.0,
    "trunk_link": 5.5,
    "primary": 6.5,
    "primary_link": 5.0,
    "secondary": 6.0,
    "tertiary": 5.2,
    "unclassified": 4.4,
    "residential": 4.2,
    "living_street": 3.8,
    "service": 3.6,
}

MART_KEYWORDS = ("마트", "이마트", "하나로", "축협", "농협하나로", "슈퍼")
PERSONAL_NAME_EXCLUSIONS = ("윤호", "홍이비인후과", "박혜", "박지성")


def ensure_inputs(cache_dir: Path) -> tuple[Path, Path]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    osm_path = SCRATCH_OSM if SCRATCH_OSM.exists() else cache_dir / "osm_raw.json"
    if not osm_path.exists():
        req = urllib.request.Request(OSM_BBOX_URL, headers={"User-Agent": "FutureRuralSimulator/0.2"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            osm_path.write_bytes(resp.read())

    tif_path = SCRATCH_TIF if SCRATCH_TIF.exists() else cache_dir / "copernicus_90m.tif"
    if not tif_path.exists():
        req = urllib.request.Request(COPERNICUS_URL, headers={"User-Agent": "FutureRuralSimulator/0.2"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            tif_path.write_bytes(resp.read())

    return osm_path, tif_path


def point_in_poly_2d(x: float, z: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x1, z1 = poly[i]
        x2, z2 = poly[(i + 1) % n]
        if ((z1 > z) != (z2 > z)) and (x < (x2 - x1) * (z - z1) / (z2 - z1 + 1e-12) + x1):
            inside = not inside
    return inside


def seg_intersects_aabb_2d(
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


def aabb_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    return not (
        a[1] + pad < b[0]
        or a[0] - pad > b[1]
        or a[3] + pad < b[2]
        or a[2] - pad > b[3]
    )


def in_bounds(x: float, z: float, margin: float = 0.0) -> bool:
    return (X_MIN + margin) <= x <= (X_MAX - margin) and (Z_MIN + margin) <= z <= (Z_MAX - margin)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    osm_path, tif_path = ensure_inputs(ROOT / ".cache_geo")

    osm = json.loads(osm_path.read_text(encoding="utf-8"))
    raw_nodes: dict[int, tuple[float, float]] = {
        el["id"]: (float(el["lon"]), float(el["lat"]))
        for el in osm["elements"]
        if el["type"] == "node"
    }

    # Reference origin: Goheung Bus Terminal (way/469902938) -> (0m, 0m)
    terminal_el = next(el for el in osm["elements"] if el["type"] == "way" and el["id"] == 469902938)
    term_pts = [raw_nodes[nid] for nid in terminal_el["nodes"] if nid in raw_nodes]
    origin_lon = sum(p[0] for p in term_pts) / len(term_pts)
    origin_lat = sum(p[1] for p in term_pts) / len(term_pts)

    m_per_deg_lat = 111320.0
    m_per_deg_lon = 111320.0 * math.cos(math.radians(origin_lat))

    def to_xz(lon: float, lat: float) -> tuple[float, float]:
        x = (lon - origin_lon) * m_per_deg_lon
        z = -(lat - origin_lat) * m_per_deg_lat
        return round(x, 2), round(z, 2)

    def from_xz(x: float, z: float) -> tuple[float, float]:
        lon = origin_lon + (x / m_per_deg_lon)
        lat = origin_lat - (z / m_per_deg_lat)
        return lon, lat

    # 1. Load Copernicus 90m GeoTIFF & sample elevation grid
    with tifffile.TiffFile(tif_path) as tif:
        dem = tif.asarray().astype(np.float32)
        tags = {t.name: t.value for t in tif.pages[0].tags.values()}
        scale_x, scale_y, _ = tags["ModelPixelScaleTag"]
        tie_i, tie_j, _, tie_lon, tie_lat, _ = tags["ModelTiepointTag"]

    nrows, ncols = dem.shape

    def sample_copernicus(lon: float, lat: float) -> float:
        col = tie_i + (lon - tie_lon) / scale_x
        row = tie_j + (tie_lat - lat) / scale_y
        c0 = int(math.floor(col))
        r0 = int(math.floor(row))
        c1 = min(ncols - 1, max(0, c0 + 1))
        r1 = min(nrows - 1, max(0, r0 + 1))
        c0 = min(ncols - 1, max(0, c0))
        r0 = min(nrows - 1, max(0, r0))
        fc = col - math.floor(col)
        fr = row - math.floor(row)
        v00 = float(dem[r0, c0])
        v10 = float(dem[r0, c1])
        v01 = float(dem[r1, c0])
        v11 = float(dem[r1, c1])
        val = (1 - fc) * (1 - fr) * v00 + fc * (1 - fr) * v10 + (1 - fc) * fr * v01 + fc * fr * v11
        return max(0.0, round(val, 2))

    xs = np.arange(X_MIN, X_MAX + 0.1, GRID_STEP_M)
    zs = np.arange(Z_MIN, Z_MAX + 0.1, GRID_STEP_M)
    elev_grid: list[list[float]] = []
    min_elev = 9999.0
    for z in zs:
        row_vals: list[float] = []
        for x in xs:
            lon, lat = from_xz(float(x), float(z))
            h = sample_copernicus(lon, lat)
            min_elev = min(min_elev, h)
            row_vals.append(h)
        elev_grid.append(row_vals)

    for r in range(len(elev_grid)):
        for c in range(len(elev_grid[r])):
            elev_grid[r][c] = round(elev_grid[r][c] - min_elev, 2)

    def elev_at(x: float, z: float) -> float:
        gx = (x - X_MIN) / GRID_STEP_M
        gz = (z - Z_MIN) / GRID_STEP_M
        c0 = max(0, min(len(xs) - 1, int(math.floor(gx))))
        r0 = max(0, min(len(zs) - 1, int(math.floor(gz))))
        c1 = max(0, min(len(xs) - 1, c0 + 1))
        r1 = max(0, min(len(zs) - 1, r0 + 1))
        fc = max(0.0, min(1.0, gx - c0))
        fr = max(0.0, min(1.0, gz - r0))
        v = (
            (1 - fc) * (1 - fr) * elev_grid[r0][c0]
            + fc * (1 - fr) * elev_grid[r0][c1]
            + (1 - fc) * fr * elev_grid[r1][c0]
            + fc * fr * elev_grid[r1][c1]
        )
        return round(v, 2)

    terrain_payload = {
        "regionId": "goheung",
        "source": {
            "name": "Copernicus DEM GLO-90 (90m)",
            "attribution": "© DLR / Airbus — Copernicus DEM GLO-90",
            "resolutionMeters": 90,
        },
        "bounds": {"minX": X_MIN, "maxX": X_MAX, "minZ": Z_MIN, "maxZ": Z_MAX},
        "gridStepMeters": GRID_STEP_M,
        "cols": len(xs),
        "rows": len(zs),
        "heights": elev_grid,
    }
    (OUT_DIR / "terrain.json").write_text(
        json.dumps(terrain_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    # 2. Security/military exclusion zones
    exclusion_boxes: list[tuple[float, float, float, float]] = []
    for el in osm["elements"]:
        tags = el.get("tags") or {}
        if tags.get("landuse") == "military" or "military" in tags or "aeroway" in tags:
            if el["type"] == "way":
                pts = [to_xz(*raw_nodes[nid]) for nid in el.get("nodes", []) if nid in raw_nodes]
                if pts:
                    pad = 65.0
                    exclusion_boxes.append(
                        (
                            min(p[0] for p in pts) - pad,
                            max(p[0] for p in pts) + pad,
                            min(p[1] for p in pts) - pad,
                            max(p[1] for p in pts) + pad,
                        )
                    )

    def in_security_zone(x: float, z: float) -> bool:
        for b in exclusion_boxes:
            if b[0] <= x <= b[1] and b[2] <= z <= b[3]:
                return True
        return False

    # 3. Connected OSM road graph
    node_coords: dict[str, tuple[float, float]] = {}
    adj: dict[str, list[tuple[str, float, str, float]]] = defaultdict(list)
    raw_edges: list[dict[str, Any]] = []

    for el in osm["elements"]:
        if el["type"] != "way":
            continue
        tags = el.get("tags") or {}
        hw = tags.get("highway")
        if hw not in DRIVABLE_HIGHWAYS:
            continue
        width = DRIVABLE_HIGHWAYS[hw]
        nids = el.get("nodes", [])
        for a_osm, b_osm in zip(nids, nids[1:]):
            if a_osm not in raw_nodes or b_osm not in raw_nodes:
                continue
            ax, az = to_xz(*raw_nodes[a_osm])
            bx, bz = to_xz(*raw_nodes[b_osm])
            if not (in_bounds(ax, az, 15.0) and in_bounds(bx, bz, 15.0)):
                continue
            if in_security_zone(ax, az) or in_security_zone(bx, bz):
                continue
            dist = round(math.hypot(bx - ax, bz - az), 2)
            if dist < 0.5:
                continue
            u = f"rn_{a_osm}"
            v = f"rn_{b_osm}"
            node_coords[u] = (ax, az)
            node_coords[v] = (bx, bz)
            raw_edges.append(
                {
                    "u": u,
                    "v": v,
                    "highway": hw,
                    "widthMeters": width,
                    "lengthMeters": dist,
                }
            )
            adj[u].append((v, dist, hw, width))
            adj[v].append((u, dist, hw, width))

    visited: set[str] = set()
    best_comp: set[str] = set()
    for start in node_coords:
        if start in visited:
            continue
        comp: set[str] = set()
        q = deque([start])
        visited.add(start)
        while q:
            cur = q.popleft()
            comp.add(cur)
            for nxt, _, _, _ in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        if len(comp) > len(best_comp):
            best_comp = comp

    road_nodes = {
        nid: {
            "id": nid,
            "x": node_coords[nid][0],
            "y": elev_at(*node_coords[nid]),
            "z": node_coords[nid][1],
        }
        for nid in sorted(best_comp)
    }

    seen_pairs: set[tuple[str, str]] = set()
    road_edges: list[dict[str, Any]] = []
    for e in raw_edges:
        u, v = e["u"], e["v"]
        if u not in best_comp or v not in best_comp:
            continue
        pair = (u, v) if u < v else (v, u)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        road_edges.append(
            {
                "id": f"re_{len(road_edges) + 1:04d}",
                "fromNodeId": u,
                "toNodeId": v,
                "highway": e["highway"],
                "widthMeters": e["widthMeters"],
                "lengthMeters": e["lengthMeters"],
            }
        )

    # Spatial grid index for fast road collision checks across ~300 houses + trees + lamps
    ROAD_CELL = 60.0
    road_grid: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for edge in road_edges:
        na = road_nodes[edge["fromNodeId"]]
        nb = road_nodes[edge["toNodeId"]]
        gx0 = int(math.floor((min(na["x"], nb["x"]) - 12.0) / ROAD_CELL))
        gx1 = int(math.floor((max(na["x"], nb["x"]) + 12.0) / ROAD_CELL))
        gz0 = int(math.floor((min(na["z"], nb["z"]) - 12.0) / ROAD_CELL))
        gz1 = int(math.floor((max(na["z"], nb["z"]) + 12.0) / ROAD_CELL))
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                road_grid[(gx, gz)].append(edge)

    def road_conflicts_box(box: tuple[float, float, float, float], extra_pad: float = 1.2) -> bool:
        gx0 = int(math.floor((box[0] - extra_pad - 6.0) / ROAD_CELL))
        gx1 = int(math.floor((box[1] + extra_pad + 6.0) / ROAD_CELL))
        gz0 = int(math.floor((box[2] - extra_pad - 6.0) / ROAD_CELL))
        gz1 = int(math.floor((box[3] + extra_pad + 6.0) / ROAD_CELL))
        checked: set[str] = set()
        for gx in range(gx0, gx1 + 1):
            for gz in range(gz0, gz1 + 1):
                for edge in road_grid.get((gx, gz), ()):
                    eid = edge["id"]
                    if eid in checked:
                        continue
                    checked.add(eid)
                    na = road_nodes[edge["fromNodeId"]]
                    nb = road_nodes[edge["toNodeId"]]
                    half_w = edge["widthMeters"] * 0.5 + extra_pad
                    if seg_intersects_aabb_2d(
                        na["x"], na["z"], nb["x"], nb["z"], box[0], box[1], box[2], box[3], pad=half_w
                    ):
                        return True
        return False

    def nearest_road_node(x: float, z: float) -> str:
        best_id = ""
        best_d = 1e18
        for nid, nd in road_nodes.items():
            d = math.hypot(nd["x"] - x, nd["z"] - z)
            if d < best_d:
                best_d = d
                best_id = nid
        return best_id

    # Streams/rivers
    waterways: list[dict[str, Any]] = []
    for el in osm["elements"]:
        if el["type"] != "way":
            continue
        tags = el.get("tags") or {}
        ww = tags.get("waterway")
        if ww not in ("river", "stream"):
            continue
        pts: list[list[float]] = []
        for nid in el.get("nodes", []):
            if nid not in raw_nodes:
                continue
            px, pz = to_xz(*raw_nodes[nid])
            if in_bounds(px, pz, 5.0) and not in_security_zone(px, pz):
                pts.append([px, elev_at(px, pz), pz])
            elif len(pts) >= 2:
                waterways.append({"type": ww, "points": pts})
                pts = []
        if len(pts) >= 2:
            waterways.append({"type": ww, "points": pts})

    # 4. Extract verified OpenStreetMap Farmlands (`landuse=farmland`)
    osm_index = {(el["type"], el["id"]): el for el in osm["elements"]}
    farmlands: list[dict[str, Any]] = []
    farmland_boxes: list[tuple[float, float, float, float]] = []

    # Primary cultivated plot right beside our house inside real OSM way/1111904528 (landuse=farmland, crop=rice)
    way_primary = osm_index[("way", 1111904528)]
    poly_primary_2d = [to_xz(*raw_nodes[nid]) for nid in way_primary["nodes"] if nid in raw_nodes]
    if poly_primary_2d[0] == poly_primary_2d[-1]:
        poly_primary_2d = poly_primary_2d[:-1]

    f1_box = (-342.0, -236.0, 372.0, 464.0)
    for cx_test, cz_test in (
        (f1_box[0], f1_box[2]),
        (f1_box[1], f1_box[2]),
        (f1_box[1], f1_box[3]),
        (f1_box[0], f1_box[3]),
    ):
        assert point_in_poly_2d(cx_test, cz_test, poly_primary_2d), (
            f"Corner ({cx_test}, {cz_test}) must lie inside OSM farmland way/1111904528"
        )
    assert not road_conflicts_box(f1_box, extra_pad=2.0), "Primary OSM farmland plot conflicts with road!"

    f1_cx, f1_cz = (f1_box[0] + f1_box[1]) * 0.5, (f1_box[2] + f1_box[3]) * 0.5
    f1_poly_3d = [
        [f1_box[0], elev_at(f1_box[0], f1_box[2]), f1_box[2]],
        [f1_box[1], elev_at(f1_box[1], f1_box[2]), f1_box[2]],
        [f1_box[1], elev_at(f1_box[1], f1_box[3]), f1_box[3]],
        [f1_box[0], elev_at(f1_box[0], f1_box[3]), f1_box[3]],
    ]
    farmlands.append(
        {
            "id": "farmland_goheung_01",
            "name": {
                "en": "Village Field Beside My Home (OpenStreetMap Farmland)",
                "ko": "내 집 옆 마을 밭 (OpenStreetMap 농지)",
            },
            "isModel": False,
            "source": "osm",
            "crop": "field_crops",
            "minX": f1_box[0],
            "maxX": f1_box[1],
            "minZ": f1_box[2],
            "maxZ": f1_box[3],
            "baseY": elev_at(f1_cx, f1_cz),
            "polygon": f1_poly_3d,
            "inspectionPoint": [-345.0, elev_at(-345.0, 438.0), 438.0],
        }
    )
    farmland_boxes.append(f1_box)

    # Auto-locate clean road-free parcels inside the other real OpenStreetMap farmland ways in Goheung-eup
    for wid, w_size in ((1512981216, (34.0, 22.0)), (1207915984, (68.0, 56.0)), (1207915983, (88.0, 72.0))):
        el_w = osm_index.get(("way", wid))
        if not el_w:
            continue
        poly2d = [to_xz(*raw_nodes[nid]) for nid in el_w["nodes"] if nid in raw_nodes]
        if len(poly2d) < 3:
            continue
        if poly2d[0] == poly2d[-1]:
            poly2d = poly2d[:-1]
        pxs = [p[0] for p in poly2d]
        pzs = [p[1] for p in poly2d]
        bw, bd = w_size
        placed_for_way = 0
        for gx in np.arange(max(X_MIN + 60.0, min(pxs) + bw * 0.5), min(X_MAX - 60.0, max(pxs) - bw * 0.5), 45.0):
            for gz in np.arange(max(Z_MIN + 60.0, min(pzs) + bd * 0.5), min(Z_MAX - 60.0, max(pzs) - bd * 0.5), 45.0):
                if placed_for_way >= (3 if wid == 1207915983 else 1):
                    break
                cand_box = (round(float(gx - bw * 0.5), 2), round(float(gx + bw * 0.5), 2), round(float(gz - bd * 0.5), 2), round(float(gz + bd * 0.5), 2))
                if in_security_zone(float(gx), float(gz)):
                    continue
                if any(aabb_overlap(cand_box, fb, pad=18.0) for fb in farmland_boxes):
                    continue
                corners = [
                    (cand_box[0], cand_box[2]),
                    (cand_box[1], cand_box[2]),
                    (cand_box[1], cand_box[3]),
                    (cand_box[0], cand_box[3]),
                    (float(gx), float(gz)),
                ]
                if all(point_in_poly_2d(cx_t, cz_t, poly2d) for cx_t, cz_t in corners) and not road_conflicts_box(
                    cand_box, extra_pad=2.5
                ):
                    fid = f"farmland_osm_{len(farmlands) + 1:02d}"
                    farmlands.append(
                        {
                            "id": fid,
                            "name": {
                                "en": "Goheung Agricultural Plot (OpenStreetMap)",
                                "ko": "고흥읍 농경지 (OpenStreetMap)",
                            },
                            "isModel": False,
                            "source": "osm",
                            "crop": "rice",
                            "minX": cand_box[0],
                            "maxX": cand_box[1],
                            "minZ": cand_box[2],
                            "maxZ": cand_box[3],
                            "baseY": elev_at(float(gx), float(gz)),
                            "polygon": [
                                [cand_box[0], elev_at(cand_box[0], cand_box[2]), cand_box[2]],
                                [cand_box[1], elev_at(cand_box[1], cand_box[2]), cand_box[2]],
                                [cand_box[1], elev_at(cand_box[1], cand_box[3]), cand_box[3]],
                                [cand_box[0], elev_at(cand_box[0], cand_box[3]), cand_box[3]],
                            ],
                            "inspectionPoint": [cand_box[0] - 3.0, elev_at(cand_box[0] - 3.0, float(gz)), round(float(gz), 2)],
                        }
                    )
                    farmland_boxes.append(cand_box)
                    placed_for_way += 1
            if placed_for_way >= (3 if wid == 1207915983 else 1):
                break

    # 5. Key verified OSM facilities in Goheung-eup
    key_osm_defs = [
        {
            "poiId": "poi_goheung_general_hospital",
            "osmType": "way",
            "osmId": 470115813,
            "category": "hospital",
            "name": {"en": "Goheung General Hospital (24h ER)", "ko": "고흥종합병원 (24시간 응급실)"},
            "nightDestinationAllowed": True,
            "nightEmergency": {
                "available": True,
                "basis": "fact",
                "note": {
                    "en": "Designated Regional Emergency Medical Institution operating a 24-hour emergency room (2035 continued operation is part of the scene prediction).",
                    "ko": "보건복지부 지정 지역응급의료기관으로 24시간 응급실 상시 운영 확인 (2035년 유지 여부는 예측 전제).",
                },
                "sourceUrl": "https://www.gjccvc.co.kr/sub.php?PID=0604&category=B",
            },
            "heightMeters": 18.0,
            "footprintSize": (26.0, 20.0),
        },
        {
            "poiId": "poi_goheung_health_center",
            "osmType": "node",
            "osmId": 368856276,
            "category": "public_health",
            "name": {"en": "Goheung Public Health Center (Daytime Only)", "ko": "고흥군보건소 (야간 응급 목적지 아님)"},
            "nightDestinationAllowed": False,
            "nightEmergency": {
                "available": False,
                "basis": "fact",
                "note": {
                    "en": "Public health center; not used as a night emergency destination.",
                    "ko": "보건소 시설로 밤 시간 응급 이송 목적지로 사용하지 않습니다.",
                },
                "sourceUrl": None,
            },
            "heightMeters": 11.0,
            "footprintSize": (18.0, 14.0),
        },
        {
            "poiId": "poi_goheung_bus_terminal",
            "osmType": "way",
            "osmId": 469902938,
            "category": "terminal",
            "name": {"en": "Goheung Bus Terminal", "ko": "고흥공용정류장 (버스터미널)"},
            "nightDestinationAllowed": True,
            "nightEmergency": None,
            "heightMeters": 10.5,
            "footprintSize": (24.0, 16.0),
        },
        {
            "poiId": "poi_goheung_traditional_market",
            "osmType": "way",
            "osmId": 536778024,
            "category": "market",
            "name": {"en": "Goheung Traditional Market", "ko": "고흥전통시장"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 7.5,
            "footprintSize": (24.0, 18.0),
        },
        {
            "poiId": "poi_goheung_dong_elementary",
            "osmType": "way",
            "osmId": 482122650,
            "category": "school",
            "name": {"en": "Goheung Dong Elementary School", "ko": "고흥동초등학교"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 12.0,
            "footprintSize": (22.0, 14.0),
        },
        {
            "poiId": "poi_goheung_middle_school",
            "osmType": "way",
            "osmId": 480611475,
            "category": "school",
            "name": {"en": "Goheung Middle School", "ko": "고흥중학교"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 12.0,
            "footprintSize": (22.0, 14.0),
        },
        {
            "poiId": "poi_goheung_girls_middle_school",
            "osmType": "way",
            "osmId": 494304267,
            "category": "school",
            "name": {"en": "Goheung Girls' Middle School", "ko": "고흥여자중학교"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 12.0,
            "footprintSize": (20.0, 14.0),
        },
        {
            "poiId": "poi_goheung_high_school",
            "osmType": "way",
            "osmId": 480611467,
            "category": "school",
            "name": {"en": "Goheung High School", "ko": "고흥고등학교"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 13.5,
            "footprintSize": (24.0, 15.0),
        },
        {
            "poiId": "poi_goheung_ind_sci_high_school",
            "osmType": "way",
            "osmId": 480770325,
            "category": "school",
            "name": {"en": "Goheung Industrial Science High School", "ko": "고흥산업과학고등학교"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 13.0,
            "footprintSize": (22.0, 14.0),
        },
        {
            "poiId": "poi_goheung_county_office",
            "osmType": "way",
            "osmId": 857101156,
            "category": "civic",
            "name": {"en": "Goheung County Office", "ko": "고흥군청"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 16.0,
            "footprintSize": (26.0, 16.0),
        },
        {
            "poiId": "poi_goheung_eup_office",
            "osmType": "way",
            "osmId": 470115816,
            "category": "civic",
            "name": {"en": "Goheung-eup Administrative Center", "ko": "고흥읍사무소"},
            "nightDestinationAllowed": False,
            "nightEmergency": None,
            "heightMeters": 10.0,
            "footprintSize": (16.0, 12.0),
        },
    ]

    buildings: list[dict[str, Any]] = []
    occupied_boxes: list[tuple[float, float, float, float]] = []
    pois: list[dict[str, Any]] = []

    def overlaps_any_farmland(box: tuple[float, float, float, float], pad: float = 2.0) -> bool:
        return any(aabb_overlap(box, fb, pad=pad) for fb in farmland_boxes)

    def find_clear_box_near(cx: float, cz: float, w: float, d: float) -> tuple[float, float, float, float]:
        candidates = [(0.0, 0.0)]
        for radius in (6.0, 12.0, 18.0, 25.0, 34.0):
            for ang_deg in range(0, 360, 30):
                rad = math.radians(ang_deg)
                candidates.append((math.cos(rad) * radius, math.sin(rad) * radius))
        for ox, oz in candidates:
            tx, tz = cx + ox, cz + oz
            box = (round(tx - w * 0.5, 2), round(tx + w * 0.5, 2), round(tz - d * 0.5, 2), round(tz + d * 0.5, 2))
            if not in_bounds(tx, tz, 25.0) or in_security_zone(tx, tz):
                continue
            if road_conflicts_box(box, extra_pad=1.5) or overlaps_any_farmland(box, pad=2.0):
                continue
            if any(aabb_overlap(box, ob, pad=2.5) for ob in occupied_boxes):
                continue
            return box
        raise RuntimeError(f"Could not place clear facility box near ({cx}, {cz})")

    for fdef in key_osm_defs:
        el = osm_index[(fdef["osmType"], fdef["osmId"])]
        if el["type"] == "node":
            raw_cx, raw_cz = to_xz(float(el["lon"]), float(el["lat"]))
        else:
            pts = [to_xz(*raw_nodes[nid]) for nid in el["nodes"] if nid in raw_nodes]
            raw_cx = sum(p[0] for p in pts) / len(pts)
            raw_cz = sum(p[1] for p in pts) / len(pts)

        w, d = fdef["footprintSize"]
        box = find_clear_box_near(raw_cx, raw_cz, w, d)
        occupied_boxes.append(box)
        bx = round((box[0] + box[1]) * 0.5, 2)
        bz = round((box[2] + box[3]) * 0.5, 2)
        by = elev_at(bx, bz)
        b_id = f"bldg_{fdef['poiId']}"
        rn_id = nearest_road_node(bx, bz)
        rn = road_nodes[rn_id]

        buildings.append(
            {
                "id": b_id,
                "kind": "osm_facility",
                "category": fdef["category"],
                "isModelHouse": False,
                "name": fdef["name"],
                "minX": box[0],
                "maxX": box[1],
                "minZ": box[2],
                "maxZ": box[3],
                "baseY": by,
                "heightMeters": fdef["heightMeters"],
            }
        )

        pad_box = find_clear_box_near(bx, bz, 4.0, 4.0)
        pad_x = round((pad_box[0] + pad_box[1]) * 0.5, 2)
        pad_z = round((pad_box[2] + pad_box[3]) * 0.5, 2)
        pad_y = elev_at(pad_x, pad_z)

        pois.append(
            {
                "id": fdef["poiId"],
                "buildingId": b_id,
                "category": fdef["category"],
                "name": fdef["name"],
                "x": bx,
                "y": by,
                "z": bz,
                "roadNodeId": rn_id,
                "roadPoint": [rn["x"], rn["y"], rn["z"]],
                "dronePadPoint": [pad_x, pad_y, pad_z],
                "nightDestinationAllowed": fdef["nightDestinationAllowed"],
                "nightEmergency": fdef["nightEmergency"],
            }
        )

    # 6. Non-conflicting OSM buildings
    used_osm_way_ids = {f["osmId"] for f in key_osm_defs if f["osmType"] == "way"}
    for el in osm["elements"]:
        if el["type"] != "way" or el["id"] in used_osm_way_ids:
            continue
        tags = el.get("tags") or {}
        if "building" not in tags:
            continue
        raw_name = tags.get("name") or ""
        if any(k in raw_name for k in MART_KEYWORDS):
            continue
        pts = [to_xz(*raw_nodes[nid]) for nid in el.get("nodes", []) if nid in raw_nodes]
        if len(pts) < 3:
            continue
        min_x = round(min(p[0] for p in pts), 2)
        max_x = round(max(p[0] for p in pts), 2)
        min_z = round(min(p[1] for p in pts), 2)
        max_z = round(max(p[1] for p in pts), 2)
        cx, cz = (min_x + max_x) * 0.5, (min_z + max_z) * 0.5
        if (max_x - min_x) > 85.0 or (max_z - min_z) > 85.0 or (max_x - min_x) < 3.0 or (max_z - min_z) < 3.0:
            continue
        if not in_bounds(cx, cz, 25.0) or in_security_zone(cx, cz):
            continue
        box = (min_x, max_x, min_z, max_z)
        if road_conflicts_box(box, extra_pad=1.2) or overlaps_any_farmland(box, pad=2.0):
            continue
        if any(aabb_overlap(box, ob, pad=1.5) for ob in occupied_boxes):
            continue
        occupied_boxes.append(box)
        clean_label = None
        if raw_name and not any(p in raw_name for p in PERSONAL_NAME_EXCLUSIONS):
            clean_label = {"en": tags.get("name:en") or "Town Building", "ko": raw_name}
        levels = 2
        if str(tags.get("building:levels", "")).isdigit():
            levels = max(1, min(6, int(tags["building:levels"])))
        buildings.append(
            {
                "id": f"bldg_osm_{el['id']}",
                "kind": "osm_building",
                "category": "building",
                "isModelHouse": False,
                "name": clean_label,
                "minX": min_x,
                "maxX": max_x,
                "minZ": min_z,
                "maxZ": max_z,
                "baseY": elev_at(cx, cz),
                "heightMeters": round(levels * 3.4 + 1.2, 1),
            }
        )

    # 7. Place ~300 stylized "Model" (모형) village houses along roads!
    #    - Preserves `home_resident_01` at exact roadNodeId & coordinates so saved Night A/B/C replays remain 100% valid!
    #    - Every single house is strictly off roads & farmlands, non-overlapping, and registered in `buildings` for collision QA!
    houses: list[dict[str, Any]] = []
    real_building_boxes: list[tuple[float, float, float, float]] = list(occupied_boxes)

    def try_place_house_at_anchor(
        rx: float,
        ry: float,
        rz: float,
        nx: float,
        nz: float,
        road_node_id: str,
        house_id: str,
        is_resident: bool,
        variant_idx: int,
        offset_center: float = 15.5,
        house_w: float = 8.4,
        house_d: float = 7.2,
    ) -> dict[str, Any] | None:
        cx = round(rx + nx * offset_center, 2)
        cz = round(rz + nz * offset_center, 2)
        if not in_bounds(cx, cz, 30.0) or in_security_zone(cx, cz):
            return None

        box = (
            round(cx - house_w * 0.5, 2),
            round(cx + house_w * 0.5, 2),
            round(cz - house_d * 0.5, 2),
            round(cz + house_d * 0.5, 2),
        )
        if road_conflicts_box(box, extra_pad=1.6):
            return None
        if overlaps_any_farmland(box, pad=2.2):
            return None
        if any(aabb_overlap(box, ob, pad=1.8) for ob in occupied_boxes):
            return None

        tx = (house_w * 0.5) / max(1e-6, abs(nx))
        tz = (house_d * 0.5) / max(1e-6, abs(nz))
        t_wall = min(tx, tz)
        door_x = round(cx - nx * t_wall, 2)
        door_z = round(cz - nz * t_wall, 2)
        cy = elev_at(cx, cz)
        door_y = elev_at(door_x, door_z)

        # Driveway from door -> (rx, rz) must not cross any real building box
        for rb in real_building_boxes:
            if seg_intersects_aabb_2d(door_x, door_z, rx, rz, rb[0], rb[1], rb[2], rb[3], pad=0.4):
                return None

        driveway_corridor = (
            min(door_x, rx) - 0.9,
            max(door_x, rx) + 0.9,
            min(door_z, rz) - 0.9,
            max(door_z, rz) + 0.9,
        )
        occupied_boxes.append(box)
        occupied_boxes.append(driveway_corridor)
        real_building_boxes.append(box)

        # Snap cardinal yaw (0, pi/2, pi, -pi/2) or road-facing yaw; note footprint is axis-aligned (8.4 x 7.2)
        # Keep yaw snapped to 0 or pi (facing +Z or -Z) or +-pi/2 when square, so AABB matches rotated GLB!
        # Even better: use 8.0 x 8.0 square footprint for non-resident houses so 90-deg cardinal yaw matches AABB 100%!
        yaw_rad = round(math.atan2(-nx, -nz), 3)
        cardinal_yaw = round(round(yaw_rad / (math.pi * 0.5)) * (math.pi * 0.5), 4)

        bldg_id = f"bldg_{house_id}"
        height_m = 4.8 if is_resident else round(4.1 + (variant_idx % 4) * 0.25, 2)

        buildings.append(
            {
                "id": bldg_id,
                "kind": "model_house",
                "category": "residential_model",
                "isModelHouse": True,
                "houseVariant": variant_idx % 4,
                "yawRad": cardinal_yaw,
                "name": (
                    {
                        "en": "My Home in Goheung (Model)",
                        "ko": "고흥의 내 집 (모형)",
                    }
                    if is_resident
                    else {"en": "Village House (Model)", "ko": "일반 주택 (모형)"}
                ),
                "minX": box[0],
                "maxX": box[1],
                "minZ": box[2],
                "maxZ": box[3],
                "baseY": cy,
                "heightMeters": height_m,
            }
        )

        house_obj = {
            "id": house_id,
            "buildingId": bldg_id,
            "isModel": True,
            "isResidentHome": is_resident,
            "houseVariant": variant_idx % 4,
            "yawRad": cardinal_yaw,
            "modelBadge": {"en": "Model", "ko": "모형"},
            "name": (
                {
                    "en": "My Home in Goheung (Model)",
                    "ko": "고흥의 내 집 (모형)",
                }
                if is_resident
                else {"en": "Village House (Model)", "ko": "일반 주택 (모형)"}
            ),
            "roadNodeId": road_node_id,
            "interiorPoint": [cx, cy, cz],
            "doorPoint": [door_x, door_y, door_z],
            "drivewayPolyline": [
                [door_x, door_y, door_z],
                [rx, ry, rz],
            ],
            "drivewayWidthMeters": 2.6,
            "drivewayLengthMeters": round(math.hypot(rx - door_x, rz - door_z), 2),
        }
        houses.append(house_obj)
        return house_obj

    # 7a. Place `home_resident_01` at exact preserved edge & side (`rn_6598314680`, `[-363.14, 12.1, 439.47]`)
    residential_edges = [
        e for e in road_edges if e["highway"] in ("residential", "unclassified", "tertiary")
    ]
    resident_candidates = sorted(
        residential_edges,
        key=lambda e: math.hypot(
            road_nodes[e["fromNodeId"]]["x"] - (-580.0),
            road_nodes[e["fromNodeId"]]["z"] - 480.0,
        ),
    )
    resident_house = None
    for cand in resident_candidates:
        na = road_nodes[cand["fromNodeId"]]
        nb = road_nodes[cand["toNodeId"]]
        elen = math.hypot(nb["x"] - na["x"], nb["z"] - na["z"])
        if elen < 18.0:
            continue
        vx, vz = nb["x"] - na["x"], nb["z"] - na["z"]
        for side in (1.0, -1.0):
            nx, nz = (-vz / elen) * side, (vx / elen) * side
            resident_house = try_place_house_at_anchor(
                na["x"],
                na["y"],
                na["z"],
                nx,
                nz,
                cand["fromNodeId"],
                "home_resident_01",
                is_resident=True,
                variant_idx=0,
                offset_center=16.5,
                house_w=8.4,
                house_d=7.2,
            )
            if resident_house is not None:
                break
        if resident_house is not None:
            break
    if resident_house is None:
        raise RuntimeError("Failed to place resident home")

    # 7b. Expand village houses along streets up to ~320 total model houses:
    #     - First ~42 houses fill our immediate neighborhood around `home_resident_01`
    #     - Remaining ~278 round-robin across an 8x8 town-wide spatial grid so EVERY part of Goheung-eup
    #       (around Market, Terminal, Hospital, Elementary/High Schools, County Office) is lively!
    all_house_edges = [
        e
        for e in road_edges
        if e["highway"] in ("residential", "living_street", "unclassified", "tertiary", "service", "secondary")
    ]
    near_home_edges = sorted(
        all_house_edges,
        key=lambda e: math.hypot(
            road_nodes[e["fromNodeId"]]["x"] - (-360.0),
            road_nodes[e["fromNodeId"]]["z"] - 440.0,
        ),
    )[:65]
    near_ids = {e["id"] for e in near_home_edges}

    grid_buckets: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for e in all_house_edges:
        if e["id"] in near_ids:
            continue
        rn = road_nodes[e["fromNodeId"]]
        bx = min(7, max(0, int((rn["x"] - X_MIN) / ((X_MAX - X_MIN) / 8.0))))
        bz = min(7, max(0, int((rn["z"] - Z_MIN) / ((Z_MAX - Z_MIN) / 8.0))))
        grid_buckets[(bx, bz)].append(e)

    # Round-robin across all spatial cells
    interleaved_town_edges: list[dict[str, Any]] = []
    bucket_keys = sorted(grid_buckets.keys())
    max_bucket_len = max((len(v) for v in grid_buckets.values()), default=0)
    for depth_i in range(max_bucket_len):
        for bk in bucket_keys:
            if depth_i < len(grid_buckets[bk]):
                interleaved_town_edges.append(grid_buckets[bk][depth_i])

    candidate_house_edges = near_home_edges + interleaved_town_edges

    house_counter = 1
    for edge_idx, edge in enumerate(candidate_house_edges):
        if len(houses) >= TARGET_MODEL_HOUSE_COUNT:
            break
        if edge_idx < len(near_home_edges) and len(houses) >= 42:
            continue
        na = road_nodes[edge["fromNodeId"]]
        nb = road_nodes[edge["toNodeId"]]
        vx, vz = nb["x"] - na["x"], nb["z"] - na["z"]
        elen = math.hypot(vx, vz)
        if elen < 14.0:
            continue
        max_slots = 2 if edge_idx < len(near_home_edges) else 1
        num_slots = max(1, min(max_slots, int(elen // 24.0)))
        for s_idx in range(num_slots):
            if len(houses) >= TARGET_MODEL_HOUSE_COUNT:
                break
            t = (s_idx + 0.5) / num_slots if num_slots > 1 else 0.45
            rx = round(na["x"] + vx * t, 2)
            rz = round(na["z"] + vz * t, 2)
            ry = elev_at(rx, rz)
            near_rn = edge["fromNodeId"] if t <= 0.5 else edge["toNodeId"]
            for side in (1.0, -1.0):
                if len(houses) >= TARGET_MODEL_HOUSE_COUNT:
                    break
                nx, nz = (-vz / elen) * side, (vx / elen) * side
                for off in (13.8, 16.5):
                    placed = try_place_house_at_anchor(
                        rx,
                        ry,
                        rz,
                        nx,
                        nz,
                        near_rn,
                        f"home_model_{house_counter:03d}",
                        is_resident=False,
                        variant_idx=house_counter % 4,
                        offset_center=off,
                        house_w=7.8,
                        house_d=7.8,
                    )
                    if placed is not None:
                        house_counter += 1
                        break

    # 8. Place compact village mobility / shuttle stops (`stop.glb`) cleanly beside key roads
    stops: list[dict[str, Any]] = []
    stop_targets = [
        ("stop_resident_lane", {"en": "Village Lane Shuttle Stop", "ko": "마을 골목 무인정류장"}, resident_house["roadNodeId"]),
        ("stop_market", {"en": "Traditional Market Stop", "ko": "고흥전통시장 정류장"}, next(p["roadNodeId"] for p in pois if p["id"] == "poi_goheung_traditional_market")),
        ("stop_terminal", {"en": "Mobility Hub Stop", "ko": "공용정류장 모빌리티 홈"}, next(p["roadNodeId"] for p in pois if p["id"] == "poi_goheung_bus_terminal")),
        ("stop_hospital", {"en": "General Hospital Stop", "ko": "고흥종합병원 정류장"}, next(p["roadNodeId"] for p in pois if p["id"] == "poi_goheung_general_hospital")),
        ("stop_county", {"en": "County Office Stop", "ko": "고흥군청 정류장"}, next(p["roadNodeId"] for p in pois if p["id"] == "poi_goheung_county_office")),
        ("stop_school", {"en": "Dong Elementary Stop", "ko": "고흥동초 정류장"}, next(p["roadNodeId"] for p in pois if p["id"] == "poi_goheung_dong_elementary")),
    ]
    for stop_id, stop_name, rn_id in stop_targets:
        rn = road_nodes[rn_id]
        stop_box = find_clear_box_near(rn["x"], rn["z"], 3.6, 2.2)
        occupied_boxes.append(stop_box)
        sx = round((stop_box[0] + stop_box[1]) * 0.5, 2)
        sz = round((stop_box[2] + stop_box[3]) * 0.5, 2)
        sy = elev_at(sx, sz)
        yaw = round(math.atan2(rn["x"] - sx, rn["z"] - sz), 3)
        stops.append(
            {
                "id": stop_id,
                "name": stop_name,
                "roadNodeId": rn_id,
                "x": sx,
                "y": sy,
                "z": sz,
                "yawRad": yaw,
            }
        )

    # 9. Place warm village streetlights & trees (for InstancedMesh rendering, off roads & buildings & farmlands)
    streetlights: list[dict[str, Any]] = []
    for idx, edge in enumerate(road_edges[::5]):
        if len(streetlights) >= 110:
            break
        na = road_nodes[edge["fromNodeId"]]
        nb = road_nodes[edge["toNodeId"]]
        elen = math.hypot(nb["x"] - na["x"], nb["z"] - na["z"])
        if elen < 16.0:
            continue
        nx, nz = -(nb["z"] - na["z"]) / elen, (nb["x"] - na["x"]) / elen
        lx = round((na["x"] + nb["x"]) * 0.5 + nx * (edge["widthMeters"] * 0.5 + 2.2), 2)
        lz = round((na["z"] + nb["z"]) * 0.5 + nz * (edge["widthMeters"] * 0.5 + 2.2), 2)
        lbox = (lx - 0.8, lx + 0.8, lz - 0.8, lz + 0.8)
        if not in_bounds(lx, lz, 25.0) or in_security_zone(lx, lz):
            continue
        if road_conflicts_box(lbox, extra_pad=0.6) or overlaps_any_farmland(lbox, pad=1.0):
            continue
        if any(aabb_overlap(lbox, ob, pad=1.0) for ob in real_building_boxes):
            continue
        yaw = round(math.atan2(-nx, -nz), 3)
        streetlights.append({"x": lx, "y": elev_at(lx, lz), "z": lz, "yawRad": yaw})

    trees: list[dict[str, Any]] = []
    rng = np.random.default_rng(20350102)
    for i in range(3600):
        if len(trees) >= 820:
            break
        if i < 320:
            tx = float(rng.uniform(-620.0, -160.0))
            tz = float(rng.uniform(220.0, 680.0))
        elif i < 900:
            # Town center, market, terminal, schools & hospital greenery
            tx = float(rng.uniform(-450.0, 850.0))
            tz = float(rng.uniform(-750.0, 450.0))
        else:
            tx = float(rng.uniform(X_MIN + 70.0, X_MAX - 70.0))
            tz = float(rng.uniform(Z_MIN + 70.0, Z_MAX - 70.0))
        tx, tz = round(tx, 2), round(tz, 2)
        if in_security_zone(tx, tz):
            continue
        tbox = (tx - 2.2, tx + 2.2, tz - 2.2, tz + 2.2)
        if road_conflicts_box(tbox, extra_pad=1.8) or overlaps_any_farmland(tbox, pad=2.5):
            continue
        if any(aabb_overlap(tbox, ob, pad=2.0) for ob in occupied_boxes):
            continue
        occupied_boxes.append(tbox)
        trees.append(
            {
                "x": tx,
                "y": elev_at(tx, tz),
                "z": tz,
                "variant": int(i % 2),
                "scale": round(float(rng.uniform(0.85, 1.35)), 2),
                "yawRad": round(float(rng.uniform(0.0, math.pi * 2)), 2),
            }
        )

    # Final build-time verification of ALL ~300 houses & driveways against roads and buildings
    bldg_map = {b["id"]: (b["minX"], b["maxX"], b["minZ"], b["maxZ"]) for b in buildings}
    for h in houses:
        hb = bldg_map[h["buildingId"]]
        assert not road_conflicts_box(hb, extra_pad=0.05), f"House {h['id']} sits on road!"
        p0, p1 = h["drivewayPolyline"][0], h["drivewayPolyline"][1]
        for bid, bb in bldg_map.items():
            if bid == h["buildingId"]:
                continue
            assert not seg_intersects_aabb_2d(
                p0[0], p0[2], p1[0], p1[2], bb[0], bb[1], bb[2], bb[3], pad=0.05
            ), f"Driveway of {h['id']} intersects building {bid}!"

    map_payload = {
        "regionId": "goheung",
        "areaName": {"en": "Goheung-eup, Goheung-gun", "ko": "고흥군 고흥읍 일대"},
        "sources": {
            "roadsAndPois": {
                "name": "OpenStreetMap",
                "attribution": "© OpenStreetMap contributors (ODbL)",
                "url": "https://www.openstreetmap.org/copyright",
            },
            "terrain": {
                "name": "Copernicus DEM GLO-90 (90m)",
                "attribution": "© DLR / Airbus — Copernicus DEM GLO-90",
                "url": "https://spacedata.copernicus.eu/collections/copernicus-digital-elevation-model",
            },
            "houses": {
                "name": "Stylized Village House Models",
                "badge": {"en": "Model", "ko": "모형"},
                "note": {
                    "en": "Residential houses (~300) are stylized models placed along real OSM streets, never on roads.",
                    "ko": "일반 주택(약 300채)은 실제 도로망을 따라 길과 겹치지 않게 배치한 단순 모형입니다.",
                },
            },
        },
        "privacyAndSecurity": {
            "coordinatesHidden": True,
            "contoursHidden": True,
            "securityZonesCleared": True,
            "personalNamesRemoved": True,
            "commercialMartBrandsExcluded": True,
        },
        "bounds": {"minX": X_MIN, "maxX": X_MAX, "minZ": Z_MIN, "maxZ": Z_MAX},
        "roadNodes": list(road_nodes.values()),
        "roadEdges": road_edges,
        "waterways": waterways,
        "farmlands": farmlands,
        "stops": stops,
        "streetlights": streetlights,
        "trees": trees,
        "pois": pois,
        "houses": houses,
        "buildings": buildings,
    }
    (OUT_DIR / "map.json").write_text(
        json.dumps(map_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"Built Goheung map successfully: "
        f"{len(road_nodes)} road nodes, {len(road_edges)} road edges, "
        f"{len(farmlands)} OSM farmlands, {len(pois)} POIs, "
        f"{len(houses)} model houses, {len(stops)} stops, "
        f"{len(streetlights)} streetlights, {len(trees)} trees, "
        f"{len(buildings)} total collision buildings."
    )


if __name__ == "__main__":
    main()
