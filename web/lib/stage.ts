/** Lights and camera for the still pictures. lib/characters.ts makes the characters. */
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { hill } from "./hill";
import { character, type Name } from "./characters";

const FIELD = 20;

function openStage(canvas: HTMLCanvasElement) {
  const context = canvas.getContext("webgl2", {
    antialias: true,
    alpha: true,
    powerPreference: "high-performance",
  });
  if (!context) throw new Error("This device has no 3D");
  const renderer = new THREE.WebGLRenderer({ canvas, context, alpha: true });
  renderer.toneMapping = THREE.NoToneMapping; // The others make the colours paler.
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap; // This one can have a soft edge.
  const scene = new THREE.Scene();
  const room = new THREE.PMREMGenerator(renderer);
  scene.environment = room.fromScene(new RoomEnvironment(renderer), 0.04).texture;
  room.dispose();
  const sun = new THREE.DirectionalLight("#fff1dc", 2.35);
  sun.position.set(-3, 8.5, 8);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 1024);
  sun.shadow.radius = 7;
  sun.shadow.normalBias = 0.03;
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 4, bottom: -4, near: 1, far: 22 });
  scene.add(sun, new THREE.HemisphereLight("#fffaf2", "#8d7f66", 0.75));
  return { renderer, scene, sun };
}

/** One still picture with a transparent background. Used by scripts/stills.mjs. */
export async function takeStill(what: Name | "hill", pixels: number) {
  const canvas = document.createElement("canvas");
  const { renderer, scene, sun } = openStage(canvas);
  let camera: THREE.PerspectiveCamera;
  let ratio = 1;
  if (what === "hill") {
    ratio = 0.42;
    scene.add(hill(8));
    camera = new THREE.PerspectiveCamera(FIELD, 1 / ratio, 0.5, 80);
    camera.position.set(0, 1.2, 9.6);
    camera.lookAt(0, 0.6, 0);
  } else {
    sun.position.set(-2.4, 9, 5); // A short shadow, so that the picture doesn't cut it off.
    const body = character(what);
    const turned = new THREE.Group();
    turned.add(body);
    turned.rotation.y = -0.22;
    scene.add(turned);
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(20, 20),
      new THREE.ShadowMaterial({ opacity: 0.2 }),
    );
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    scene.add(floor);
    camera = new THREE.PerspectiveCamera(FIELD, 1, 0.5, 80);
    camera.position.set(0, 2.2, 9.2);
    camera.lookAt(0, 1.1, 0);
  }
  renderer.setSize(pixels, Math.round(pixels * ratio), false);
  renderer.render(scene, camera);
  const picture = canvas.toDataURL("image/webp", 0.86);
  renderer.dispose();
  return picture;
}
