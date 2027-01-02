"use client";

import { type FormEvent, useEffect, useState } from "react";
import { ask, canSignIn, signIn, signOut } from "@/lib/account";
import { CopyCommand } from "./CopyCommand";
import { PageHead } from "./PageHead";
import { PageLink } from "./PageLink";
import { useAccount } from "./useAccount";
import { useQuestion } from "./useQuestion";

type Token = { id: string; name: string; created: string };

const day = (date: string) => new Date(date).toLocaleDateString("en-GB", { dateStyle: "long" });

export function Account() {
  const { user, busy, problem, status, setNote, run } = useAccount();
  const [confirm, question] = useQuestion(act);
  const [tokens, setTokens] = useState<Token[]>();
  const [fresh, setFresh] = useState("");

  const load = async () => setTokens(await ask<Token[]>("GET", "/tokens"));

  /** Like run, but for what the user starts. The last message is old then. */
  function act(action: () => Promise<void>) {
    setNote("");
    return run(action);
  }

  const id = user?.id;
  useEffect(() => {
    if (id) run(load);
    setTokens(undefined);
    setFresh("");
  }, [id]);

  function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const name = new FormData(form).get("name");
    act(async () => {
      const { token } = await ask<{ token: string }>("POST", "/tokens", { name: name as string });
      setFresh(token);
      setNote("Your new token is ready. Copy it now, because it is never shown again.");
      form.reset();
      await load();
    });
  }

  const remove = ({ id, name }: Token) =>
    confirm({
      title: "Remove this token?",
      text: `“${name}” stops working at once. Reports that it uploaded stay.`,
      yes: "Remove token",
      action: async () => {
        await ask("DELETE", `/tokens/${id}`);
        setFresh(""); // It could be the one that was just made.
        setNote(`“${name}” is removed.`);
        await load();
      },
    });

  const removeAccount = () =>
    confirm({
      title: "Delete everything?",
      text: "Your account, tokens and reports are deleted at once, and every report link stops working. Nobody can undo this.",
      yes: "Delete my account",
      action: async () => {
        await ask("DELETE", "/account");
        setNote("Your account and everything in it are deleted.");
        await signOut();
      },
    });

  const name = user?.user_metadata.user_name ?? user?.email;

  return (
    <>
      <section className="panel start account">
        <PageHead
          title={["Your", "account."]}
          lead={
            user
              ? `You are signed in as ${name}.`
              : "You only need one to share reports. Testing your agent works without it."
          }
        >
          {!canSignIn && <p className="quiet">Signing in isn’t set up on this copy of the site.</p>}
          {canSignIn && user === undefined && <p className="quiet">Checking your login.</p>}
          <noscript>
            <p className="quiet">Signing in needs JavaScript.</p>
          </noscript>
          {user === null && (
            <button className="btn" disabled={busy} onClick={() => act(signIn)}>
              Continue with GitHub
            </button>
          )}
          {user && (
            <div className="row">
              <PageLink className="btn" href="/dashboard">
                See my reports
              </PageLink>
              <button className="btn alt" disabled={busy} onClick={() => act(signOut)}>
                Sign out
              </button>
            </div>
          )}
        </PageHead>
        <p role="status">{status}</p>
        <p role="alert">{problem}</p>

        {user === null && (
          <ul className="needs">
            <li>
              <h2>What we get</h2>
              <p>Your name, picture and email address from GitHub. Never your code.</p>
            </li>
            <li>
              <h2>What we save</h2>
              <p>That, your upload tokens as a hash, and the reports that you upload.</p>
            </li>
            <li>
              <h2>How to leave</h2>
              <p>
                Delete your account here at any time. You can also take back the access{" "}
                <a href="https://github.com/settings/applications">on GitHub</a>.
              </p>
            </li>
          </ul>
        )}

        {user && (
          <div className="duo">
            <section className="cell plain">
              <h2>Upload tokens</h2>
              <p>
                A token lets a computer upload reports to your account. It can’t read, change or
                delete anything. To use it there, run <b>caveat login</b>, then <b>caveat share</b>.
              </p>
              {fresh && <CopyCommand command={fresh} />}
              <form onSubmit={create}>
                <label htmlFor="name">Name of the new token</label>
                <div className="row">
                  <input
                    id="name"
                    name="name"
                    placeholder="My laptop"
                    maxLength={100}
                    pattern=".*\S.*"
                    title="At least one letter or number"
                    autoComplete="off"
                    required
                  />
                  <button className="btn" disabled={busy}>
                    Create token
                  </button>
                </div>
              </form>
              {tokens?.length === 0 && <p>You have no tokens yet.</p>}
              {!tokens && !busy && (
                <button className="btn alt" onClick={() => act(load)}>
                  Load my tokens again
                </button>
              )}
              <ul className="tokens">
                {tokens?.map((token) => (
                  <li key={token.id}>
                    <div>
                      <h3>{token.name}</h3>
                      <p className="quiet">Made on {day(token.created)}</p>
                    </div>
                    <button
                      disabled={busy}
                      aria-label={`Remove ${token.name}`}
                      onClick={() => remove(token)}
                    >
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            </section>
            <section className="cell plain">
              <h2>Delete account</h2>
              <p>
                This removes your login, your tokens and all your reports. Links that you shared
                stop working.
              </p>
              <button className="btn alt" disabled={busy} onClick={removeAccount}>
                Delete account
              </button>
            </section>
          </div>
        )}
      </section>

      {question}
    </>
  );
}
