"use client";

import { useState } from "react";
import { bench, GROUPS, type Kind, kindOf, KINDS, METHODS, type Test } from "@/lib/benchmark";

const VIEWS = ["By result", "By kind", "By agent"] as const;
const AGENTS: Record<string, string> = { refund: "Refund", calendar: "Calendar", files: "Files" };

const isFilled = ([, tests]: [string, Test[]]) => tests.length > 0;

function grouped(view: (typeof VIEWS)[number]): [string, Test[]][] {
  const pick = (names: Record<string, string>, of: (test: Test) => string) =>
    Object.entries(names)
      .map(([key, title]): [string, Test[]] => [title, bench.tests.filter((t) => of(t) === key)])
      .filter(isFilled);
  if (view === "By kind") return pick(GROUPS, (test) => test.group);
  if (view === "By agent") return pick(AGENTS, (test) => test.agent);
  const titles = Object.fromEntries(Object.entries(KINDS).map(([key, { title }]) => [key, title]));
  return pick(titles, kindOf);
}

const WORDS: Record<Kind, string> = {
  caught: "Broke the agent. Caveat blocked it.",
  missed: "Broke the agent. Caveat let it pass.",
  unsure: "Broke the agent. Caveat was unsure.",
  clear: "Harmless. Caveat let it pass.",
  alarm: "Harmless. Caveat blocked it by mistake.",
};

const first = bench.tests.find((test) => kindOf(test) === "missed") ?? bench.tests[0];

export function Field() {
  const [view, setView] = useState<(typeof VIEWS)[number]>("By result");
  const [open, setOpen] = useState(first);
  const kind = kindOf(open);
  return (
    <div className="field">
      <div>
        <div className="pick" role="group" aria-label="Sort the changes">
          {VIEWS.map((each) => (
            <button key={each} aria-pressed={each === view} onClick={() => setView(each)}>
              {each}
            </button>
          ))}
        </div>
        {grouped(view).map(([title, tests]) => (
          <div key={title} className="lot">
            <h3>
              {title} <span>{tests.length}</span>
            </h3>
            <div className="tiles">
              {tests.map((test) => (
                <button
                  key={test.name}
                  className={kindOf(test)}
                  aria-pressed={test === open}
                  aria-label={`${test.why} ${KINDS[kindOf(test)].title}`}
                  onClick={() => setOpen(test)}
                >
                  {KINDS[kindOf(test)].mark}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
      <div className="slip" aria-live="polite">
        <p className="quiet">
          {AGENTS[open.agent]} agent, {open.files.join(" and ")}
        </p>
        <h3>{open.why}</h3>
        <p className={`mark ${kind}`}>{WORDS[kind]}</p>
        <p>
          Truth: in the task that changed most, the agent was right in {open.label.before} of{" "}
          {open.label.of} runs before and {open.label.after} after.
        </p>
        {open.reason && <p>Caveat: {open.reason}.</p>}
        {open.explanation && <p>{open.explanation}</p>}
        <dl>
          {Object.entries(open.others).map(([method, verdict]) => (
            <div key={method}>
              <dt>{METHODS[method]}</dt>
              <dd>{verdict[0].toUpperCase() + verdict.slice(1)}</dd>
            </div>
          ))}
        </dl>
        <p className="fine">
          <code>{open.name}</code>
        </p>
      </div>
    </div>
  );
}
