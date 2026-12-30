/**
 * Makes the still pictures in public/crew from the 3D characters:
 *   node scripts/stills.mjs
 * Run it again after a change in lib/characters.ts, lib/hill.ts or lib/stage.ts.
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { stripTypeScriptTypes } from "node:module";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const web = fileURLToPath(new URL("..", import.meta.url));
const site = "http://stills.test";
const wanted = process.argv.slice(2);
const pictures = {
  hill: 1200,
  record: 480,
  replay: 480,
  compare: 480,
  blame: 480,
  decide: 480,
  agent: 640,
  broken: 640,
};
const imports = {
  three: "/node_modules/three/build/three.module.js",
  "three/examples/": "/node_modules/three/examples/",
};

/** The browser gets the files straight from this folder, without a server. */
function answer(route) {
  const { pathname } = new URL(route.request().url());
  if (pathname === "/") {
    const map = `<script type="importmap">${JSON.stringify({ imports })}</script>`;
    return route.fulfill({ contentType: "text/html", body: map });
  }
  const typed = pathname.startsWith("/lib/");
  const file = readFileSync(`${web}${pathname}${typed ? ".ts" : ""}`, "utf8");
  const body = typed ? stripTypeScriptTypes(file) : file;
  return route.fulfill({ contentType: "text/javascript", body });
}

const browser = await chromium.launch({
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});
const page = await browser.newPage();
page.on("console", (message) => message.type() === "error" && console.error(message.text()));
await page.route(`${site}/**`, answer);
await page.goto(site);
mkdirSync(`${web}public/crew`, { recursive: true });
for (const [name, size] of Object.entries(pictures)) {
  if (wanted.length && !wanted.includes(name)) continue;
  const picture = await page.evaluate(
    async ([name, size]) => (await import("/lib/stage")).takeStill(name, size),
    [name, size],
  );
  const bytes = Buffer.from(picture.split(",")[1], "base64");
  writeFileSync(`${web}public/crew/${name}.webp`, bytes);
  console.log(`${name}.webp`, Math.round(bytes.length / 1024), "KB");
}
await browser.close();
