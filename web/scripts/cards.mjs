/**
 * Makes the pictures that appear when someone shares a page:
 *   node scripts/cards.mjs
 * They hold no results, so a number on them can never be out of date.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const web = fileURLToPath(new URL("..", import.meta.url));
const site = "http://cards.test";
const CARDS = {
  ".": ["Know which edit<br>broke your agent.", ["record", "replay", "compare", "blame", "decide"]],
  "how-it-works": [
    "Five helpers.<br>One answer.",
    ["record", "replay", "compare", "decide", "blame"],
  ],
  playground: ["Find the<br>guilty edit.", ["agent", "blame", "broken"]],
  benchmark: ["How often is<br>Caveat right?", ["compare", "decide"]],
  "get-started": ["Your first<br>real test.", ["agent", "record"]],
};
const page = ([title, crew]) => `<!doctype html><style>
  @font-face { font-family: Inter; font-weight: 100 900; src: url(/node_modules/@fontsource-variable/inter/files/inter-latin-opsz-normal.woff2); }
  body { margin: 0; width: 1200px; height: 630px; overflow: hidden; position: relative;
    background: linear-gradient(165deg, #fdf9f7 40%, #ffd3c8); color: #1d1d1d; font-family: Inter; }
  h1 { margin: 0; padding: 62px 64px; font-size: 116px; font-weight: 750; letter-spacing: -.055em; line-height: .96; }
  b { position: absolute; right: 64px; top: 62px; padding: 10px 26px 14px; border-radius: 26px; background: #1d1d1d; color: #fff;
    font-size: 34px; font-weight: 800; letter-spacing: -.055em; }
  div { position: absolute; right: 40px; bottom: -18px; display: flex; }
  img { height: 258px; margin-left: -34px; }
</style><h1>${title}</h1><b>caveat</b><div>${crew.map((who) => `<img src="/public/crew/${who}.webp">`).join("")}</div>`;

const browser = await chromium.launch();
const tab = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await tab.route(`${site}/**`, (route) => {
  const { pathname } = new URL(route.request().url());
  const card = CARDS[pathname.slice(1) || "."];
  if (card) return route.fulfill({ contentType: "text/html", body: page(card) });
  return route.fulfill({ body: readFileSync(`${web}${pathname}`) });
});
for (const [name, [title]] of Object.entries(CARDS)) {
  await tab.goto(`${site}/${name === "." ? "" : name}`);
  await tab.evaluate(() => document.fonts.ready);
  await tab.screenshot({ path: `${web}app/${name}/opengraph-image.png` });
  const alt = `${title.replace("<br>", " ")} Caveat, a testing tool for AI agents.`;
  writeFileSync(`${web}app/${name}/opengraph-image.alt.txt`, alt);
}
await browser.close();
