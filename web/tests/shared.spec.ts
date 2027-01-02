import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";
import sample from "../data/sample.json" with { type: "json" };
import { sideways, test } from "./clean";

const ID = "a".repeat(43);
const SCRIPT = "<img src=x onerror=alert(1)><script>alert(2)</script>";

type Answer = { status: number; json?: unknown; body?: string } | "no connection";

/** Answers the page's questions to the API. The last answer is repeated. */
async function pretend(page: Page, baseURL: string, answers: Answer[], owner?: Answer) {
  const asked: string[] = [];
  await page.route(
    (url) => url.origin !== baseURL,
    (route) => {
      const request = route.request();
      const headers = {
        "access-control-allow-origin": "*",
        "access-control-allow-headers": "*",
      };
      if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
      const path = new URL(request.url()).pathname;
      if (path === "/health") return route.fulfill({ headers, json: { api: "ok" } });
      const login = request.headers().authorization;
      asked.push(login ? `${path} as owner` : path);
      const answer = login ? owner! : answers.length > 1 ? answers.shift()! : answers[0];
      return answer === "no connection" ? route.abort() : route.fulfill({ headers, ...answer });
    },
  );
  return asked;
}

const good = (report: object, visibility = "unlisted") => ({
  status: 200,
  json: { visibility, created: "2027-01-02T10:00:00Z", report },
});
const missing = { status: 404, json: { detail: "There is no such report, or it is private" } };
const paused = { status: 503, json: { detail: "The database can't be reached right now." } };

async function accessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations.map(({ id, nodes }) => [id, ...nodes.map((n) => n.failureSummary)])).toEqual(
    [],
  );
}

test("the sample report opens without asking the API", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/r/sample"); // Any request to another address would fail this test.
  await expect(page.locator("h1")).toHaveText("Blocked");
  await expect(page.getByText("prompt.txt, line 8 broke the agent.")).toBeVisible();
  await expect(page.locator(".case")).toHaveCount(sample.cases.length);
  await expect(page.locator("meta[name=robots]")).toHaveAttribute("content", "noindex");
  await accessible(page);
  for (const width of [320, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    expect(await sideways(page), `at ${width} pixels`).toBe(0);
  }
  await expect(page.locator(".caveat-report")).toHaveCSS("font-family", /inter/i);
});

test.describe("reports from the API", () => {
  test.use({ outside: true });

  test("a shared report opens without a login, and its text is only text", async ({
    page,
    baseURL,
  }) => {
    const report = { ...sample, agent: SCRIPT, warnings: [SCRIPT] };
    const asked = await pretend(page, baseURL!, [good(report)]);
    await page.goto(`/r/${ID}`);
    await expect(page.locator("h1")).toHaveText("Blocked");
    await expect(page.getByText("Anyone with this link can read")).toBeVisible();
    await expect(page.getByText(SCRIPT).first()).toBeVisible();
    await expect(page.locator(".caveat-report img, .caveat-report script")).toHaveCount(0);
    expect(new Set(asked)).toEqual(new Set([`/reports/${ID}`]));
  });

  test("a sleeping server is explained and waited for", async ({ page, baseURL }) => {
    const waking = { status: 502, body: "<html>Bad gateway</html>" };
    await pretend(page, baseURL!, ["no connection", waking, waking, good(sample)]);
    await page.goto(`/r/${ID}`);
    await expect(page.getByText("The server is waking up.")).toBeVisible({ timeout: 8000 });
    await expect(page.locator("h1")).toHaveText("Blocked", { timeout: 15_000 });
  });

  test("a missing or private report says so, and never which one", async ({ page, baseURL }) => {
    const asked = await pretend(page, baseURL!, [missing]);
    await page.goto(`/r/${ID}`);
    await expect(page.locator("h1")).toContainText("Nothing here.");
    await expect(page.getByText("or its owner made it private")).toBeVisible();
    await accessible(page);
    expect(await sideways(page)).toBe(0);
    await page.getByRole("link", { name: "See a sample report" }).click();
    await expect(page.locator("h1")).toHaveText("Blocked");
    const before = asked.length;
    await page.goto("/r/short");
    await expect(page.locator("h1")).toContainText("Nothing here.");
    expect(asked).toHaveLength(before); // Not a link that we ever made.
  });

  test("the owner can open a private report", async ({ page, baseURL }) => {
    const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
    const expires = Math.floor(Date.now() / 1000) + 3600;
    const session = {
      access_token: `${part({ alg: "ES256" })}.${part({ exp: expires })}.c2ln`,
      refresh_token: "r",
      token_type: "bearer",
      expires_in: 3600,
      expires_at: expires,
      user: { id: "one" },
    };
    await page.addInitScript(
      (session) => localStorage.setItem("caveat-login", JSON.stringify(session)),
      session,
    );
    const asked = await pretend(page, baseURL!, [missing], good(sample, "private"));
    await page.goto(`/r/${ID}`);
    await expect(page.getByText("Only you can see it.")).toBeVisible();
    await expect(page.locator("h1")).toHaveText("Blocked");
    expect(asked.at(-1)).toBe(`/reports/${ID} as owner`);
  });

  test("offline is explained, and trying again works", async ({ page, baseURL }) => {
    await pretend(page, baseURL!, [good(sample)]);
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "onLine", { get: () => "online" in window });
    });
    await page.goto(`/r/${ID}`);
    await expect(page.locator("h1")).toContainText("You are offline.");
    await page.evaluate(() => Object.assign(window, { online: true }));
    await page.getByRole("button", { name: "Try again" }).press("Enter");
    await expect(page.locator("h1")).toHaveText("Blocked");
  });

  for (const [name, answer, seconds, title] of [
    ["a paused database", paused, 40, "Still asleep."],
    ["a server that never wakes up", "no connection", 100, "No answer yet."],
  ] as const)
    test(`${name} is explained in the end`, async ({ page, baseURL }) => {
      await page.clock.install();
      await pretend(page, baseURL!, [answer]);
      await page.goto(`/r/${ID}`);
      await expect(page.locator("h1")).toContainText("One moment.");
      for (let second = 0; second < seconds; second += 2) {
        await page.clock.runFor(2000);
        await page.waitForTimeout(20); // For the answer to arrive.
      }
      await expect(page.locator("h1")).toContainText(title);
      await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    });
});
