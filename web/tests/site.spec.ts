import { expect, type Page, test as base } from "@playwright/test";
import data from "../data/product.json" with { type: "json" };

/** Every test also fails on a console error, a failed file or a request to another website. */
const test = base.extend<{ clean: void }>({
  clean: [
    async ({ page, baseURL }, use) => {
      const problems: string[] = [];
      page.on("console", (message) => {
        if (message.type() === "error") problems.push(message.text());
      });
      page.on("pageerror", (error) => problems.push(error.message));
      page.on("request", (request) => {
        const url = request.url();
        if (url.startsWith("http") && !url.startsWith(baseURL!)) problems.push(`asked for ${url}`);
      });
      page.on("response", (response) => {
        if (response.status() >= 400) problems.push(`${response.status()} ${response.url()}`);
      });
      await use();
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

const PAGES = ["/", "/how-it-works", "/playground", "/benchmark", "/get-started"];
const STAGES = ["Record", "Compare", "Blame", "Decide"];

const sideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

/** Scrolls near the end of one of the four stages of the tour. */
async function goToStage(page: Page, stage: number) {
  await page.evaluate((stage) => {
    const tour = document.querySelector<HTMLElement>(".tour")!;
    const top = tour.getBoundingClientRect().top + scrollY;
    scrollTo(0, top + ((stage + 0.95) / 4) * (tour.offsetHeight - innerHeight));
  }, stage);
  await expect(page.locator("#caps li.on b")).toHaveText(STAGES[stage]);
}

for (const path of PAGES) {
  test(`${path} opens and never scrolls sideways`, async ({ page }) => {
    await page.goto(path);
    await expect(page.locator("h1")).toBeVisible();
    await expect(page.locator("header [aria-current=page]")).toHaveCount(1);
    expect(await sideways(page)).toBe(0);
    await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await expect(page.locator("footer")).toBeInViewport();
    expect(await sideways(page)).toBe(0);
  });
}

test("the headline is never cut off", async ({ page }) => {
  await page.goto("/");
  for (const width of [320, 390, 768, 900, 1024, 1101, 1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: 800 });
    const hidden = await page.evaluate(() =>
      [...document.querySelectorAll(".hero .l")].map((line) => line.scrollWidth - line.clientWidth),
    );
    expect(hidden, `at ${width} pixels`).toEqual([0, 0]);
    expect(await sideways(page), `at ${width} pixels`).toBe(0);
  }
});

test("the helpers introduce themselves", async ({ page, isMobile }) => {
  await page.goto("/");
  const blame = page.getByRole("button", { name: "Hi, I’m Blame." });
  if (isMobile) await blame.tap();
  else await blame.hover();
  await expect(blame.locator(".bubble")).toHaveCSS("opacity", "1", { timeout: 15_000 });
  await expect(page.locator(".bubble").first()).toHaveCSS("opacity", "0");
});

test("no speech bubble covers text or leaves the hero", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" }); // Bubbles then open at once, in their final place.
  await page.goto("/");
  for (const [width, height] of [
    [320, 568],
    [360, 640],
    [390, 844],
    [768, 1024],
    [860, 700],
    [861, 700],
    [1024, 768],
    [1101, 700],
    [1280, 650],
    [1440, 900],
    [1920, 1000],
  ]) {
    await page.setViewportSize({ width, height });
    const problems = await page.evaluate(() => {
      const hero = document.querySelector(".hero")!.getBoundingClientRect();
      const texts = [...document.querySelectorAll(".hero h1, .hero .lead, .hero .btn, header")];
      return [...document.querySelectorAll(".bubble")].flatMap((bubble) => {
        const name = bubble.querySelector("b")!.textContent;
        // Its final place, without the small jump that it opens with.
        (bubble as HTMLElement).style.transform = "none";
        const b = bubble.getBoundingClientRect();
        const covered = texts
          .map((text) => ({ text, t: text.getBoundingClientRect() }))
          .filter(
            ({ t }) => b.left < t.right && b.right > t.left && b.top < t.bottom && b.bottom > t.top,
          )
          .map(({ text }) => `${name} covers ${text.className || text.tagName}`);
        const cut = b.left < hero.left || b.right > hero.right || b.bottom > hero.bottom;
        return cut ? [...covered, `${name} is cut off`] : covered;
      });
    });
    expect(problems, `at ${width} x ${height}`).toEqual([]);
  }
});

test("the tour shows the real test, stage by stage", async ({ page }) => {
  await page.goto("/");
  const status = page.locator(".stat");
  await goToStage(page, 0);
  const runs = data.old.runs + data.new.runs;
  await expect(page.locator(".count")).toHaveText(`${runs} of ${runs} runs`);
  await expect(page.locator(".rn em.x")).toHaveCount(data.new.runs - data.new.passed);
  await goToStage(page, 1);
  await expect(page.locator(".cmp .r")).toContainText(data.difference.after);
  await goToStage(page, 2);
  await expect(status).toHaveText("Finding the cause");
  await expect(page.locator(".df.hit")).toHaveCount(1);
  await expect(page.locator(".df.hit")).toContainText(data.edits[data.guilty - 1].after);
  await goToStage(page, 3);
  await expect(status).toHaveText("Blocked");
  await expect(page.locator(".rep")).toBeVisible();
  await expect(page.locator(".rep")).toContainText("0.4%");
});

test("small screens still show the whole guilty edit and the verdict", async ({
  page,
  isMobile,
}) => {
  await page.setViewportSize(isMobile ? { width: 360, height: 640 } : { width: 1280, height: 650 });
  await page.goto("/");
  for (const [stage, last] of [
    [2, ".df:last-child"],
    [3, ".gh"],
  ] as const) {
    await goToStage(page, stage);
    const room = () =>
      page.evaluate((last) => {
        const views = document.querySelector(".views")!.getBoundingClientRect();
        return views.bottom - document.querySelector(last)!.getBoundingClientRect().bottom;
      }, last);
    await expect.poll(room, `${last} is cut off`).toBeGreaterThanOrEqual(-1); // It slides in.
  }
  expect(await sideways(page)).toBe(0);
});

async function openMenu(page: Page) {
  await page.getByRole("button", { name: "Menu" }).click();
  return page.getByRole("navigation", { name: "Pages" });
}

test("the menu changes the page and starts at the top", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => scrollTo(0, 2000));
  await (await openMenu(page)).getByText("Benchmark").click();
  await expect(page).toHaveURL("/benchmark");
  await expect(page).toHaveTitle("Benchmark | Caveat");
  await expect(page.locator("h1")).toHaveText("Benchmark");
  await expect(page.locator("main")).toHaveCSS("opacity", "1");
  await expect(page.getByRole("button", { name: "Menu" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  await expect.poll(() => page.evaluate(() => scrollY)).toBe(0);
  await page.goBack();
  await expect(page.locator("h1")).toContainText("Know which edit");
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(1000);
  await expect(page.locator("main")).toHaveCSS("opacity", "1");
});

test("the menu closes with Escape and with a click next to it", async ({ page }) => {
  await page.goto("/");
  const button = page.getByRole("button", { name: "Menu" });
  const menu = await openMenu(page);
  await expect(menu.getByText("Playground")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).toBeFocused();
  await expect(page.locator("#menu")).toHaveCSS("height", "0px");
  await openMenu(page);
  // Only a tap below the fully open menu is next to it, because on a phone it covers the text.
  const bottom = () => page.locator("header").evaluate((e) => e.getBoundingClientRect().bottom);
  await expect.poll(bottom).toBeGreaterThan(360);
  await page.mouse.click(page.viewportSize()!.width / 2, (await bottom()) + 40);
  await expect(button).toHaveAttribute("aria-expanded", "false");
});

test("everything works with the keyboard", async ({ page, isMobile }) => {
  test.skip(isMobile, "A phone has no Tab key");
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByText("Skip to content")).toBeFocused();
  await expect(page.getByText("Skip to content")).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.locator(".hero .btn")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.locator(".bubble").first()).toHaveCSS("opacity", "1");
  await page.locator("#caps button").nth(2).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("#caps li.on b")).toHaveText("Blame");
});

test("the command can be copied", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await page.locator(".cmd").click();
  await expect(page.locator(".cmd span")).toHaveText("Copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("pip install caveat");
});

test("reduced motion shows still helpers and all the content", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await page.mouse.move(5, 5); // The helpers would lean towards it.
  for (const lean of await page.locator(".lean").all())
    await expect(lean).toHaveCSS("transform", "none");
  await expect(page.locator("html")).not.toHaveClass(/lenis/);
  await expect(page.locator(".vr .f")).not.toHaveCount(0);
  for (const word of await page.locator(".big span").all())
    await expect(word).toHaveCSS("opacity", "1");
  await goToStage(page, 3);
  await expect(page.locator(".rep")).toBeVisible();
});

test("every part of the hero picture loads", async ({ page }) => {
  await page.goto("/");
  const parts = page.locator(".crew img");
  await expect(parts).toHaveCount(10); // Five helpers, four pairs of eyes and the branch.
  for (const part of await parts.all())
    await expect
      .poll(() => part.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth))
      .toBeGreaterThan(0);
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });
  test("the page can still be read", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("h1")).toBeVisible();
    await expect(page.locator(".hero .branch")).toBeVisible();
    await expect(page.locator(".rn em.x").first()).toBeVisible();
  });
});
