"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";
import { type Problem, type Shared, readReport, show } from "@/lib/shared";
import { PageHead } from "./PageHead";
import { PageLink } from "./PageLink";

const PROBLEMS: Record<Problem, { title: [string, string]; text: ReactNode }> = {
  missing: {
    title: ["Nothing", "here."],
    text: (
      <>
        There is no report at this link, or its owner made it private. If it’s yours,{" "}
        <PageLink href="/account">sign in</PageLink> and open the link again.
      </>
    ),
  },
  offline: {
    title: ["You are", "offline."],
    text: "Connect to the internet, then try again.",
  },
  server: {
    title: ["No answer", "yet."],
    text: "The server can’t be reached. Check your connection, or try again in a few minutes.",
  },
  database: {
    title: ["Still", "asleep."],
    text: "The server works, but its database is paused or can’t be reached. Try again later.",
  },
  unreadable: {
    title: ["Can’t show", "this one."],
    text: "The data of this report doesn’t fit together, so there is nothing we can show. Ask the person who sent the link to make the report again.",
  },
  busy: {
    title: ["One", "moment."],
    text: "Too many requests came from your connection. Wait a minute, then try again.",
  },
};

const WHO = {
  sample:
    "A real test of our sample agent, from the benchmark. This page is stored in the website.",
  unlisted:
    "A Caveat user uploaded this report. We didn’t check that the result is real. Anyone with this link can read it.",
  private: "This report is private. Only you can see it.",
};

export function SharedReport({ id, sample }: { id: string; sample?: object }) {
  const [found, setFound] = useState<Shared | Problem | undefined>(
    sample && { visibility: "sample", report: sample },
  );
  const [waiting, setWaiting] = useState("Opening the report.");
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (found) return;
    let gone = false;
    const say = (text: string) => !gone && setWaiting(text);
    const timer = setTimeout(
      () => say("The server is waking up. That can take about a minute."),
      4000,
    );
    readReport(id, () => say("The server is awake, and waits for its database.")).then((answer) => {
      clearTimeout(timer);
      if (!gone) setFound(answer);
    });
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, [id, found]);

  const shared = typeof found === "object" ? found : undefined;
  useEffect(() => {
    if (shared) show(host.current!, shared.report).then((problem) => problem && setFound(problem));
  }, [shared]);

  if (shared)
    return (
      <section className="panel start shared">
        <p className="quiet">
          {WHO[shared.visibility]} <PageLink href="/">What is Caveat?</PageLink>
        </p>
        <noscript>
          <p className="lead">This report needs JavaScript to show its data.</p>
        </noscript>
        <div ref={host} />
      </section>
    );

  const problem = typeof found === "string" ? PROBLEMS[found] : undefined;
  return (
    <section className="panel start shared">
      <div role="status">
        <PageHead title={problem?.title ?? ["One", "moment."]} lead={problem?.text ?? waiting}>
          <noscript>
            <p className="quiet">This report needs JavaScript to show its data.</p>
          </noscript>
        </PageHead>
      </div>
      {problem && (
        <div className="row">
          {found !== "missing" && found !== "unreadable" && (
            <button
              className="btn"
              onClick={() => {
                setWaiting("Opening the report.");
                setFound(undefined);
              }}
            >
              Try again
            </button>
          )}
          <PageLink className="btn alt" href="/r/sample">
            See a sample report
          </PageLink>
        </div>
      )}
    </section>
  );
}
