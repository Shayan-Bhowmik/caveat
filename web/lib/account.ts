import type { GoTrueClient, User } from "@supabase/auth-js";

// All three are public. The site can't do more with them than any visitor.
export const SUPABASE = process.env.NEXT_PUBLIC_SUPABASE_URL;
const KEY = process.env.NEXT_PUBLIC_SUPABASE_KEY;
export const API = process.env.NEXT_PUBLIC_API_URL ?? "https://caveat-ukdx.onrender.com";

export const canSignIn = !!SUPABASE && !!KEY;

let client: Promise<GoTrueClient> | undefined;

/** Made once for each visit, because the code that comes back from GitHub works only once. */
function login() {
  client ??= import("@supabase/auth-js").then(
    ({ GoTrueClient }) =>
      new GoTrueClient({
        url: `${SUPABASE}/auth/v1`,
        headers: { apikey: KEY! },
        storageKey: "caveat-login",
        flowType: "pkce",
      }),
  );
  return client;
}

/** Tells who is signed in, now and after every change, also one in another tab. */
export function followLogin(tell: (user: User | null) => void, fail: (why: string) => void) {
  let stop = () => {};
  let gone = false;
  const cameBack = /[?&#](code|error)=/.test(location.href);
  login()
    .then(async (auth) => {
      const { data } = await auth.getSession();
      if (cameBack) history.replaceState(history.state, "", location.pathname);
      if (gone) return;
      if (cameBack && !data.session) fail("GitHub didn’t sign you in. Please try again.");
      const { subscription } = auth.onAuthStateChange((_, session) =>
        tell(session?.user ?? null),
      ).data;
      stop = subscription.unsubscribe;
    })
    .catch(() => fail("The login couldn’t be loaded. Reload the page to try again."));
  return () => {
    gone = true;
    stop();
  };
}

export async function signIn() {
  const { error } = await (
    await login()
  ).signInWithOAuth({
    provider: "github",
    options: { redirectTo: `${location.origin}/account` },
  });
  if (error) throw new Error("GitHub can’t be opened right now. Try again soon.");
}

export async function signOut() {
  const { error } = await (await login()).signOut({ scope: "local" }); // Only on this device.
  if (error) throw new Error("You are still signed in, because the login server didn’t answer.");
}

let lastAwake = 0;

/** The free server sleeps after 15 quiet minutes. Asking this again and again changes nothing. */
async function wake() {
  const end = Date.now() + 90_000;
  while (Date.now() - lastAwake > 10 * 60_000) {
    try {
      const wait = AbortSignal.timeout(Math.max(1, end - Date.now()));
      if ((await fetch(`${API}/health`, { signal: wait })).ok) {
        lastAwake = Date.now();
        return;
      }
    } catch {
      // Not awake yet.
    }
    if (Date.now() > end) throw new Error("The server doesn’t answer. Try again in a few minutes.");
    await new Promise((done) => setTimeout(done, 2000));
  }
}

/** One request to the API as the user who is signed in. */
export async function ask<T>(method: string, path: string, body?: object): Promise<T> {
  await wake();
  const { data } = await (await login()).getSession();
  const answer = await fetch(API + path, {
    method,
    headers: {
      Authorization: `Bearer ${data.session?.access_token}`,
      ...(body && { "Content-Type": "application/json" }),
    },
    body: body && JSON.stringify(body),
  }).catch(() => {
    throw new Error("The server can’t be reached. Check your connection and try again.");
  });
  if (answer.ok) return answer.status === 204 ? (undefined as T) : answer.json();
  if (answer.status === 401) await signOut();
  const { detail } = await answer.json().catch(() => ({}));
  throw new Error(detail ? `${detail}.` : "Something went wrong on the server. Try again soon.");
}
