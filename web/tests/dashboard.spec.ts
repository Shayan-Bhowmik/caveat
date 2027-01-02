import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";
import sample from "../data/sample.json" with { type: "json" };
import { sideways, test } from "./clean";
import { weakText } from "./contrast";

test.use({ outside: true });

const SCRIPT = "<img src=x onerror=alert(1)>";
type Verdict = "pass" | "block" | "unsure";

/** `days` reports of one project, one a day, the newest first. Every third one is blocked. */
const reports = (days: number, id = 0) =>
  Array.from({ length: days }, (_, i) => ({
    link: `${id}-${i}`.padStart(43, "x"),
    visibility: "unlisted",
    verdict: (["pass", "block", "unsure"] as Verdict[])[i % 3],
    tested: new Date(2026, 11, 28 - i, 12).toISOString(),
    right: [100, 40, 90][i % 3],
    unknown: i % 3 === 2 ? 10 : 0,
  }));

/** Signs in and answers like the API, with its pages and filters. */
async function pretend(page: Page, baseURL: string, some: Record<string, number>) {
  const world = {
    projects: Object.entries(some).map(([name, days], id) => ({
      id: `id-${id}`,
      name,
      reports: reports(days, id),
    })),
    blamed: [
      { file: "agents/refund/prompt.txt", tests: 3 },
      { file: SCRIPT, tests: 1 },
    ],
    fail: "", // Requests with this in them get an error.
    slow: "", // And these take a second.
    session: true,
    calls: [] as string[],
  };
  const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const expires = Math.floor(Date.now() / 1000) + 3600;
  const session = {
    access_token: `${part({ alg: "ES256" })}.${part({ exp: expires })}.c2ln`,
    refresh_token: "r",
    token_type: "bearer",
    expires_in: 3600,
    expires_at: expires,
    user: { id: "one", user_metadata: { user_name: "ana" } },
  };
  await page.addInitScript(
    (session) => localStorage.setItem("caveat-login", JSON.stringify(session)),
    session,
  );

  await page.route(
    (url) => url.origin !== baseURL,
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const headers = {
        "access-control-allow-origin": "*",
        "access-control-allow-headers": "*",
        "access-control-allow-methods": "*",
      };
      const answer = (json: unknown, status = 200) => route.fulfill({ status, headers, json });
      const nothing = () => route.fulfill({ status: 204, headers });
      if (request.method() === "OPTIONS") return nothing();
      if (url.pathname === "/health") return answer({ api: "ok" });
      if (url.pathname === "/auth/v1/logout") return nothing();
      const call = `${request.method()} ${url.pathname}${url.search}`;
      world.calls.push(call);
      if (!world.session) return answer({ detail: "You are signed out. Sign in again" }, 401);
      if (!request.headers().authorization)
        return answer({ detail: "There is no such report" }, 404);
      if (world.slow && call.includes(world.slow))
        await new Promise((done) => setTimeout(done, 1000));
      if (world.fail && call.includes(world.fail))
        return answer({ detail: "The database can't be reached right now" }, 503);

      const [, kind, id, what] = url.pathname.split("/");
      const after = (Number(url.searchParams.get("page") ?? 1) - 1) * 10;
      const paged = <T>(all: T[]) => ({ items: all.slice(after, after + 10), total: all.length });
      if (kind === "projects" && !id)
        return answer({
          ...paged(
            world.projects.map((project) => ({
              ...project,
              reports: project.reports.length,
              tested: project.reports[0].tested,
              verdict: project.reports[0].verdict,
            })),
          ),
          reports: world.projects.reduce((sum, project) => sum + project.reports.length, 0),
          most_reports: 100,
        });
      if (kind === "projects") {
        const project = world.projects.find((project) => project.id === id);
        const all = project?.reports ?? [];
        if (what === "charts")
          return answer({
            tests: all.slice(0, 20).reverse(),
            blamed: all.length ? world.blamed : [],
          });
        const { verdict, since, until } = Object.fromEntries(url.searchParams);
        return answer(
          paged(
            all.filter(
              (report) =>
                (!verdict || report.verdict === verdict) &&
                (!since || report.tested >= since) &&
                (!until || report.tested < until),
            ),
          ),
        );
      }
      const owner = world.projects.find(({ reports }) => reports.some(({ link }) => link === id))!;
      const report = owner.reports.find(({ link }) => link === id)!;
      if (request.method() === "GET")
        return answer({ visibility: report.visibility, created: report.tested, report: sample });
      if (request.method() === "PATCH") {
        report.visibility = request.postDataJSON().visibility;
        return answer({ link: id, visibility: report.visibility });
      }
      owner.reports = owner.reports.filter((each) => each !== report);
      world.projects = world.projects.filter(({ reports }) => reports.length);
      return nothing();
    },
  );
  return world;
}

const rows = (page: Page) => page.locator(".reports > li");
const says = (page: Page) => page.locator(".dashboard [role=status]");

async function accessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations.map(({ id, nodes }) => [id, ...nodes.map((n) => n.failureSummary)])).toEqual(
    [],
  );
}

async function fitsEverywhere(page: Page) {
  await accessible(page);
  expect(await weakText(page)).toEqual([]);
  for (const width of [320, 390, 768, 900, 1024, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    expect(await sideways(page), `at ${width} pixels`).toBe(0);
  }
}

test("without a login it leads to signing in, and asks the API nothing", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => asked.push(request.url()));
  await page.goto("/dashboard");
  await expect(page.locator("meta[name=robots]")).toHaveAttribute("content", "noindex");
  await expect(page.locator("main").getByRole("link", { name: "Sign in" })).toBeVisible();
  expect(asked.filter((url) => url.includes("api.test"))).toEqual([]);
  await page.locator("main").getByRole("link", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/account");
});

test("a new user sees what to do first", async ({ page, baseURL }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await pretend(page, baseURL!, {});
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "Share your first report" })).toBeVisible();
  await expect(page.locator(".needs h3")).toHaveText([
    "1. Test an agent",
    "2. Create a token",
    "3. Share the report",
  ]);
  await expect(page.locator(".history")).toHaveCount(0);
  await fitsEverywhere(page);
});

test("it shows the project that was tested last", async ({ page, baseURL }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await pretend(page, baseURL!, { refund: 23, [SCRIPT]: 1 });
  await page.goto("/dashboard");
  await expect(page.locator("header [aria-current=page]")).toHaveText("Dashboard");
  await expect(page.locator(".projects b")).toHaveText(["refund", SCRIPT]); // As text.
  await expect(page.locator(".projects [aria-pressed=true] b")).toHaveText("refund");
  await expect(page.getByText("24 of 100 reports used.")).toBeVisible();
  await expect(rows(page)).toHaveCount(10);
  await expect(rows(page).nth(1)).toContainText("Blocked");
  await expect(rows(page).nth(1)).toContainText("40% right");
  await expect(rows(page).nth(2)).toContainText("90% right, 10% unknown");
  await expect(page.locator(".blamed li")).toHaveText([/prompt\.txt3 tests/, /<img.*1 test$/]);
  await expect(page.locator(".key li")).toHaveText([
    "Blocked",
    "Unsure",
    "Passed",
    "Result unknown",
  ]);
  // Twenty columns, and the blocked test has one of 40%.
  await expect(page.locator(".rate li")).toHaveCount(20);
  await expect(page.locator(".rate li").nth(18).locator("i")).toHaveAttribute(
    "style",
    "height: 40%;",
  );
  await expect(page.locator(".shown")).toContainText("28 Dec 2026");
  await page.locator(".rate li").nth(18).click();
  await expect(page.locator(".shown")).toContainText("27 Dec 2026 Blocked, 40% right");
  await fitsEverywhere(page);
});

test("runs without a known result are drawn apart, not as right or wrong", async ({
  page,
  baseURL,
}) => {
  const world = await pretend(page, baseURL!, { refund: 2 });
  Object.assign(world.projects[0].reports[0], { right: 0, unknown: 100 });
  await page.goto("/dashboard");
  await expect(page.locator(".rate li")).toHaveCount(2);
  await expect(page.locator(".rate li i")).toHaveCount(2);
  await expect(page.locator(".rate li i.unknown")).toHaveAttribute("style", "height: 100%;");
  await expect(page.locator(".shown")).toContainText("0% right, 100% unknown");
});

test("the history comes in pages and can be filtered", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!, { refund: 23 });
  await page.goto("/dashboard");
  await expect(rows(page)).toHaveCount(10);
  const newer = page.getByRole("button", { name: "Newer" });
  const older = page.getByRole("button", { name: "Older" });
  await expect(newer).toBeDisabled();
  await older.click();
  await older.click();
  await expect(page.getByText("Page 3 of 3")).toBeVisible();
  await expect(rows(page)).toHaveCount(3);
  await expect(older).toBeDisabled();

  await page.getByRole("button", { name: "Blocked", exact: true }).press("Enter");
  await expect(rows(page)).toHaveCount(8); // And back on the first page.
  await expect(page.locator(".pages")).toHaveCount(0);
  await page.getByLabel("From", { exact: true }).fill("2026-12-20");
  await page.getByLabel("To", { exact: true }).fill("2026-12-24");
  // Blocked were the 27th, 24th, 21st and so on. The last day counts as well.
  await expect(rows(page).locator("h3")).toHaveText(["24 Dec 2026, 12:00", "21 Dec 2026, 12:00"]);
  const asked = new URLSearchParams(world.calls.at(-1)!.split("?")[1]);
  expect(asked.get("until")).toBe(new Date(2026, 11, 25).toISOString());

  await page.getByLabel("From", { exact: true }).fill("2026-12-30");
  await expect(page.getByText("No report matches these filters.")).toBeVisible();
  await page.getByRole("button", { name: "Show all reports" }).click();
  await expect(rows(page)).toHaveCount(10);
  await expect(page.getByLabel("From", { exact: true })).toHaveValue("");
});

test("a late answer never replaces a newer one", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!, { refund: 9, files: 1 });
  await page.goto("/dashboard");
  await expect(rows(page)).toHaveCount(9);
  world.slow = "verdict=block";
  await page.getByRole("button", { name: "Blocked", exact: true }).click();
  await page.getByRole("button", { name: "All", exact: true }).click();
  await page.waitForTimeout(1500);
  await expect(rows(page)).toHaveCount(9);
  world.slow = "id-0";
  await page.getByRole("button", { name: "Unsure", exact: true }).click();
  await page.locator(".projects button").nth(1).click();
  await expect(rows(page)).toHaveCount(1);
  await page.waitForTimeout(1500);
  await expect(rows(page)).toHaveCount(1);
});

test("a report can be opened, and its link copied", async ({ page, baseURL, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await pretend(page, baseURL!, { refund: 1 });
  await page.goto("/dashboard");
  await rows(page).getByRole("button", { name: "Copy link" }).click();
  await expect(says(page)).toContainText("The link is copied. Anyone who has it can read");
  const link = `${baseURL}/r/${"0-0".padStart(43, "x")}`;
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(link);
  await rows(page).getByRole("link", { name: "Open" }).click();
  await expect(page).toHaveURL(link);
  await expect(page.locator(".caveat-report h1")).toHaveText("Blocked");
});

test("a report can be made private, and sharing it again needs a yes", async ({
  page,
  baseURL,
}) => {
  const world = await pretend(page, baseURL!, { refund: 12 });
  const first = world.projects[0].reports[0];
  await page.goto("/dashboard");
  await rows(page).first().getByRole("button", { name: "Make private" }).press("Enter");
  await expect(says(page)).toContainText("The report is private now.");
  await expect(says(page)).toBeInViewport(); // Also when the row is far down.
  await expect(rows(page).first()).toContainText("Private");
  expect(first.visibility).toBe("private");

  const again = rows(page).first().getByRole("button", { name: "Share again" });
  await again.press("Enter");
  await expect(page.getByRole("dialog")).toContainText("Everyone who has that link");
  await page.keyboard.press("Escape");
  expect(first.visibility).toBe("private");
  await expect(again).toBeFocused();
  await again.press("Enter");
  await page.getByRole("button", { name: "Share report" }).click();
  await expect(says(page)).toContainText("The report is shared again");
  expect(first.visibility).toBe("unlisted");
});

test("deleting needs a yes, and leaves no empty page or project behind", async ({
  page,
  baseURL,
}) => {
  const world = await pretend(page, baseURL!, { refund: 11, files: 1 });
  const remove = () => rows(page).first().getByRole("button", { name: "Delete" }).click();
  const yes = page.getByRole("button", { name: "Delete report" });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Older" }).click();
  await expect(rows(page)).toHaveCount(1);
  await remove();
  await page.getByRole("button", { name: "Keep it" }).click();
  expect(world.projects[0].reports).toHaveLength(11);
  await remove();
  await yes.click();
  await expect(says(page)).toHaveText("The report is deleted.");
  await expect(rows(page)).toHaveCount(10); // Page 2 is gone, so it shows page 1.

  await page.locator(".projects button").nth(1).click();
  await expect(rows(page)).toHaveCount(1);
  await remove();
  await yes.click();
  await expect(page.locator(".projects b")).toHaveText(["refund"]);
  await expect(page.locator("#history")).toHaveText("History of refund");
  world.projects[0].reports.splice(1);
  await page.reload();
  await remove();
  await yes.click();
  await expect(page.getByRole("heading", { name: "Share your first report" })).toBeVisible();
});

test("more than ten projects come in pages", async ({ page, baseURL }) => {
  const names = Array.from({ length: 12 }, (_, i) => `agent ${i}`);
  await pretend(page, baseURL!, Object.fromEntries(names.map((name) => [name, 1])));
  await page.goto("/dashboard");
  await expect(page.locator(".projects li")).toHaveCount(10);
  await page.getByRole("navigation", { name: "projects" }).getByText("Older").click();
  await expect(page.locator(".projects b")).toHaveText(["agent 10", "agent 11"]);
  await page.locator(".projects button").first().click();
  await expect(page.locator("#history")).toHaveText("History of agent 10");
});

test("at the limit it says what to do", async ({ page, baseURL }) => {
  await pretend(page, baseURL!, { refund: 100 });
  await page.goto("/dashboard");
  await expect(page.getByText("100 of 100 reports used.")).toContainText("Delete one before");
});

test("a failed part says so, and can be loaded again", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!, { refund: 3 });
  world.fail = "/charts";
  await page.goto("/dashboard");
  await expect(rows(page)).toHaveCount(3); // The rest still works.
  await expect(page.locator(".dashboard [role=alert]")).toContainText("database can't be reached");
  await expect(page.getByText("The chart couldn’t be loaded.")).toHaveCount(2);
  await accessible(page);
  world.fail = "";
  await page.getByRole("button", { name: "Load again" }).click();
  await expect(page.locator(".rate li")).toHaveCount(3);
  await expect(page.locator(".dashboard [role=alert]")).toBeEmpty();
  world.fail = "PATCH";
  await rows(page).first().getByRole("button", { name: "Make private" }).click();
  await expect(page.locator(".dashboard [role=alert]")).toContainText("database can't be reached");
  await expect(rows(page).first()).not.toContainText("· Private");
});

test("when the login ends, nothing of the user stays on the page", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!, { refund: 3 });
  await page.goto("/dashboard");
  await expect(rows(page)).toHaveCount(3);
  world.session = false;
  await page.getByRole("button", { name: "Passed", exact: true }).click();
  await expect(page.locator(".dashboard [role=alert]")).toContainText("You are signed out");
  await expect(page.locator("main").getByRole("link", { name: "Sign in" })).toBeVisible();
  await expect(page.locator(".projects, .reports, .rate")).toHaveCount(0);
});

test("the whole menu can be reached on a phone held sideways", async ({ page }) => {
  await page.setViewportSize({ width: 740, height: 360 });
  await page.goto("/dashboard");
  await page.getByRole("button", { name: "Menu" }).click();
  const account = page.locator("header").getByRole("link", { name: "Account" });
  await account.click();
  await expect(page).toHaveURL("/account");
});
