/** The knitted characters. Everything is made here in code: shapes, stitches and colours. */
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

export const CREW = ["record", "replay", "compare", "blame", "decide"] as const;
export type Name = (typeof CREW)[number] | "agent" | "broken";

const COLOURS: Record<Name, string> = {
  record: "#b981c4",
  replay: "#7c805a",
  compare: "#ffac16",
  blame: "#1e4183",
  decide: "#c01613",
  agent: "#ddd5c6",
  broken: "#d3170f",
};

type Stitch = "knit" | "rib" | "rope" | "cord" | "quilt" | "leather" | "felt";

const random = (i: number) => {
  const s = Math.sin(i * 127.1 + 3.7) * 43758.5;
  return s - Math.floor(s);
};
const table = Float64Array.from({ length: 70_000 }, (_, i) => random(i)); // Much faster to read.
export const noise = (i: number) => table[i] ?? random(i);

/** Soft random hills that repeat without a visible edge. `cells` is how many fit in one tile. */
export function hills(x: number, y: number, cells: number) {
  const [left, low] = [Math.floor(x * cells), Math.floor(y * cells)];
  const ease = (t: number) => t * t * (3 - 2 * t);
  const [dx, dy] = [ease(x * cells - left), ease(y * cells - low)];
  const at = (i: number, j: number) => noise((i % cells) + (j % cells) * 57 + cells * 911);
  const bottom = at(left, low) * (1 - dx) + at(left + 1, low) * dx;
  const top = at(left, low + 1) * (1 - dx) + at(left + 1, low + 1) * dx;
  return bottom * (1 - dy) + top * dy;
}

/** How far a place is from the edge between two random cells, as in cracked leather. */
function cracks(x: number, y: number, cells: number) {
  let [first, second] = [9, 9];
  const [left, low] = [Math.floor(x * cells), Math.floor(y * cells)];
  for (let i = left - 1; i <= left + 1; i++) {
    for (let j = low - 1; j <= low + 1; j++) {
      const seed = ((i + cells) % cells) + ((j + cells) % cells) * 61 + cells * 313;
      const [dx, dy] = [i + noise(seed) - x * cells, j + noise(seed + 7000) - y * cells];
      const far = Math.sqrt(dx * dx + dy * dy);
      if (far < first) [first, second] = [far, first];
      else if (far < second) second = far;
    }
  }
  return second - first;
}

/** How high the wool is at a place in one repeating stitch, from 0 to 1. */
function heightOf(stitch: Stitch, x: number, y: number) {
  if (stitch === "rib") {
    const rib = Math.abs(Math.sin(x * Math.PI * 2)) ** 0.6;
    return rib * (0.82 + 0.18 * Math.sin((y * 4 + x * 2) * Math.PI * 2));
  }
  if (stitch === "cord") return Math.abs(Math.sin(y * Math.PI)) ** 0.55;
  if (stitch === "leather")
    return (
      0.55 * Math.min(1, cracks(x, y, 6) * 4) +
      0.3 * Math.min(1, cracks(x, y, 13) * 4) +
      0.15 * hills(x, y, 60)
    );
  // Thin wandering lines, pressed into the cloth: where the hills cross certain heights.
  const line = (cells: number, levels: number) =>
    Math.min(1, Math.abs(Math.sin(hills(x, y, cells) * levels * Math.PI)) * 2.2);
  if (stitch === "quilt")
    return 0.4 * Math.min(1, cracks(x, y, 7) * 9) + 0.45 * line(9, 3) + 0.15 * hills(x, y, 60);
  if (stitch === "felt") return 0.65 * line(13, 3) + 0.35 * hills(x, y, 70);
  if (stitch === "rope") return Math.abs(Math.sin((x + y) * Math.PI)) ** 0.7;
  let best = 0;
  // A knit stitch is a V: two leaning ovals. Neighbours above and below overlap.
  for (const side of [-1, 1]) {
    for (const row of [-1, 0, 1]) {
      const dx = x - 0.5 - side * 0.25;
      const dy = y - 0.5 - row;
      const along = dy * 0.86 - side * dx * 0.5;
      const across = dx * 0.86 + side * dy * 0.5;
      const d = (along / 0.8) ** 2 + (across / 0.23) ** 2;
      if (d < 1) best = Math.max(best, Math.sqrt(1 - d) * (1 - 0.18 * (along + 0.5)));
    }
  }
  return Math.max(0.45, best) * Math.abs(Math.sin(x * Math.PI)) ** 0.6; // A gap between two columns.
}

const cache = new Map<Stitch, [THREE.DataTexture, THREE.DataTexture]>();

function stitchTextures(stitch: Stitch) {
  const known = cache.get(stitch);
  if (known) return known;
  const low = {
    knit: 160,
    rib: 148,
    rope: 148,
    cord: 150,
    quilt: 222,
    leather: 185,
    felt: 225,
  }[stitch];
  const size = 256;
  const bump = new Uint8Array(size * size * 4);
  const shade = new Uint8Array(size * size * 4);
  for (let i = 0; i < size * size; i++) {
    const x = (i % size) / size;
    const y = Math.floor(i / size) / size;
    const height = Math.min(1, heightOf(stitch, x, y) + (noise(i) - 0.5) * 0.12);
    const level = Math.max(0, height) * 255;
    const light = low + Math.max(0, height) * (255 - low);
    bump.set([level, level, level, 255], i * 4);
    shade.set([light, light, light, 255], i * 4);
  }
  const made = [bump, shade].map((data, i) => {
    const texture = new THREE.DataTexture(data, size, size);
    texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
    texture.magFilter = THREE.LinearFilter;
    texture.minFilter = THREE.LinearMipmapLinearFilter;
    texture.generateMipmaps = true;
    texture.anisotropy = 8;
    if (i === 1) texture.colorSpace = THREE.SRGBColorSpace;
    texture.needsUpdate = true;
    return texture;
  }) as [THREE.DataTexture, THREE.DataTexture];
  cache.set(stitch, made);
  return made;
}

/** Short loose fibres on a cloth, as on real wool. They catch the light at the edges. */
function fuzz(cloth: THREE.Mesh, density: number, length: number) {
  const shape = cloth.geometry;
  const [at, facing, light] = [
    shape.attributes.position,
    shape.attributes.normal,
    shape.attributes.color,
  ];
  const corner = (i: number) => (shape.index ? shape.index.getX(i) : i);
  const [a, b, c, n, tip, side] = Array.from({ length: 6 }, () => new THREE.Vector3());
  const position: number[] = [];
  const normal: number[] = [];
  const colour: number[] = [];
  let left = 0;
  for (let i = 0; i < (shape.index?.count ?? at.count); i += 3) {
    const [ia, ib, ic] = [corner(i), corner(i + 1), corner(i + 2)];
    a.fromBufferAttribute(at, ia);
    b.fromBufferAttribute(at, ib).sub(a);
    c.fromBufferAttribute(at, ic).sub(a);
    left += side.crossVectors(b, c).length() * 0.5 * density;
    for (; left > 0; left--) {
      const k = position.length;
      let [u, v] = [noise(k % 69_001), noise((k + 7) % 69_001)];
      if (u + v > 1) [u, v] = [1 - u, 1 - v];
      n.fromBufferAttribute(facing, ia);
      const root = a.clone().addScaledVector(b, u).addScaledVector(c, v);
      const long = length * (0.4 + noise((k + 13) % 69_001));
      tip
        .set(noise((k + 1) % 69_001), noise((k + 2) % 69_001), noise((k + 3) % 69_001))
        .subScalar(0.5);
      tip
        .multiplyScalar(long * 1.7)
        .addScaledVector(n, long)
        .add(root);
      side.set(noise((k + 4) % 69_001) - 0.5, noise((k + 5) % 69_001) - 0.5, 0.1).setLength(0.0026);
      const [one, two] = [root.clone().add(side), root.sub(side)];
      for (const p of [one, two, tip, two, one, tip]) {
        position.push(p.x, p.y, p.z);
        normal.push(n.x, n.y, n.z);
        const level = light ? light.getX(ia) : 1;
        colour.push(level, level, level);
      }
    }
  }
  const hair = new THREE.BufferGeometry();
  hair.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  hair.setAttribute("normal", new THREE.Float32BufferAttribute(normal, 3));
  hair.setAttribute("color", new THREE.Float32BufferAttribute(colour, 3));
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1 });
  material.envMapIntensity = 0.35;
  material.color.copy((cloth.material as THREE.MeshStandardMaterial).color);
  material.color.lerp(new THREE.Color("#ffffff"), 0.1);
  const fibres = new THREE.Mesh(hair, material);
  fibres.receiveShadow = true;
  cloth.add(fibres);
}

export function wool(colour: string, stitch: Stitch, across: number, up: number) {
  const [bump, shade] = stitchTextures(stitch).map((texture) => {
    const copy = texture.clone();
    copy.repeat.set(across, up);
    copy.needsUpdate = true;
    return copy;
  });
  return new THREE.MeshPhysicalMaterial({
    name: "cloth",
    color: colour,
    map: shade,
    bumpMap: bump,
    bumpScale: { felt: 0.9, quilt: 0.8, leather: 2, knit: 3, rib: 3, rope: 3, cord: 3 }[stitch],
    roughness: 1,
    sheen: 0.35,
    envMapIntensity: 0.35,
    sheenRoughness: 0.75,
    sheenColor: new THREE.Color(colour).lerp(new THREE.Color("#ffffff"), 0.4),
  });
}

export function solid(
  geometry: THREE.BufferGeometry,
  material: THREE.Material,
  x = 0,
  y = 0,
  z = 0,
) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(x, y, z);
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

/** A turned shape. Its texture position is measured along the outline, so nothing is stretched. */
function lathe(outline: [number, number][]) {
  const line = new THREE.SplineCurve(outline.map(([x, y]) => new THREE.Vector2(x, y))).getPoints(
    60,
  );
  const shape = new THREE.LatheGeometry(line, 72);
  const lengths = line.map(() => 0);
  for (let i = 1; i < line.length; i++)
    lengths[i] = lengths[i - 1] + line[i].distanceTo(line[i - 1]);
  const { uv } = shape.attributes;
  for (let i = 0; i < uv.count; i++) uv.setY(i, lengths[i % line.length]);
  return shape;
}

const black = () =>
  new THREE.MeshPhysicalMaterial({ color: "#020203", roughness: 0.1, envMapIntensity: 0.35 });

function addEyes(body: THREE.Group, x: number, y: number, z: number, gap = 0.17, size = 0.085) {
  for (const side of [-1, 1]) {
    const eye = solid(new THREE.SphereGeometry(size, 24, 18), black(), x + side * gap, y, z);
    eye.name = "eye";
    eye.receiveShadow = false;
    body.add(eye);
  }
}

type Spot = [number, number, number];
const spline = (spots: Spot[], closed = false) =>
  new THREE.CatmullRomCurve3(
    spots.map((spot) => new THREE.Vector3(...spot)),
    closed,
    "centripetal",
  );

/** A bent sheet: `point` gives the place and the texture position for i and j from 0 to 1. */
export function sheet(
  rows: number,
  columns: number,
  point: (i: number, j: number) => [THREE.Vector3, number, number],
  closed = false,
) {
  const position: number[] = [];
  const uv: number[] = [];
  const index: number[] = [];
  for (let i = 0; i <= rows; i++) {
    for (let j = 0; j <= columns; j++) {
      const [place, u, v] = point(i / rows, j / columns);
      position.push(place.x, place.y, place.z);
      uv.push(u, v);
      if (i === rows || j === columns) continue;
      const a = i * (columns + 1) + j;
      const b = a + columns + 1;
      index.push(a, b, a + 1, b, b + 1, a + 1);
    }
  }
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  shape.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  shape.setIndex(index);
  shape.computeVertexNormals();
  if (!closed) return shape;
  // The first and the last column are the same line, so they need the same light.
  const normal = shape.attributes.normal;
  const [one, two] = [new THREE.Vector3(), new THREE.Vector3()];
  for (let i = 0; i <= rows; i++) {
    const [a, b] = [i * (columns + 1), i * (columns + 1) + columns];
    one.fromBufferAttribute(normal, a).add(two.fromBufferAttribute(normal, b)).normalize();
    normal.setXYZ(a, one.x, one.y, one.z);
    normal.setXYZ(b, one.x, one.y, one.z);
  }
  return shape;
}

/** Darker towards the ground, like the shade under a real toy. `foot` is the light at the bottom. */
function shaded(shape: THREE.BufferGeometry, material: THREE.Material, foot = 0.62) {
  const at = shape.attributes.position;
  const light: number[] = [];
  for (let i = 0; i < at.count; i++) {
    const level = foot + (1 - foot) * Math.max(0, Math.min(1, at.getY(i) / 1.2));
    light.push(level, level, level);
  }
  shape.setAttribute("color", new THREE.Float32BufferAttribute(light, 3));
  material.vertexColors = true;
  return solid(shape, material);
}

/** A row of short sewing stitches along a closed line. */
function sewn(line: (t: number) => THREE.Vector3, count: number, colour: string) {
  const thread = new THREE.MeshStandardMaterial({ color: colour, roughness: 1 });
  const row = new THREE.InstancedMesh(new THREE.CapsuleGeometry(0.009, 0.04, 2, 6), thread, count);
  const up = new THREE.Vector3(0, 1, 0);
  const place = new THREE.Object3D();
  for (let i = 0; i < count; i++) {
    const way = line((i + 0.5) / count).sub(line(i / count));
    place.position.copy(line(i / count));
    place.quaternion.setFromUnitVectors(up, way.normalize());
    place.updateMatrix();
    row.setMatrixAt(i, place.matrix);
  }
  return row;
}

/** An arch of padded ribs: a start and an end, with the whole run between them. */
function record(body: THREE.Group, colour: string) {
  const [wide, high] = [0.84, 1.46];
  const soft = (v: number) => Math.sign(v) * Math.abs(v) ** 0.72;
  // `turn` goes around the padded arch: 0 is outside, a quarter is the front.
  const place = (t: number, turn: number) => {
    const angle = Math.PI * (1 - t);
    const out = new THREE.Vector3(Math.cos(angle) * high, Math.sin(angle) * wide, 0).normalize();
    const side = 0.41 * soft(Math.cos(turn));
    const [x, y] = [Math.cos(angle), Math.sin(angle)].map(
      (v) => Math.sign(v) * Math.abs(v) ** 0.86,
    );
    return new THREE.Vector3(x * wide, y * high, 0)
      .addScaledVector(out, side)
      .setZ(0.45 * soft(Math.sin(turn)));
  };
  const edge = 0.7;
  const front = sheet(140, 90, (i, j) => {
    const p = place(i, -edge - j * (Math.PI * 2 - edge * 2));
    // The ribs stand upright on the left and lean over towards the right.
    const lean = 0.3 * Math.max(0, p.y - 0.5) * (0.35 + 0.65 * Math.min(1, Math.max(0, p.x + 0.9)));
    return [p, 0.5 * p.y, (p.x - lean) * 10.5];
  });
  const strip = sheet(140, 24, (i, j) => [place(i, edge * (1 - j * 2)), j, i * 46]);
  const arch = new THREE.Group();
  for (const part of [front, strip]) {
    arch.add(shaded(part, wool(colour, "cord", 1, 1), 0.7));
  }
  const seam = spline(
    Array.from({ length: 40 }, (_, i) => {
      const p = place(i / 39, edge);
      return [p.x, p.y, p.z];
    }),
  );
  const thread = wool(colour, "cord", 60, 1);
  thread.color.multiplyScalar(0.9);
  arch.add(solid(new THREE.TubeGeometry(seam, 160, 0.022, 8), thread));
  arch.rotation.y = -0.24;
  body.add(arch);
  addEyes(body, 0.02, 1.48, 0.52, 0.105, 0.064);
}

/** A quilted pyramid, like the play sign: it plays the same run again. */
function replay(body: THREE.Group, colour: string) {
  const middle = new THREE.Vector3(0, 0.62, 0);
  // Each side is a flat wall: the way it looks and how far it is from the middle.
  const walls = [
    { way: new THREE.Vector3(0.3, 0.42, 0.86), far: 0.6 },
    { way: new THREE.Vector3(-0.86, 0.5, 0.42), far: 0.6 },
    { way: new THREE.Vector3(0.62, 0.52, -0.6), far: 0.64 },
    { way: new THREE.Vector3(-0.35, 0.5, -0.8), far: 0.64 },
    { way: new THREE.Vector3(0, -1, 0), far: 0.62 },
  ].map(({ way, far }) => ({ way: way.normalize(), far }));
  const groove = (distance: number, width: number) => Math.exp(-((distance / width) ** 2));
  const shape = sheet(
    160,
    210,
    (i, j) => {
      const [down, around] = [i * Math.PI, j * Math.PI * 2 + Math.PI];
      const way = new THREE.Vector3(
        Math.sin(down) * Math.sin(around),
        Math.cos(down),
        Math.sin(down) * Math.cos(around),
      );
      const near = walls.map((wall) => Math.max(0, way.dot(wall.way) / wall.far));
      const size = 1 / Math.sqrt(Math.sqrt(near.reduce((sum, v) => sum + v * v * v * v, 0)));
      const p = way.clone().multiplyScalar(size);
      const face = near.indexOf(Math.max(...near));
      const across = new THREE.Vector3(walls[face].way.z, 0, -walls[face].way.x).normalize();
      const u = p.dot(across);
      const bend = face === 1 ? 0.25 * u : -0.2 * (u + 0.1);
      let dent = 0;
      if (face < 4) {
        dent += 0.055 * groove(p.y - 0.42 - bend, 0.026) + 0.055 * groove(p.y - 0.02 - bend, 0.026);
      }
      dent += 0.1 * groove((near[0] - near[1]) * size, 0.05) * Math.min(1, near[0]);
      // Small pleats on the upper half of the narrow side.
      if (face === 1 && p.y > 0) dent += 0.008 * (1 + Math.sin(p.y * 55 + u * 20));
      p.multiplyScalar(1.06 - dent);
      if (p.y > 0) p.y *= 1.22;
      p.add(middle);
      return [p, u * 1.1, p.y * 1.1];
    },
    true,
  );
  const pillow = shaded(shape, wool(colour, "quilt", 1.5, 1.5), 0.7);
  pillow.rotation.y = 0.16;
  pillow.scale.set(0.92, 0.96, 0.92);
  body.add(pillow);
  addEyes(body, 0.22, 0.81, 0.58, 0.1, 0.064);
}

/** A knitted toy with a head, two arms and two feet: five parts to put next to each other. */
function compare(body: THREE.Group, colour: string) {
  const middle = new THREE.Vector3(0, 0.98, 0);
  const balls = [
    [0, 0.98, 0.5],
    [0.05, 1.3, 0.41],
    [0.05, 1.56, 0.42],
    [-0.68, 1.03, 0.38],
    [-0.36, 1.0, 0.36],
    [0.66, 0.92, 0.36],
    [-0.5, 0.39, 0.38],
    [0.5, 0.37, 0.36],
  ];
  /** Below zero inside the toy. The parts melt together where they meet. */
  const outside = (x: number, y: number, z: number) => {
    let all = 9;
    for (const [bx, by, size] of balls) {
      const one = Math.sqrt((x - bx) ** 2 + (y - by) ** 2 + (z * 1.08) ** 2) - size;
      const mix = Math.max(0, 0.16 - Math.abs(all - one)) / 0.16;
      all = Math.min(all, one) - mix * mix * 0.04;
    }
    return all;
  };
  const lengths: number[] = [];
  const before: THREE.Vector3[] = [];
  const shape = sheet(
    120,
    180,
    (i, j) => {
      const [turn, angle] = [i * Math.PI, j * Math.PI * 2 + Math.PI / 2];
      const [x, y, z] = [
        Math.sin(turn) * Math.cos(angle),
        Math.sin(turn) * Math.sin(angle),
        Math.cos(turn),
      ];
      let far = 0.3;
      for (let step = 0; step < 48; step++) {
        const gap = outside(middle.x + x * far, middle.y + y * far, z * far);
        if (gap > -0.001) break;
        far -= gap * 0.9;
      }
      const p = new THREE.Vector3(x, y, z).multiplyScalar(far).add(middle);
      // The wool is laid from the front to the back, so it is not stretched at the sides.
      const column = Math.round(j * 180);
      lengths[column] = i ? lengths[column] + before[column].distanceTo(p) : 0;
      before[column] = p;
      return [p, Math.cos(angle) * lengths[column], Math.sin(angle) * lengths[column]];
    },
    true,
  );
  body.add(shaded(shape, wool(colour, "knit", 11, 9), 0.72));
  addEyes(body, 0.09, 1.08, 0.55, 0.1, 0.066);
}

/** The strap gets tighter on the right, so that it ends under the flap. */
const tight = (x: number) => 1 - 0.2 * Math.max(0, Math.min(1, (x - 0.4) / 0.15));

/** A leather column with a slanted strap and a flap. */
function blame(body: THREE.Group, colour: string) {
  const column: [number, number][] = [
    [0.02, 0],
    [0.52, 0],
    [0.63, 0.06],
    [0.65, 0.2],
    [0.62, 1.2],
    [0.6, 2.14],
    [0.56, 2.28],
    [0.42, 2.35],
    [0.02, 2.37],
  ];
  body.add(shaded(lathe(column), wool(colour, "leather", 5, 1.35), 0.72));
  const slant = (x: number) => 1.1 + 0.28 * x;
  const strap = lathe([
    [0.58, 0],
    [0.7, 0.01],
    [0.725, 0.06],
    [0.72, 0.4],
    [0.695, 0.45],
    [0.58, 0.46],
  ]);
  const at = strap.attributes.position;
  for (let i = 0; i < at.count; i++) {
    const x = at.getX(i);
    at.setXYZ(i, x * tight(x), at.getY(i) - 0.23 + slant(x), at.getZ(i) * tight(x));
  }
  strap.computeVertexNormals();
  body.add(shaded(strap, wool(colour, "leather", 5, 1.35), 0.8));
  const flap = solid(
    new RoundedBoxGeometry(0.5, 0.88, 0.13, 6, 0.055),
    wool(colour, "leather", 0.68, 1.2),
    0.5,
    1.28,
    0.6,
  );
  flap.rotation.set(0, 0.42, 0.04);
  body.add(flap);
  const ring = (size: number, y: number, lean: number) => (t: number) => {
    const [x, z] = [Math.sin(t * Math.PI * 2) * size, Math.cos(t * Math.PI * 2) * size];
    const near = lean ? tight(x) : 1;
    return new THREE.Vector3(x * near, y + lean * x, z * near);
  };
  const thread = "#16305f";
  body.add(sewn(ring(0.588, 2.2, 0), 56, thread));
  body.add(sewn(ring(0.728, 0.93, 0.28), 66, thread), sewn(ring(0.728, 1.27, 0.28), 66, thread));
  addEyes(body, -0.12, 1.88, 0.6, 0.125, 0.064);
}

/** A thick felt band between two lines, with round edges. */
function felt(one: Spot[], two: Spot[], colour: string, closed = false) {
  const [low, high] = [spline(one, closed), spline(two, closed)];
  const thick = 0.038;
  const ends = 0.06;
  const length = low.getLength();
  // Every place along the band is needed for a whole row, so it is worked out once.
  const rows = 110;
  const steps = Array.from({ length: rows + 1 }, (_, i) => {
    const t = closed ? (i / rows) % 1 : i / rows;
    const [a, b] = [low.getPoint(t), high.getPoint(t)];
    const width = b.clone().sub(a);
    const along = low.getTangent(t).add(high.getTangent(t));
    return { a, width, wide: width.length(), out: along.cross(width).normalize() };
  });
  const shape = sheet(rows, 40, (i, j) => {
    const { a, width, wide, out } = steps[Math.round(i * rows)];
    // j runs up the outer side, around the edge and down the inner side.
    const angle = j * Math.PI * 2;
    const level = 0.5 - 0.5 * Math.sign(Math.cos(angle)) * Math.abs(Math.cos(angle)) ** 0.8;
    const bulge = Math.sin(angle);
    const depth = thick * Math.sign(bulge) * Math.min(1, Math.abs(bulge) / (ends * 6)) ** 0.5;
    const p = a.clone().addScaledVector(width, level).addScaledVector(out, depth);
    return [p, i * length, level * wide];
  });
  return shaded(shape, wool(colour, "felt", 1.3, 1.3), 0.72);
}

/** Felt wrapped around a camera eye: it looks closely and gives the verdict. */
function decide(body: THREE.Group, colour: string) {
  const base: [number, number][] = [
    [0.02, 0],
    [0.78, 0],
    [0.86, 0.05],
    [0.85, 0.14],
    [0.7, 0.55],
    [0.55, 0.95],
    [0.42, 1.3],
    [0.02, 1.35],
  ];
  body.add(shaded(lathe(base), wool(colour, "felt", 6, 1.3), 0.72));
  const inside = new THREE.MeshStandardMaterial({ color: "#4a0605", roughness: 1 });
  const neck = solid(new THREE.SphereGeometry(0.42, 32, 24), inside, 0.36, 1.58, 0);
  body.add(neck);
  // The skirt: high in front, pointed on the right, and rolled open on the left.
  body.add(
    felt(
      [
        [0.84, 0.9, -0.05],
        [0.74, 0.8, 0.4],
        [0.4, 0.76, 0.76],
        [0, 0.8, 0.86],
        [-0.45, 0.8, 0.82],
        [-0.82, 0.55, 0.68],
        [-1.06, 0.25, 0.25],
        [-0.94, 0.12, -0.35],
        [-0.3, 0.4, -0.8],
        [0.6, 0.7, -0.6],
      ],
      [
        [0.76, 1.05, -0.05],
        [0.68, 1.14, 0.3],
        [0.42, 1.35, 0.52],
        [0, 1.52, 0.5],
        [-0.36, 1.32, 0.42],
        [-0.66, 1.06, 0.25],
        [-0.8, 0.9, -0.1],
        [-0.66, 0.95, -0.42],
        [-0.15, 1.1, -0.58],
        [0.58, 1.08, -0.42],
      ],
      colour,
      true,
    ),
  );
  // The hood: a tall band on the left that gets narrow above the eye.
  body.add(
    felt(
      [
        [0.78, 1.74, 0.2],
        [0.5, 1.84, 0.56],
        [0.1, 1.6, 0.72],
        [-0.35, 1.26, 0.62],
        [-0.72, 1.08, 0.15],
        [-0.55, 1.2, -0.35],
        [0, 1.35, -0.52],
      ],
      [
        [0.8, 1.8, 0.18],
        [0.52, 1.94, 0.5],
        [0.1, 1.98, 0.64],
        [-0.42, 1.98, 0.54],
        [-0.82, 2.04, 0.08],
        [-0.6, 2.26, -0.36],
        [-0.1, 2.44, -0.44],
      ],
      colour,
    ),
  );
  // Its other end comes from the back, over the top and down to the front.
  body.add(
    felt(
      [
        [0, 1.35, -0.52],
        [0.55, 1.5, -0.42],
        [0.8, 1.78, 0],
        [0.68, 1.84, 0.4],
      ],
      [
        [-0.1, 2.44, -0.44],
        [0.2, 2.52, -0.2],
        [0.08, 2.3, 0.2],
        [-0.36, 1.96, 0.5],
      ],
      colour,
    ),
  );
  // The lip on the right of the eye.
  body.add(
    felt(
      [
        [0.73, 1.79, 0],
        [0.81, 1.62, -0.05],
        [0.68, 1.36, -0.05],
        [0.4, 1.2, 0],
      ],
      [
        [0.64, 1.81, 0.4],
        [0.74, 1.64, 0.45],
        [0.64, 1.42, 0.5],
        [0.4, 1.28, 0.55],
      ],
      colour,
    ),
  );
  body.add(lens(0.36, 1.58, 0.5, 0.235));
}

function lens(x: number, y: number, z: number, size: number) {
  const all = new THREE.Group();
  const metal = new THREE.MeshPhysicalMaterial({
    color: "#0b0b0d",
    roughness: 0.32,
    metalness: 0.4,
    envMapIntensity: 0.6,
  });
  const barrel = solid(new THREE.CylinderGeometry(size, size, 0.3, 48), metal, 0, 0, -0.17);
  barrel.rotation.x = Math.PI / 2;
  all.add(barrel);
  for (const [ring, thick] of [
    [0.93, 0.07],
    [0.74, 0.05],
    [0.56, 0.05],
  ]) {
    all.add(solid(new THREE.TorusGeometry(size * ring, size * thick, 12, 56), metal));
  }
  const glass = solid(new THREE.SphereGeometry(size * 0.52, 32, 20), black(), 0, 0, -0.03);
  glass.scale.z = 0.6;
  all.add(glass);
  all.position.set(x, y, z);
  all.rotation.set(-0.05, 0.12, 0);
  return all;
}

function pompom(colour: string, size: number, x: number, y: number) {
  const threads = 900;
  const ball = new THREE.InstancedMesh(
    new THREE.CapsuleGeometry(0.016, size * 0.62, 2, 5),
    new THREE.MeshStandardMaterial({ color: colour, roughness: 1 }),
    threads,
  );
  const up = new THREE.Vector3(0, 1, 0);
  const place = new THREE.Object3D();
  for (let i = 0; i < threads; i++) {
    const height = 1 - (2 * (i + 0.5)) / threads;
    const round = Math.sqrt(1 - height * height);
    const way = new THREE.Vector3(Math.cos(i * 2.4) * round, height, Math.sin(i * 2.4) * round);
    place.position.copy(way).multiplyScalar(size * (0.62 + noise(i) * 0.12));
    place.quaternion.setFromUnitVectors(up, way);
    place.updateMatrix();
    ball.setMatrixAt(i, place.matrix);
  }
  ball.position.set(x, y, 0);
  ball.castShadow = ball.receiveShadow = true;
  return ball;
}

/** The agent that is being tested: a small robot. */
function agent(body: THREE.Group, colour: string) {
  const cloth = wool(colour, "knit", 11, 9);
  body.add(solid(new RoundedBoxGeometry(1.5, 1.2, 1.1, 8, 0.3), cloth, 0, 1.0));
  for (const side of [-1, 1]) {
    const leg = solid(new THREE.CapsuleGeometry(0.17, 0.25, 8, 24), wool(colour, "rib", 6, 3));
    leg.position.set(side * 0.4, 0.28, 0.05);
    const arm = solid(new THREE.CapsuleGeometry(0.13, 0.34, 8, 24), wool(colour, "rib", 6, 3));
    arm.position.set(side * 0.86, 0.95, 0.1);
    arm.rotation.z = side * 0.35;
    body.add(leg, arm);
  }
  const face = solid(
    new RoundedBoxGeometry(1.08, 0.56, 0.1, 6, 0.05),
    wool("#2a2b30", "knit", 10, 6),
    0,
    1.1,
    0.54,
  );
  body.add(face, solid(new THREE.CapsuleGeometry(0.035, 0.3, 6, 12), cloth, 0, 1.72));
  body.add(pompom(colour, 0.17, 0, 1.98));
  const light = new THREE.MeshStandardMaterial({ color: "#ffffff", emissive: "#ffffff" });
  light.emissiveIntensity = 0.5;
  for (const side of [-1, 1]) {
    const eye = solid(new THREE.SphereGeometry(0.075, 20, 16), light, side * 0.2, 1.12, 0.6);
    eye.name = "eye";
    body.add(eye);
  }
}

const SHAPES = { record, replay, compare, blame, decide, agent, broken: agent };

/** Stands on y = 0, about 2 high, and looks along z. */
export function character(name: Name): THREE.Group {
  const body = new THREE.Group();
  SHAPES[name](body, COLOURS[name]);
  if (name !== "agent" && name !== "broken") {
    const cloths: THREE.Mesh[] = [];
    body.traverse((part) => {
      if (part instanceof THREE.Mesh && part.material.name === "cloth") cloths.push(part);
    });
    for (const cloth of cloths) fuzz(cloth, 1500, 0.0115);
  }
  if (name === "broken") {
    body.rotation.z = -1.42;
    body.position.set(-0.95, 0.85, 0);
  }
  return body;
}

export function rose(tint: string) {
  const flower = new THREE.Group();
  const petal = new THREE.SphereGeometry(0.1, 14, 10);
  const colour = new THREE.Color(tint);
  for (let i = 0; i < 16; i++) {
    const out = 0.018 * i ** 0.85;
    const material = new THREE.MeshStandardMaterial({ roughness: 0.9 });
    material.color.copy(colour).multiplyScalar(0.72 + i * 0.022);
    const part = solid(petal, material);
    part.position.set(Math.cos(i * 2.4) * out, Math.sin(i * 2.4) * out, 0.1 - i * 0.008);
    part.scale.set(0.95, 0.75, 0.42);
    part.rotation.set(0.5 * Math.sin(i * 2.4), -0.5 * Math.cos(i * 2.4), i * 2.4 + Math.PI / 2);
    flower.add(part);
  }
  flower.scale.setScalar(1.2);
  return flower;
}

export function daisy() {
  const flower = new THREE.Group();
  const white = new THREE.MeshStandardMaterial({ color: "#fffdf6", roughness: 0.9 });
  const petal = new THREE.SphereGeometry(0.055, 10, 8);
  for (let i = 0; i < 9; i++) {
    const angle = (i / 9) * Math.PI * 2;
    const part = solid(petal, white, Math.cos(angle) * 0.09, Math.sin(angle) * 0.09);
    part.scale.set(1.35, 0.62, 0.4);
    part.rotation.z = angle;
    flower.add(part);
  }
  const middle = new THREE.MeshStandardMaterial({ color: "#f2b632", roughness: 1 });
  flower.add(solid(new THREE.SphereGeometry(0.05, 12, 10), middle, 0, 0, 0.02));
  return flower;
}
