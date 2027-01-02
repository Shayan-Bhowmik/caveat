import type { User } from "@supabase/auth-js";
import { useEffect, useState } from "react";
import { canSignIn, followLogin } from "@/lib/account";

/** Who is signed in, and one place for what is going on and what went wrong. */
export function useAccount() {
  const [user, setUser] = useState<User | null>(); // undefined: not known yet.
  const [running, setRunning] = useState(0);
  const [slow, setSlow] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const busy = running > 0;

  useEffect(() => {
    if (!canSignIn) return;
    return followLogin(setUser, (why) => {
      setUser(null);
      setProblem(why);
    });
  }, []);

  useEffect(() => {
    setSlow(false);
    if (!busy) return;
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(timer);
  }, [busy]);

  async function run(action: () => Promise<void>) {
    setRunning((n) => n + 1);
    setProblem("");
    try {
      await action();
    } catch (error) {
      setNote("");
      setProblem((error as Error).message);
    }
    setRunning((n) => n - 1);
  }

  const waiting = slow ? "The server is waking up. That can take about a minute." : "One moment.";
  return { user, busy, problem, status: busy ? waiting : note, setNote, run };
}
