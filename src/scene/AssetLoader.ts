import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

export const MODEL_KEYS = [
  'house_01',
  'house_02',
  'house_03',
  'house_04',
  'tree_01',
  'tree_02',
  'streetlight',
  'hospital',
  'school',
  'terminal',
  'market',
  'stop',
  'autonomous_car',
  'ambulance',
  'home_robot',
  'drone',
  'farm_machine',
  'person',
] as const;

export type ModelKey = (typeof MODEL_KEYS)[number];

export interface LoadedMeshPrototype {
  geometry: THREE.BufferGeometry;
  material: THREE.MeshStandardMaterial;
}

function extractFirstMesh(root: THREE.Object3D): LoadedMeshPrototype {
  let found: THREE.Mesh | null = null;
  root.traverse((child) => {
    if (!found && (child as THREE.Mesh).isMesh) {
      found = child as THREE.Mesh;
    }
  });
  if (!found) {
    return {
      geometry: new THREE.BoxGeometry(1, 1, 1),
      material: new THREE.MeshStandardMaterial({ color: 0xe8dfd1, roughness: 0.78 }),
    };
  }
  const mesh = found as THREE.Mesh;
  const geom = mesh.geometry.clone();
  // Apply mesh's world matrix if the glTF node had any rotation/scale transform
  mesh.updateWorldMatrix(true, false);
  geom.applyMatrix4(mesh.matrixWorld);
  geom.computeVertexNormals();

  const hasVertexColors = Boolean(geom.getAttribute('color'));
  const srcMat = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
  const std = srcMat as THREE.MeshStandardMaterial | undefined;
  const mat = new THREE.MeshStandardMaterial({
    color: hasVertexColors ? 0xffffff : std?.color ?? 0xe8dfd1,
    vertexColors: hasVertexColors,
    roughness: std?.roughness ?? 0.75,
    metalness: std?.metalness ?? 0.04,
  });
  return { geometry: geom, material: mat };
}

export async function loadAllVillageModels(
  baseUrl = '/models',
): Promise<Record<ModelKey, LoadedMeshPrototype>> {
  const loader = new GLTFLoader();
  const entries = await Promise.all(
    MODEL_KEYS.map(async (key) => {
      const gltf = await loader.loadAsync(`${baseUrl}/${key}.glb`);
      return [key, extractFirstMesh(gltf.scene)] as const;
    }),
  );
  return Object.fromEntries(entries) as Record<ModelKey, LoadedMeshPrototype>;
}

export function instantiatePrototypeMesh(
  proto: LoadedMeshPrototype,
  castShadow = true,
  receiveShadow = true,
): THREE.Mesh {
  const mesh = new THREE.Mesh(proto.geometry, proto.material.clone());
  mesh.castShadow = castShadow;
  mesh.receiveShadow = receiveShadow;
  return mesh;
}
