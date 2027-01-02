import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, type Route } from "@playwright/test";
import { sideways, test } from "./clean";
import { weakText } from "./contrast";

test.use({ outside: true });

const SECRET = "cav_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ";
const SCRIPT = "<img src=x onerror=alert(1)>";
const USER = {
  id: "3f0c9d52-6a5e-4a53-9a51-1f4d3a2b7c10",
  aud: "authenticated",
  email: "ana@example.com",
  app_metadata: {},
  user_metadata: { user_name: "ana" },
  created_at: "2026-12-31T10:00:00Z",
};

/** Answers for Supabase, GitHub and the API. Nothing leaves this PC. */
async function pretend(page: Page, baseURL: string) {
  const world = {
    tokens: [{ id: "one", name: "Old laptop", created: "2026-12-30T10:00:00Z" }],
    session: false,
    sleeping: 0, // So many tries fail before the API is awake.
    denied: false, // The person says no on GitHub.
    account: true,
    calls: [] as string[],
    unexpected: [] as string[],
    login: undefined as URL | undefined,
  };
  const b64 = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const expires = Math.floor(Date.now() / 1000) + 3600;
  const access = `${b64({ alg: "ES256", typ: "JWT" })}.${b64({ sub: USER.id, exp: expires })}.c2ln`;

  await page.route(
    (url) => url.origin !== baseURL,
    async (route: Route) => {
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
      const call = `${request.method()} ${url.pathname}`;
      world.calls.push(call);

      if (call === "GET /auth/v1/authorize") {
        world.login = url;
        const back = new URL(url.searchParams.get("redirect_to")!);
        back.search = world.denied ? "error=access_denied&error_description=No" : "code=once";
        const body = `<script>location.replace(${JSON.stringify(back.href)})</script>`;
        return route.fulfill({ contentType: "text/html", body });
      }
      if (call === "POST /auth/v1/token") {
        expect(request.postDataJSON().auth_code).toBe("once");
        world.session = true;
        return answer({
          access_token: access,
          refresh_token: "refresh",
          token_type: "bearer",
          expires_in: 3600,
          expires_at: expires,
          user: USER,
        });
      }
      if (call === "POST /auth/v1/logout") {
        if (!world.account) return answer({ code: 403, error_code: "user_not_found" }, 403);
        expect(url.searchParams.get("scope")).toBe("local");
        world.session = false;
        return nothing();
      }

      if (world.sleeping > 0) {
        world.sleeping--;
        return route.abort();
      }
      if (call === "GET /health") return answer({ api: "ok", database: "ok" });
      if (!world.session || request.headers().authorization !== `Bearer ${access}`)
        return answer({ detail: "You are signed out. Sign in again" }, 401);
      if (call === "GET /tokens") return answer(world.tokens);
      if (call === "POST /tokens") {
        const { name } = request.postDataJSON();
        world.tokens.unshift({ id: "two", name, created: "2026-12-31T10:00:00Z" });
        return answer({ token: SECRET }, 201);
      }
      if (call.startsWith("DELETE /tokens/")) {
        world.tokens = world.tokens.filter(({ id }) => !call.endsWith(`/${id}`));
        return nothing();
      }
      if (call === "DELETE /account") {
        world.account = world.session = false;
        return nothing();
      }
      world.unexpected.push(call);
      return answer({}, 500);
    },
  );
  return world;
}

async function signIn(page: Page) {
  await page.goto("/account");
  await page.getByRole("button", { name: "Continue with GitHub" }).click();
  await expect(page.getByText("You are signed in as ana.")).toBeVisible();
}

async function accessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(violations.map(({ id, nodes }) => [id, ...nodes.map((n) => n.failureSummary)])).toEqual(
    [],
  );
}

test("signing in asks GitHub for nothing extra and leaves a clean address", async ({
  page,
  baseURL,
}) => {
  const world = await pretend(page, baseURL!);
  await signIn(page);
  await expect(page).toHaveURL("/account");
  const asked = world.login!.searchParams;
  expect(asked.get("provider")).toBe("github");
  expect(asked.get("scopes")).toBeNull();
  expect(asked.get("code_challenge")).toBeTruthy(); // A stolen code is worth nothing.
  expect(asked.get("redirect_to")).toBe(`${baseURL}/account`);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Old laptop" })).toBeVisible();
  expect(world.unexpected).toEqual([]);
});

test("saying no on GitHub gives a clear message", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!);
  world.denied = true;
  await page.goto("/account");
  await page.getByRole("button", { name: "Continue with GitHub" }).click();
  await expect(page.locator(".account [role=alert]")).toContainText("GitHub didn’t sign you in");
  await expect(page).toHaveURL("/account");
  await expect(page.getByRole("button", { name: "Continue with GitHub" })).toBeEnabled();
});

test("a token is shown once, and can be removed", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!);
  await signIn(page);
  await page.getByLabel("Name of the new token").fill(SCRIPT);
  await page.keyboard.press("Enter");
  await expect(page.locator(".account [role=status]")).toContainText("Copy it now");
  await expect(page.getByText(SECRET)).toBeVisible();
  await expect(page.locator(".tokens h3")).toHaveText([SCRIPT, "Old laptop"]); // As text.
  expect(await sideways(page)).toBe(0);
  const saved = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }));
  expect(saved).not.toContain(SECRET);
  await page.reload();
  await expect(page.locator(".tokens li")).toHaveCount(2);
  await expect(page.getByText(SECRET)).toHaveCount(0);

  const remove = page.getByRole("button", { name: "Remove Old laptop" });
  await remove.press("Enter");
  await expect(page.getByRole("dialog")).toContainText("“Old laptop” stops working");
  await page.keyboard.press("Escape");
  await expect(remove).toBeFocused();
  expect(world.tokens).toHaveLength(2);
  await remove.press("Enter");
  await page.getByRole("button", { name: "Remove token" }).click();
  await expect(page.locator(".tokens h3")).toHaveText([SCRIPT]);
});

test("signing out really ends the login", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!);
  await signIn(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Continue with GitHub" })).toBeVisible();
  expect(world.calls).toContain("POST /auth/v1/logout");
  await expect(page.locator(".tokens")).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("button", { name: "Continue with GitHub" })).toBeVisible();
});

test("deleting the account needs a second yes", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!);
  await signIn(page);
  await page.getByRole("button", { name: "Delete account" }).click();
  await page.getByRole("button", { name: "Keep it" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  expect(world.account).toBe(true);
  await page.getByRole("button", { name: "Delete account" }).click();
  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page.locator(".account [role=status]")).toHaveText(
    "Your account and everything in it are deleted.",
  );
  await expect(page.getByRole("button", { name: "Continue with GitHub" })).toBeVisible();
  expect(world.account).toBe(false);
});

test("a login that was ended elsewhere leads back to signing in", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!);
  await signIn(page);
  await expect(page.locator(".tokens li")).toHaveCount(1);
  world.session = false;
  await page.getByLabel("Name of the new token").fill("New");
  await page.getByRole("button", { name: "Create token" }).click();
  await expect(page.locator(".account [role=alert]")).toHaveText(
    "You are signed out. Sign in again.",
  );
  await expect(page.getByRole("button", { name: "Continue with GitHub" })).toBeVisible();
});

test("a sleeping server is explained and waited for", async ({ page, baseURL }) => {
  const world = await pretend(page, baseURL!);
  world.sleeping = 3;
  await signIn(page);
  await expect(page.locator(".account [role=status]")).toContainText("waking up", {
    timeout: 8000,
  });
  await expect(page.locator(".tokens li")).toHaveCount(1, { timeout: 15_000 });
  await expect(page.locator(".account [role=status]")).toBeEmpty();
});

for (const inside of [false, true])
  test(`the account page is readable ${inside ? "signed in" : "signed out"}`, async ({
    page,
    baseURL,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await pretend(page, baseURL!);
    if (inside) {
      await signIn(page);
      await expect(page.locator(".tokens li")).toHaveCount(1);
    } else {
      await page.goto("/account");
      await expect(page.getByRole("heading", { name: "What we get" })).toBeVisible();
    }
    await expect(page.locator("header [aria-current=page]")).toHaveText("Account");
    await expect(page.locator("meta[name=robots]")).toHaveAttribute("content", "noindex");
    await accessible(page);
    expect(await weakText(page)).toEqual([]);
    for (const width of [320, 390, 768, 900, 1024, 1440]) {
      await page.setViewportSize({ width, height: 800 });
      expect(await sideways(page), `at ${width} pixels`).toBe(0);
    }
    if (!inside) return;
    await page.getByRole("button", { name: "Delete account" }).click();
    await accessible(page);
  });
