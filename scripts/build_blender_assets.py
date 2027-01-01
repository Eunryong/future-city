#!/usr/bin/env python3
"""Headless Blender 5.x generator for all 18 warm, logo-free low-poly GLB assets.

Run with:
  /opt/homebrew/bin/blender --background --python scripts/build_blender_assets.py

Generates (< 1 MB each, vertex-colored single-mesh GLBs ready for InstancedMesh & GLTFLoader):
  - house_01.glb, house_02.glb, house_03.glb, house_04.glb (1x1x1 unit footprint/height box)
  - tree_01.glb, tree_02.glb
  - streetlight.glb
  - hospital.glb, school.glb, terminal.glb, market.glb (1x1x1 unit footprint/height box)
  - stop.glb
  - autonomous_car.glb, ambulance.glb, home_robot.glb, drone.glb, farm_machine.glb, person.glb
"""

from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

OUT_DIR = Path(__file__).resolve().parents[1] / "public" / "models"


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(hex_str: str) -> tuple[float, float, float, float]:
    # Blender bmesh float loop color layers (`bm.loops.layers.color`) expect linear RGB,
    # while glTF export & Three.js ACESFilmic tone-mapping render mid-tones best with a gentle gamma curve
    # so roofs and foliage stay warm and readable rather than crushed near black.
    h = hex_str.lstrip("#")
    r = (int(h[0:2], 16) / 255.0) ** 1.35
    g = (int(h[2:4], 16) / 255.0) ** 1.35
    b = (int(h[4:6], 16) / 255.0) ** 1.35
    return (r, g, b, 1.0)


class ColoredMeshBuilder:
    """Builds a single clean bmesh with per-corner COLOR_0 attributes in Blender Z-up space.

    Convention (since glTF exporter maps +X -> +X, +Z -> +Y_up, -Y -> +Z_front):
    - Width along X
    - Depth along Y (with front face at -Y so in Three.js it faces +Z!)
    - Height along Z (from z >= 0 upward)
    """

    def __init__(self) -> None:
        self.bm = bmesh.new()
        self.col_layer = self.bm.loops.layers.color.new("Col")

    def _color_verts(self, verts: list[bmesh.types.BMVert], rgba: tuple[float, float, float, float]) -> None:
        vset = set(verts)
        for f in self.bm.faces:
            if all(v in vset for v in f.verts):
                for loop in f.loops:
                    loop[self.col_layer] = rgba

    def add_box(
        self,
        cx: float,
        cy: float,
        cz: float,
        sx: float,
        sy: float,
        sz: float,
        hex_col: str,
        rot_x: float = 0.0,
        rot_y: float = 0.0,
        rot_z: float = 0.0,
    ) -> None:
        ret = bmesh.ops.create_cube(self.bm, size=1.0)
        verts = ret["verts"]
        mat = (
            Matrix.Translation((cx, cy, cz))
            @ Matrix.Rotation(rot_z, 4, "Z")
            @ Matrix.Rotation(rot_y, 4, "Y")
            @ Matrix.Rotation(rot_x, 4, "X")
            @ Matrix.Diagonal((sx, sy, sz, 1.0))
        )
        bmesh.ops.transform(self.bm, matrix=mat, verts=verts)
        self._color_verts(verts, hex_rgba(hex_col))

    def add_cylinder(
        self,
        cx: float,
        cy: float,
        cz: float,
        r1: float,
        r2: float,
        depth: float,
        hex_col: str,
        segments: int = 14,
        rot_x: float = 0.0,
        rot_y: float = 0.0,
        rot_z: float = 0.0,
    ) -> None:
        ret = bmesh.ops.create_cone(
            self.bm,
            cap_ends=True,
            cap_tris=True,
            segments=segments,
            radius1=r1,
            radius2=r2,
            depth=depth,
        )
        verts = ret["verts"]
        mat = (
            Matrix.Translation((cx, cy, cz))
            @ Matrix.Rotation(rot_z, 4, "Z")
            @ Matrix.Rotation(rot_y, 4, "Y")
            @ Matrix.Rotation(rot_x, 4, "X")
        )
        bmesh.ops.transform(self.bm, matrix=mat, verts=verts)
        self._color_verts(verts, hex_rgba(hex_col))

    def add_ico(
        self,
        cx: float,
        cy: float,
        cz: float,
        rx: float,
        ry: float,
        rz: float,
        hex_col: str,
        subdivisions: int = 2,
    ) -> None:
        ret = bmesh.ops.create_icosphere(self.bm, subdivisions=subdivisions, radius=1.0)
        verts = ret["verts"]
        mat = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((rx, ry, rz, 1.0))
        bmesh.ops.transform(self.bm, matrix=mat, verts=verts)
        self._color_verts(verts, hex_rgba(hex_col))

    def add_gable_prism(
        self,
        cx: float,
        cy: float,
        z_base: float,
        z_peak: float,
        sx: float,
        sy: float,
        hex_col: str,
        ridge_along_x: bool = True,
    ) -> None:
        hx, hy = sx * 0.5, sy * 0.5
        if ridge_along_x:
            pts = [
                (-hx, -hy, z_base),
                (hx, -hy, z_base),
                (hx, hy, z_base),
                (-hx, hy, z_base),
                (-hx, 0.0, z_peak),
                (hx, 0.0, z_peak),
            ]
            faces_idx = [
                (0, 3, 2, 1),
                (0, 1, 5, 4),
                (1, 2, 5),
                (2, 3, 4, 5),
                (3, 0, 4),
            ]
        else:
            pts = [
                (-hx, -hy, z_base),
                (hx, -hy, z_base),
                (hx, hy, z_base),
                (-hx, hy, z_base),
                (0.0, -hy, z_peak),
                (0.0, hy, z_peak),
            ]
            faces_idx = [
                (0, 3, 2, 1),
                (0, 1, 4),
                (1, 2, 5, 4),
                (2, 3, 5),
                (3, 0, 4, 5),
            ]
        verts = [self.bm.verts.new((cx + px, cy + py, pz)) for (px, py, pz) in pts]
        rgba = hex_rgba(hex_col)
        for f_idx in faces_idx:
            face = self.bm.faces.new([verts[i] for i in f_idx])
            for loop in face.loops:
                loop[self.col_layer] = rgba

    def normalize_to_unit_box(self) -> None:
        """Fit exact bounding box to X in [-0.5, 0.5], Y in [-0.5, 0.5], Z in [0.0, 1.0]."""
        xs = [v.co.x for v in self.bm.verts]
        ys = [v.co.y for v in self.bm.verts]
        zs = [v.co.z for v in self.bm.verts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        min_z, max_z = min(zs), max(zs)
        dx = max(1e-6, max_x - min_x)
        dy = max(1e-6, max_y - min_y)
        dz = max(1e-6, max_z - min_z)
        cx = (min_x + max_x) * 0.5
        cy = (min_y + max_y) * 0.5
        for v in self.bm.verts:
            v.co.x = (v.co.x - cx) / dx
            v.co.y = (v.co.y - cy) / dy
            v.co.z = (v.co.z - min_z) / dz

    def export_glb(self, name: str, roughness: float = 0.72, metallic: float = 0.04) -> Path:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bmesh.ops.recalc_face_normals(self.bm, faces=list(self.bm.faces))

        mesh = bpy.data.meshes.new(name)
        self.bm.to_mesh(mesh)
        self.bm.free()

        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)

        mat = bpy.data.materials.new(f"{name}_mat")
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out_node = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Col"
        nt.links.new(vcol.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])
        mesh.materials.append(mat)

        OUT_DIR.mkdir(parents=True, exist_ok=True)
        out_path = OUT_DIR / f"{name}.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(out_path),
            export_format="GLB",
            export_yup=True,
            export_apply=True,
            export_texcoords=False,
            export_normals=True,
            export_materials="EXPORT",
        )
        size_kb = out_path.stat().st_size / 1024.0
        assert size_kb < 1024.0, f"{name}.glb exceeded 1MB ({size_kb:.1f} KB)!"
        print(f"Exported {out_path.name:20s} ({size_kb:5.1f} KB)")
        return out_path


# --- 1~4. Rural Houses (4 warm variants, normalized to 1x1x1 unit collision box) ---

def build_house_01() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.0, 0.04, 0.96, 0.94, 0.08, "#CFC6B8")  # stone plinth
    b.add_box(0.0, 0.04, 0.36, 0.88, 0.78, 0.56, "#FBF5E8")  # warm sunlit plaster walls
    b.add_box(0.0, -0.40, 0.09, 0.62, 0.16, 0.06, "#C9935E")  # wooden maru porch
    b.add_gable_prism(0.0, 0.02, 0.63, 0.98, 1.0, 0.96, "#697D8C", ridge_along_x=True)  # warm blue-slate roof
    b.add_box(-0.08, -0.355, 0.27, 0.16, 0.03, 0.38, "#9E663B")  # front wooden door
    b.add_box(0.22, -0.355, 0.36, 0.22, 0.03, 0.20, "#D6ECF2")  # sunlit glass window
    b.add_box(-0.26, 0.435, 0.36, 0.22, 0.03, 0.20, "#D6ECF2")
    b.normalize_to_unit_box()
    b.export_glb("house_01")


def build_house_02() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.0, 0.04, 0.96, 0.94, 0.08, "#BFB5A8")
    b.add_box(0.0, 0.02, 0.35, 0.88, 0.82, 0.54, "#EFE4D2")
    b.add_gable_prism(0.0, 0.02, 0.61, 0.97, 1.0, 0.98, "#C96E4B", ridge_along_x=True)  # warm terracotta roof
    b.add_box(0.28, 0.18, 0.88, 0.11, 0.11, 0.24, "#A65E44")  # brick chimney
    b.add_box(0.0, -0.395, 0.26, 0.17, 0.03, 0.37, "#7D4E2D")
    b.add_box(-0.25, -0.395, 0.36, 0.20, 0.03, 0.19, "#FFE7AD")
    b.add_box(0.25, -0.395, 0.36, 0.20, 0.03, 0.19, "#FFE7AD")
    b.normalize_to_unit_box()
    b.export_glb("house_02")


def build_house_03() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.0, 0.04, 0.96, 0.96, 0.08, "#C4BBB0")
    b.add_box(-0.06, 0.04, 0.35, 0.78, 0.78, 0.54, "#EAE6DC")
    b.add_box(0.26, -0.10, 0.28, 0.34, 0.52, 0.42, "#DECBB1")  # side wing
    b.add_cylinder(0.0, 0.0, 0.79, 0.68, 0.20, 0.36, "#3F6A6E", segments=4, rot_z=math.pi / 4)  # hipped coastal roof
    b.add_box(-0.08, -0.355, 0.26, 0.16, 0.03, 0.36, "#855331")
    b.add_box(-0.28, -0.355, 0.35, 0.18, 0.03, 0.18, "#FFE6A8")
    b.normalize_to_unit_box()
    b.export_glb("house_03")


def build_house_04() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.0, 0.04, 0.96, 0.94, 0.08, "#B8B2A8")
    b.add_box(0.0, 0.02, 0.37, 0.90, 0.82, 0.58, "#F7F3EA")  # modern renovated rural home
    b.add_gable_prism(0.0, 0.02, 0.65, 0.99, 1.0, 0.96, "#5C6760", ridge_along_x=False)
    b.add_box(0.18, -0.40, 0.32, 0.34, 0.03, 0.30, "#CFE8EE")  # wide sunny studio window
    b.add_box(-0.18, -0.40, 0.26, 0.16, 0.03, 0.38, "#9E6B40")
    b.normalize_to_unit_box()
    b.export_glb("house_04")


# --- 5~6. Trees (2 variants, grounded at z=0 -> glTF y=0) ---

def build_tree_01() -> None:
    b = ColoredMeshBuilder()
    b.add_cylinder(0.0, 0.0, 1.3, 0.28, 0.18, 2.6, "#7A553A", segments=8)
    b.add_ico(0.0, 0.0, 3.6, 1.85, 1.75, 1.55, "#5E9453", subdivisions=2)
    b.add_ico(0.85, -0.45, 3.1, 1.15, 1.10, 1.0, "#6DA55E", subdivisions=1)
    b.add_ico(-0.80, 0.45, 3.2, 1.15, 1.15, 1.05, "#4E8246", subdivisions=1)
    b.export_glb("tree_01", roughness=0.88)


def build_tree_02() -> None:
    b = ColoredMeshBuilder()
    b.add_cylinder(0.0, 0.0, 1.4, 0.24, 0.15, 2.8, "#8A543C", segments=8)
    b.add_cylinder(0.0, 0.0, 2.6, 1.75, 0.25, 2.0, "#3F734D", segments=9)
    b.add_cylinder(0.0, 0.0, 3.8, 1.35, 0.18, 1.8, "#4B8358", segments=9)
    b.add_cylinder(0.0, 0.0, 4.9, 0.90, 0.05, 1.5, "#589265", segments=9)
    b.export_glb("tree_02", roughness=0.88)


# --- 7. Streetlight ---

def build_streetlight() -> None:
    b = ColoredMeshBuilder()
    b.add_cylinder(0.0, 0.0, 0.15, 0.22, 0.18, 0.30, "#6E6A63", segments=10)
    b.add_cylinder(0.0, 0.0, 2.75, 0.08, 0.06, 5.2, "#7C7468", segments=10)
    b.add_box(0.0, -0.45, 5.25, 0.10, 0.95, 0.10, "#7C7468")
    b.add_cylinder(0.0, -0.85, 5.10, 0.28, 0.14, 0.24, "#5B554D", segments=10)
    b.add_ico(0.0, -0.85, 4.95, 0.18, 0.18, 0.14, "#FFE7A0", subdivisions=1)
    b.export_glb("streetlight", roughness=0.55, metallic=0.2)


# --- 8~11. Key Town Facilities (normalized to 1x1x1 unit collision box) ---

def build_hospital() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.05, 0.44, 0.94, 0.80, 0.88, "#F5F1E8")  # main 4-story medical wing
    b.add_box(0.0, -0.39, 0.16, 0.48, 0.20, 0.32, "#E8DFD1")  # ER canopy bay
    b.add_box(0.0, -0.495, 0.26, 0.36, 0.02, 0.07, "#D96857")  # warm coral emergency accent bar
    for floor_z in (0.24, 0.46, 0.68):
        b.add_box(0.0, -0.355, floor_z, 0.78, 0.02, 0.10, "#BFD9E2")
        b.add_box(0.0, 0.455, floor_z, 0.78, 0.02, 0.10, "#BFD9E2")
    b.add_cylinder(0.24, 0.10, 0.91, 0.18, 0.18, 0.04, "#6CA89A", segments=16)  # rooftop pad accent
    b.add_box(0.0, 0.05, 0.94, 0.30, 0.24, 0.12, "#E4DDD0")
    b.normalize_to_unit_box()
    b.export_glb("hospital", roughness=0.65)


def build_school() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.04, 0.38, 0.96, 0.72, 0.76, "#EFE6D5")
    b.add_gable_prism(0.0, 0.04, 0.76, 0.96, 1.0, 0.80, "#B86B4B", ridge_along_x=True)
    b.add_box(0.0, -0.34, 0.45, 0.24, 0.18, 0.90, "#E3D4BC")  # entrance clock projection
    b.add_gable_prism(0.0, -0.34, 0.90, 1.0, 0.28, 0.22, "#B86B4B", ridge_along_x=False)
    for fz in (0.24, 0.52):
        b.add_box(-0.30, -0.325, fz, 0.26, 0.02, 0.12, "#C9E0E6")
        b.add_box(0.30, -0.325, fz, 0.26, 0.02, 0.12, "#C9E0E6")
    b.normalize_to_unit_box()
    b.export_glb("school", roughness=0.72)


def build_terminal() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.12, 0.38, 0.94, 0.62, 0.76, "#ECE6DA")
    b.add_box(0.0, -0.28, 0.58, 0.98, 0.42, 0.10, "#5B7E78")  # wide boarding canopy
    for px in (-0.38, -0.13, 0.13, 0.38):
        b.add_cylinder(px, -0.42, 0.28, 0.03, 0.03, 0.56, "#8F887D", segments=8)
    b.add_box(0.0, 0.12, 0.84, 0.56, 0.38, 0.16, "#DCD3C2")
    b.normalize_to_unit_box()
    b.export_glb("terminal", roughness=0.68)


def build_market() -> None:
    b = ColoredMeshBuilder()
    b.add_box(-0.24, 0.0, 0.32, 0.42, 0.92, 0.64, "#EDE2CE")
    b.add_box(0.24, 0.0, 0.32, 0.42, 0.92, 0.64, "#EDE2CE")
    # Warm vaulted arcade roof spanning center market aisle
    b.add_gable_prism(0.0, 0.0, 0.64, 1.0, 0.98, 0.98, "#C97A42", ridge_along_x=False)
    b.add_box(-0.24, -0.47, 0.24, 0.36, 0.06, 0.08, "#5A876E")  # stall awning
    b.add_box(0.24, -0.47, 0.24, 0.36, 0.06, 0.08, "#D48C46")
    b.normalize_to_unit_box()
    b.export_glb("market", roughness=0.74)


# --- 12. Village Mobility Stop (`stop.glb`) ---

def build_stop() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.0, 0.05, 3.2, 1.8, 0.10, "#CFC8BC")  # platform slab
    b.add_box(0.0, 0.72, 1.30, 3.0, 0.10, 2.4, "#DFE8E6")  # translucent back screen
    b.add_box(0.0, 0.05, 2.55, 3.3, 1.9, 0.14, "#587D74")  # warm sage canopy
    b.add_box(0.0, 0.45, 0.48, 2.1, 0.42, 0.10, "#B88454")  # wooden bench
    b.add_cylinder(1.45, -0.65, 1.25, 0.06, 0.06, 2.5, "#6E7671", segments=10)
    b.add_box(1.45, -0.65, 2.25, 0.38, 0.10, 0.38, "#E8A44C")  # mobility beacon sign
    b.export_glb("stop", roughness=0.65)


# --- 13~18. Vehicles, Robot, Drone, Farm Machine & Person (facing +Z in glTF => front at -Y in Blender!) ---

def build_autonomous_car() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.0, 0.72, 2.2, 4.1, 0.88, "#F2E9D8")  # warm ivory lower pod
    b.add_box(0.0, 0.0, 1.38, 1.95, 2.9, 0.72, "#CFE3E8")  # panoramic cabin
    b.add_box(0.0, 0.0, 1.78, 1.75, 2.5, 0.14, "#E5A34B")  # warm amber roof cap
    b.add_cylinder(0.0, 0.0, 1.92, 0.22, 0.18, 0.16, "#506469", segments=12)  # roof sensor puck
    # Headlights at front (-Y)
    b.add_box(-0.72, -2.06, 0.72, 0.36, 0.06, 0.16, "#FFF2BA")
    b.add_box(0.72, -2.06, 0.72, 0.36, 0.06, 0.16, "#FFF2BA")
    # 4 wheels
    for wx in (-1.05, 1.05):
        for wy in (-1.28, 1.28):
            b.add_cylinder(wx, wy, 0.38, 0.38, 0.38, 0.26, "#383B3E", segments=14, rot_y=math.pi / 2)
    b.export_glb("autonomous_car", roughness=0.45, metallic=0.12)


def build_ambulance() -> None:
    b = ColoredMeshBuilder()
    b.add_box(0.0, 0.25, 1.25, 2.45, 4.4, 1.85, "#F7F8FA")  # rear medical cabin
    b.add_box(0.0, -2.15, 0.95, 2.35, 1.2, 1.25, "#F7F8FA")  # cab nose
    b.add_box(0.0, -2.25, 1.32, 2.10, 0.75, 0.52, "#C8DEE6")  # windshield
    b.add_box(0.0, 0.10, 1.15, 2.49, 4.42, 0.24, "#E06D58")  # coral safety stripe
    b.add_box(0.0, -1.55, 2.26, 1.55, 0.42, 0.22, "#E06D58")  # beacon bar
    for wx in (-1.12, 1.12):
        for wy in (-1.75, 1.55):
            b.add_cylinder(wx, wy, 0.42, 0.42, 0.42, 0.28, "#35383B", segments=14, rot_y=math.pi / 2)
    b.export_glb("ambulance", roughness=0.45, metallic=0.10)


def build_home_robot() -> None:
    b = ColoredMeshBuilder()
    b.add_cylinder(0.0, 0.0, 0.18, 0.36, 0.32, 0.36, "#5E6B68", segments=14)  # wheeled base
    b.add_cylinder(0.0, 0.0, 0.82, 0.30, 0.26, 0.95, "#F2EDE2", segments=14)  # rounded torso
    b.add_box(0.0, -0.26, 0.92, 0.34, 0.08, 0.26, "#78B89A")  # friendly sage chest panel
    b.add_ico(0.0, 0.0, 1.50, 0.24, 0.22, 0.22, "#F7F4EC", subdivisions=2)  # head
    b.add_box(0.0, -0.20, 1.50, 0.28, 0.06, 0.11, "#3A5458")  # warm visor face
    # Left & right helper arms
    b.add_cylinder(-0.38, -0.10, 0.88, 0.07, 0.06, 0.62, "#DDD6C7", segments=10, rot_x=0.35)
    b.add_cylinder(0.38, -0.10, 0.88, 0.07, 0.06, 0.62, "#DDD6C7", segments=10, rot_x=0.35)
    b.export_glb("home_robot", roughness=0.50, metallic=0.08)


def build_drone() -> None:
    b = ColoredMeshBuilder()
    b.add_cylinder(0.0, 0.0, 0.42, 0.38, 0.34, 0.24, "#F2EEE6", segments=12)
    b.add_box(0.0, 0.0, 0.42, 1.95, 0.14, 0.10, "#5B6D73", rot_z=math.pi / 4)
    b.add_box(0.0, 0.0, 0.42, 1.95, 0.14, 0.10, "#5B6D73", rot_z=-math.pi / 4)
    b.add_box(0.0, 0.0, 0.18, 0.52, 0.52, 0.32, "#E39B4B")  # parcel box underneath
    for rx in (-0.68, 0.68):
        for ry in (-0.68, 0.68):
            b.add_cylinder(rx, ry, 0.50, 0.42, 0.42, 0.05, "#8AC4CC", segments=14)
    b.export_glb("drone", roughness=0.48, metallic=0.12)


def build_farm_machine() -> None:
    """Warm, friendly autonomous agricultural tractor + rear soil rotary tiller (logo-free)."""
    b = ColoredMeshBuilder()
    # Main tractor chassis & autonomous sensor hood
    b.add_box(0.0, -0.25, 0.88, 1.45, 2.25, 0.82, "#6D8B52")  # warm olive-sage body
    b.add_box(0.0, -0.55, 1.38, 1.15, 1.25, 0.42, "#EAE3D2")  # cream autonomous dome
    b.add_cylinder(0.0, -0.55, 1.72, 0.18, 0.15, 0.28, "#E5A247", segments=12)  # GPS/vision beacon mast
    b.add_box(0.0, -1.39, 0.86, 1.10, 0.08, 0.26, "#FFF0B5")  # front field work lamp
    # Big rear tires & smaller front steerable tires
    for wx in (-0.88, 0.88):
        b.add_cylinder(wx, 0.42, 0.62, 0.62, 0.62, 0.36, "#3A3733", segments=16, rot_y=math.pi / 2)
        b.add_cylinder(wx * 0.88, -0.98, 0.42, 0.42, 0.42, 0.28, "#3A3733", segments=14, rot_y=math.pi / 2)
    # Rear rotary tiller attachment
    b.add_box(0.0, 1.25, 0.45, 1.95, 0.62, 0.34, "#C77D44")
    b.add_cylinder(0.0, 1.32, 0.26, 0.24, 0.24, 1.85, "#786E65", segments=12, rot_y=math.pi / 2)
    b.export_glb("farm_machine", roughness=0.62, metallic=0.10)


def build_person() -> None:
    """Stylized warm resident ('Me' & village neighbors, ~1.72m tall)."""
    b = ColoredMeshBuilder()
    b.add_cylinder(-0.14, 0.0, 0.40, 0.10, 0.09, 0.80, "#4B5D6B", segments=10)  # left leg
    b.add_cylinder(0.14, 0.0, 0.40, 0.10, 0.09, 0.80, "#4B5D6B", segments=10)   # right leg
    b.add_cylinder(0.0, 0.0, 1.08, 0.24, 0.21, 0.62, "#E8BA6B", segments=12)    # warm ochre shirt
    b.add_cylinder(-0.30, -0.04, 1.06, 0.07, 0.06, 0.52, "#E8BA6B", segments=8, rot_y=-0.18)
    b.add_cylinder(0.30, -0.04, 1.06, 0.07, 0.06, 0.52, "#E8BA6B", segments=8, rot_y=0.18)
    b.add_ico(0.0, 0.0, 1.54, 0.17, 0.17, 0.18, "#F2CFB4", subdivisions=2)      # head
    b.add_ico(0.0, 0.03, 1.61, 0.18, 0.18, 0.13, "#4A3A2E", subdivisions=2)     # hair cap
    b.export_glb("person", roughness=0.78, metallic=0.0)


def main() -> None:
    build_house_01()
    build_house_02()
    build_house_03()
    build_house_04()
    build_tree_01()
    build_tree_02()
    build_streetlight()
    build_hospital()
    build_school()
    build_terminal()
    build_market()
    build_stop()
    build_autonomous_car()
    build_ambulance()
    build_home_robot()
    build_drone()
    build_farm_machine()
    build_person()
    print(f"Successfully generated all 18 GLB models in {OUT_DIR}")


if __name__ == "__main__":
    main()
