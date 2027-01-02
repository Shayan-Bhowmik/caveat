import { API, ask, canSignIn } from "./account";

export type Shared = { visibility: "unlisted" | "private" | "sample"; report: object };
export type Problem = "missing" | "offline" | "server" | "database" | "busy" | "unreadable";

const LINK = /^[\w-]{32,100}$/;

/** The free server sleeps, so this keeps asking for up to 90 seconds. Reading changes nothing. */
export async function readReport(id: string, waitForDatabase: () => void) {
  if (!LINK.test(id)) return "missing";
  let end = Date.now() + 90_000;
  let problem: Problem = "server";
  while (true) {
    if (!navigator.onLine) return "offline";
    try {
      const wait = AbortSignal.timeout(Math.max(1, end - Date.now()));
      const answer = await fetch(`${API}/reports/${id}`, { signal: wait });
      if (answer.ok) return (await answer.json()) as Shared;
      if (answer.status === 404) return await readAsOwner(id);
      if (answer.status === 429) return "busy";
      // Only our own API answers in JSON. Otherwise it is still Render, waking it up.
      const { detail } = await answer.json().catch(() => ({}));
      if (answer.status === 503 && detail && problem !== "database") {
        problem = "database";
        end = Math.min(end, Date.now() + 30_000);
        waitForDatabase();
      }
    } catch {
      // Not awake yet.
    }
    if (Date.now() + 2000 > end) return problem;
    await new Promise((done) => setTimeout(done, 2000));
  }
}

/** A private report looks like a missing one, except to its owner. */
async function readAsOwner(id: string): Promise<Shared | Problem> {
  try {
    if (!canSignIn || !localStorage.getItem("caveat-login")) return "missing";
    return await ask<Shared>("GET", `/reports/${id}`);
  } catch {
    return "missing";
  }
}

declare const CaveatReport: { render: (target: Element, report: object) => void };
let viewer: Promise<void> | undefined;

function loadViewer() {
  viewer ??= new Promise<void>((done, fail) => {
    const script = document.createElement("script");
    script.src = "/viewer/report.js";
    script.onload = () => done();
    script.onerror = () => {
      viewer = undefined;
      fail();
    };
    document.head.append(script);
  });
  return viewer;
}

// The viewer has the site's letters here. The menu already shows the logo.
const LOOK = `.caveat-report {
  --sans: var(--font-inter), Arial, sans-serif; --mono: var(--font-mono), monospace;
  --ink: #1d1d1d; --mute: #66676b; padding: 0;
}
.caveat-report :is(h1, h2) { font-weight: 750; letter-spacing: -0.055em; }
.caveat-report .warnings h2 { font-weight: 600; letter-spacing: -0.01em; }
.caveat-report .logo { display: none; }`;

/** In a shadow root, so that the styles of the site and of the viewer can't mix. */
export async function show(host: HTMLElement, report: object): Promise<Problem | undefined> {
  const root = host.shadowRoot ?? host.attachShadow({ mode: "open" });
  const style = document.createElement("link");
  style.rel = "stylesheet";
  style.href = "/viewer/report.css";
  const styled = new Promise((done, fail) => {
    style.onload = done;
    style.onerror = fail;
  });
  const look = document.createElement("style");
  look.textContent = LOOK;
  const target = document.createElement("div");
  root.replaceChildren(style, look, target);
  try {
    await Promise.all([styled, loadViewer()]);
  } catch {
    return "server";
  }
  try {
    CaveatReport.render(target, report);
  } catch {
    return "unreadable"; // An upload can hold anything that fits the format.
  }
}
