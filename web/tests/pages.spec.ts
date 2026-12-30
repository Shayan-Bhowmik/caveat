import { existsSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect } from "@playwright/test";
import bench from "../data/benchmark.json" with { type: "json" };
import first from "../data/first_run.json" with { type: "json" };
import how from "../data/how.json" with { type: "json" };
import played from "../data/playground.json" with { type: "json" };
import start from "../data/start.json" with { type: "json" };
import { PAGES, sideways, test } from "./clean";
import { weakText } from "./contrast";

const REPO = "https://github.com/Shayan-Bhowmik/caveat";
const OUTSIDE = [REPO, "https://pypi.org/project/caveat/"];

for (const path of PAGES) {
  test(`every link on ${path} leads somewhere`, async ({ page, request }) => {
    await page.goto(path);
    const links = await page
      .locator("a[href]")
      .evaluateAll((all) => [...new Set(all.map((link) => link.getAttribute("href")!))]);
    expect(links.length).toBeGreaterThan(5);
    for (const link of links) {
      const file = link.match(`^${REPO}/(?:blob|tree)/main/(.+)$`)?.[1];
      if (file) expect(existsSync(`../${file}`), `${link} is not in the repo`).toBe(true);
      else if (link.startsWith("#")) await expect(page.locator(link)).toHaveCount(1);
      else if (link.startsWith("/")) expect((await request.get(link)).status(), link).toBe(200);
      else expect(OUTSIDE).toContain(link);
    }
  });

  test(`${path} is readable and works with a screen reader`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(path);
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
      .analyze();
    const found = violations.map(({ id, nodes }) => [
      id,
      ...nodes.slice(0, 4).map((node) => `${node.target} ${node.failureSummary}`),
    ]);
    expect(found).toEqual([]);
  });
}

for (const path of PAGES)
  test(`all text on ${path} stands out from what is behind it`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(path);
    expect(await weakText(page)).toEqual([]);
  });

test("every page has its own title, description and share picture", async ({ page, request }) => {
  const seen = { title: new Set(), description: new Set(), image: new Set() };
  for (const path of PAGES) {
    await page.goto(path);
    const meta = (name: string) =>
      page
        .locator(`meta[property="${name}"], meta[name="${name}"]`)
        .first()
        .getAttribute("content");
    const title = await page.title();
    expect(await meta("og:title"), path).toBeTruthy();
    expect((await meta("description"))!.length, path).toBeLessThan(170);
    expect(await meta("og:image:alt")).toContain("Caveat");
    expect(await meta("twitter:card")).toBe("summary_large_image");
    const image = new URL((await meta("og:image"))!);
    const answer = await request.get(image.pathname + image.search);
    expect(answer.headers()["content-type"]).toBe("image/png");
    seen.title.add(title);
    seen.description.add(await meta("description"));
    seen.image.add(image.pathname);
  }
  for (const each of Object.values(seen)) expect(each.size).toBe(PAGES.length);
});

test("the luck chart gives the verdict of Caveat's own code", async ({ page }) => {
  await page.goto("/how-it-works");
  const slider = page.getByRole("slider");
  const words = { block: "Block", pass: "Pass", unsure: "Run more" };
  for (const [runs, rows] of Object.entries(how.tables)) {
    await page.getByRole("button", { name: `${runs} runs` }).press("Enter");
    await slider.press("Home");
    for (const { passed, verdict } of rows) {
      const last = runs === "20" && verdict === "unsure";
      await expect(page.locator(".answer h3")).toHaveText(
        last ? "Unsure" : words[verdict as keyof typeof words],
      );
      await expect(page.locator(".answer")).toContainText(`After, ${passed} of ${runs}.`);
      await slider.press("ArrowRight");
    }
  }
});

for (const [i, change] of played.entries())
  test(`the playground plays back ${change.name} with the keyboard`, async ({ page }) => {
    await page.goto("/playground");
    await page.locator(".play > .pick button").nth(i).press("Enter");
    await expect(page.locator(".stat")).toHaveText("Recorded runs");
    await expect(page.locator(".mixes li")).toHaveCount(2);
    await expect(page.locator(".df.hit")).toHaveCount(0);
    const wrong = (change.guilty % 6) + 1;
    await page
      .locator(".edits button")
      .nth(wrong - 1)
      .press("Enter");
    await page.getByRole("button", { name: "Find the cause" }).press("Enter");
    await expect(page.locator(".verdict h2")).toHaveText(`Edit ${change.guilty} is guilty.`, {
      timeout: 20_000,
    });
    await expect(page.locator(".verdict")).toContainText(`You picked edit ${wrong}.`);
    await expect(page.locator(".df.hit b")).toContainText(String(change.guilty));
    const rows = page.locator(".mixes button");
    await expect(rows).toHaveCount(change.mixes.length);
    for (const [number, mix] of change.mixes.entries()) {
      await rows.nth(number).press("Enter");
      await expect(rows.nth(number)).toContainText(`${mix.passed} of ${mix.runs.length} right`);
      await expect(page.locator(".pips .x")).toHaveCount(mix.runs.length - mix.passed);
      await expect(page.locator(".edits .off")).toHaveCount(6 - mix.edits.length);
      await page.locator(".pips button").last().press("Enter");
      await expect(page.locator(".calls li")).toHaveCount(mix.runs.at(-1)!.steps.length);
      await expect(page.locator(".outcome code")).toHaveCount(mix.runs.at(-1)!.problems.length);
    }
    expect(await sideways(page)).toBe(0);
  });

test("the search doesn't play with reduced motion, and can start again", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/playground");
  await page
    .locator(".edits button")
    .nth(played[0].guilty - 1)
    .click();
  await page.getByRole("button", { name: "Find the cause" }).click();
  await expect(page.locator(".verdict")).toContainText("You found it too.");
  await page.getByRole("button", { name: "Try the next agent" }).click();
  await expect(page.locator(".mixes li")).toHaveCount(2);
  await expect(page.locator("[aria-label='Your guess'] [aria-pressed=true]")).toHaveCount(0);
});

test("the benchmark shows every change and every miss", async ({ page }) => {
  await page.goto("/benchmark");
  const { breaks_caught: caught, false_alarms: alarms } = bench.goals;
  await expect(page.locator("h1")).toContainText(`${caught.hits} of ${caught.of} caught.`);
  await expect(page.locator("h1")).toContainText(`${alarms.hits} false alarms.`);
  const right = bench.tests.filter((t) => t.verdict === (t.planned === "break" ? "block" : "pass"));
  for (const view of ["By kind", "By agent", "By result"]) {
    await page.getByRole("button", { name: view }).press("Enter");
    await expect(page.locator(".tiles button")).toHaveCount(bench.tests.length);
    await expect(page.locator(".tiles :is(.missed, .unsure, .alarm)")).toHaveCount(
      bench.tests.length - right.length,
    );
  }
  for (const test of bench.tests.filter((each) => each.explanation)) {
    await page.locator(".tiles button").filter({ visible: true }).first().waitFor();
    await page.getByRole("button", { name: test.why }).press("Enter");
    await expect(page.locator(".slip")).toContainText(test.name);
    await expect(page.locator(".slip")).toContainText(test.explanation!);
  }
  const explained = [...bench.tests, ...bench.several].filter((each) => each.explanation);
  await expect(page.locator(".misses details")).toHaveCount(explained.length);
  await page.locator("summary").first().press("Enter");
  await expect(page.locator(".misses details p").first()).toBeVisible();
  for (const [i, method] of Object.values(bench.methods).entries()) {
    const cells = page.locator("tbody tr").nth(i).locator("td");
    await expect(cells.nth(0)).toContainText(String(method.break.block));
    await expect(cells.nth(1)).toHaveText(String(method.harmless.block));
    await expect(cells.nth(2)).toHaveText(method.new_runs.toLocaleString("en"));
  }
});

test("every command can be copied as it was tested", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/get-started");
  const commands = start.steps.flatMap((step) => step.commands);
  expect(first.steps.map((step) => step.command)).toEqual(commands);
  const buttons = page.locator(".cmd");
  await expect(buttons).toHaveCount(commands.length);
  for (const [i, command] of commands.entries()) {
    await buttons.nth(i).press("Enter");
    await expect(buttons.nth(i).locator("span")).toHaveText("Copied");
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(command);
  }
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });
  for (const [path, words] of [
    ["/how-it-works", "It doesn’t guess"],
    ["/playground", "What is real here?"],
    ["/benchmark", "What went wrong."],
    ["/get-started", "caveat blame"],
  ])
    test(`${path} can still be read`, async ({ page }) => {
      await page.goto(path);
      await expect(page.locator("h1")).toBeVisible();
      await expect(page.getByText(words).first()).toBeVisible();
    });
});
