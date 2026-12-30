/** The mossy hills with tiny flowers, by the questions and in the footer. */
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { daisy, noise, rose } from "./characters";

/** Smooth random waves from -1 to 1, for places that may be below zero. */
const wave = (a: number, b: number) =>
  Math.sin(a * 1.3 + 2 * Math.sin(b * 0.9)) * 0.5 + Math.sin(a * 3.1 + b * 2.3 + 1) * 0.5;

/** One sprig of moss: small pointed leaves around a middle. */
function sprig() {
  const position: number[] = [];
  const normal: number[] = [];
  const [side, tip] = [new THREE.Vector3(), new THREE.Vector3()];
  for (let i = 0; i < 9; i++) {
    const angle = i * 2.4;
    const rise = 0.35 + 0.6 * (i / 9);
    tip.set(Math.cos(angle) * (1.1 - rise * 0.6), rise * 1.1, Math.sin(angle) * (1.1 - rise * 0.6));
    side.set(-Math.sin(angle), 0, Math.cos(angle)).multiplyScalar(0.24);
    const half = tip.clone().multiplyScalar(0.55);
    const [left, right] = [half.clone().add(side), half.clone().sub(side)];
    // Both sides are drawn, and both catch the light from above.
    for (const corner of [side.clone().set(0, 0, 0), left, right, right, left, tip]) {
      position.push(corner.x, corner.y, corner.z);
      const up = corner
        .clone()
        .multiplyScalar(0.6)
        .add(new THREE.Vector3(0, 0.8, 0))
        .normalize();
      normal.push(up.x, up.y, up.z);
    }
  }
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  shape.setAttribute("normal", new THREE.Float32BufferAttribute(normal, 3));
  return shape;
}

/** One place for a sprig. `patch` picks the green, so that near ones look alike. */
type Spot = { at: THREE.Vector3; way: THREE.Vector3; light: number; patch: number };

const GREENS = ["#8fb52a", "#a9c833", "#c3d143", "#7ba126", "#d0cf55", "#94bf35"];

function carpet(
  shape: THREE.BufferGeometry,
  count: number,
  seed: number,
  size: number,
  dark: number,
  where: (i: number) => Spot,
) {
  // shortcut: lit from both sides by normals that point up, so back faces need no second pass.
  const cloth = new THREE.MeshStandardMaterial({ roughness: 1, envMapIntensity: 0.5 });
  cloth.side = THREE.DoubleSide;
  cloth.onBeforeCompile = (code) => {
    // Leaves are thin: the back is as bright as the front.
    code.fragmentShader = code.fragmentShader.replace(
      "#include <normal_fragment_begin>",
      "vec3 normal = normalize( vNormal );\nvec3 nonPerturbedNormal = normal;",
    );
  };
  const all = new THREE.InstancedMesh(shape, cloth, count);
  const place = new THREE.Object3D();
  const up = new THREE.Vector3(0, 1, 0);
  const colour = new THREE.Color();
  for (let i = 0; i < count; i++) {
    const { at, way, light, patch } = where(i + seed);
    place.position.copy(at);
    way.x += (noise(i + 31_000) - 0.5) * 0.9;
    way.z += (noise(i + 33_000) - 0.5) * 0.6;
    place.quaternion.setFromUnitVectors(up, way.normalize());
    place.rotateY(i);
    place.scale.setScalar(size * (0.65 + noise(i + 35_000) * 0.7));
    place.updateMatrix();
    all.setMatrixAt(i, place.matrix);
    const pick = Math.floor(((0.5 + 0.5 * patch) * 0.6 + noise(i + 37_000) * 0.4) * GREENS.length);
    const level = light * dark * (0.8 + noise(i + 39_000) * 0.35);
    all.setColorAt(i, colour.set(GREENS[Math.min(5, pick)]).multiplyScalar(level));
  }
  all.receiveShadow = true;
  return all;
}

/** Bakes a small group into one shape, so that many copies cost one drawing step. */
function baked(group: THREE.Group) {
  group.updateMatrixWorld(true);
  const parts = group.children.map((child) => {
    const part = child as THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
    const shape = part.geometry.clone().applyMatrix4(part.matrixWorld);
    const { r, g, b } = part.material.color;
    const colours = Array.from({ length: shape.attributes.position.count }, () => [r, g, b]).flat();
    return shape.setAttribute("color", new THREE.Float32BufferAttribute(colours, 3));
  });
  return mergeGeometries(parts);
}

function flowers(
  shape: THREE.BufferGeometry,
  count: number,
  seed: number,
  size: number,
  where: (across: number, i: number) => THREE.Vector3,
) {
  const cloth = new THREE.MeshStandardMaterial({ roughness: 0.95, vertexColors: true });
  cloth.envMapIntensity = 0.5;
  const all = new THREE.InstancedMesh(shape, cloth, count);
  const place = new THREE.Object3D();
  const out = new THREE.Vector3(0, 0, 1);
  for (let i = 0; i < count; i++) {
    // Spread evenly, but never in a row.
    const across = (i + 0.15 + 0.7 * noise(i + seed)) / count;
    place.position.copy(where(across, i * 3 + seed));
    const way = new THREE.Vector3((noise(i + seed + 90) - 0.5) * 0.9, 0.55, 1).normalize();
    place.quaternion.setFromUnitVectors(out, way);
    place.rotateZ(noise(i + seed + 70) * 6);
    place.scale.setScalar(size * (0.8 + noise(i + seed + 30) * 0.45));
    place.updateMatrix();
    all.setMatrixAt(i, place.matrix);
  }
  all.castShadow = all.receiveShadow = true;
  return all;
}

/** A mossy hill that runs out of the picture on the right, so that it has no cut edge. */
export function hill(width: number): THREE.Group {
  const top = (x: number) =>
    2.9 * Math.max(0, 0.5 - x / width) ** 1.3 - 1.5 + 0.09 * Math.sin(x * 1.9);
  const face = (x: number, down: number) => {
    const puff = 0.05 * wave(x * 5, down * 6);
    return new THREE.Vector3(x, top(x) - down + puff, down * 0.55 + puff);
  };
  const onHill = (i: number): Spot => {
    const x = (noise(i) - 0.5) * (width + 1);
    const down = noise(i + 20_000) * (top(x) + 1.35);
    const at = face(x, down);
    const light = 0.82 + 0.3 * wave(x * 5, down * 6);
    const patch = wave(x * 2.3, down * 1.65 + 7);
    return { at, way: new THREE.Vector3(0, 0.75, 0.65), light, patch };
  };
  const inMoss = (across: number, i: number) => {
    const x = (across * 0.86 - 0.5) * width;
    return face(x, 0.1 + noise(i + 50) * (top(x) + 1.0)).add(new THREE.Vector3(0, 0, 0.08));
  };
  const all = new THREE.Group();
  all.add(carpet(new THREE.IcosahedronGeometry(1, 0), 9000, 0, 0.065, 0.5, onHill));
  all.add(carpet(sprig(), 20_000, 9000, 0.075, 1, onHill));
  all.add(flowers(baked(daisy()), 44, 300, 0.6, inMoss));
  all.add(flowers(baked(rose("#ffb09a")), 13, 700, 0.55, inMoss));
  return all;
}
