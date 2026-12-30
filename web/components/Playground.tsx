"use client";

import { useEffect, useRef, useState } from "react";
import data from "@/data/playground.json";
import { isCalm } from "@/lib/motion";

type Step = {
  tool: string;
  arguments: Record<string, unknown> | null;
  result: unknown;
  from: string;
};

const KNOWN = 2; // The test itself already ran the old agent and all edits.
const PAUSE = 1300;
const AGENTS: Record<string, string> = {
  files: "File sorter",
  calendar: "Calendar assistant",
  refund: "Refund assistant",
};
const capital = (text: string) => text[0].toUpperCase() + text.slice(1);
const inputs = (step: Step) =>
  Object.entries(step.arguments ?? {})
    .map(([name, value]) => `${name}: ${JSON.stringify(value)}`)
    .join(", ");

export function Playground() {
  const [change, setChange] = useState(0);
  const [guess, setGuess] = useState<number | null>(null);
  const [shown, setShown] = useState(KNOWN); // How many mixes of the search are visible.
  const [playing, setPlaying] = useState(false);
  const [mix, setMix] = useState(1);
  const [run, setRun] = useState(0);
  const result = useRef<HTMLHeadingElement>(null);

  const test = data[change];
  const current = test.mixes[mix];
  const steps = current.runs[run].steps as Step[];
  const { ok, problems } = current.runs[run];
  const done = shown === test.mixes.length;

  function open(index: number) {
    setMix(index);
    setRun(0);
  }

  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => {
      setShown(shown + 1);
      open(shown);
      if (shown + 1 === test.mixes.length) setPlaying(false);
    }, PAUSE);
    return () => clearTimeout(timer);
  }, [playing, shown, test]);

  useEffect(() => {
    if (done) result.current?.focus({ preventScroll: true });
  }, [done]);

  function find() {
    if (!isCalm()) return setPlaying(true);
    setShown(test.mixes.length);
    open(test.mixes.length - 1);
  }

  function restart(next: number) {
    setChange(next);
    setGuess(null);
    setPlaying(false);
    setShown(KNOWN);
    open(1);
  }

  return (
    <div className="play">
      <div className="pick" role="group" aria-label="The agent that was changed">
        {data.map((each, i) => (
          <button key={each.name} aria-pressed={i === change} onClick={() => restart(i)}>
            {AGENTS[each.agent]}
          </button>
        ))}
      </div>

      <div className="win">
        <div className="wb">
          <span className="dots" />
          <b className="path">{AGENTS[test.agent]}</b>
          <span className="grow" />
          <span className="stat">Recorded runs</span>
        </div>
        <div className="board">
          <section aria-label="The task and the edits">
            <p className="quiet">The task</p>
            <p className="task">{test.request}</p>
            <p className="quiet">{test.why}</p>
            <h2>Which edit broke it?</h2>
            <div className="edits" role="group" aria-label="Your guess">
              {test.edits.map((edit, i) => {
                const number = i + 1;
                const inMix = current.edits.includes(number);
                const found = done && number === test.guilty;
                return (
                  <button
                    key={number}
                    className={`df ${inMix ? "" : "off"} ${found ? "hit cause" : ""}`}
                    aria-pressed={guess === number}
                    disabled={playing || done}
                    onClick={() => setGuess(number)}
                  >
                    <b>
                      {number}
                      <small>{edit.file}</small>
                    </b>
                    <span>
                      <s>{edit.before || "(no line here)"}</s>
                      <u>{edit.after}</u>
                      <em>
                        {found ? "Guilty. " : ""}
                        {guess === number ? "Your guess. " : ""}
                        {inMix ? "In this mix" : "Left out of this mix"}
                      </em>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          <section aria-label="The recorded runs">
            <div className="verdict" aria-live="polite">
              {done ? (
                <>
                  <h2 ref={result} tabIndex={-1}>
                    Edit {test.guilty} is guilty.
                  </h2>
                  <p>
                    {guess === test.guilty && "You found it too. "}
                    {guess && guess !== test.guilty ? `You picked edit ${guess}. ` : ""}
                    Caveat needed {test.new_runs} new runs to prove it. Pick any line below to see
                    its runs.
                  </p>
                  <button className="btn alt" onClick={() => restart((change + 1) % data.length)}>
                    Try the next agent
                  </button>
                </>
              ) : (
                <>
                  <h2>
                    {playing
                      ? "Testing smaller mixes…"
                      : guess
                        ? `Edit ${guess}?`
                        : "Pick an edit."}
                  </h2>
                  <p>
                    {playing
                      ? `Now: ${current.name}.`
                      : "The agent worked before and fails with all six edits. Guess first, then play back how Caveat found out."}
                  </p>
                  <button className="btn" disabled={playing} onClick={find}>
                    Find the cause
                  </button>
                </>
              )}
            </div>
            <ol className="mixes">
              {test.mixes.slice(0, shown).map((each, i) => (
                <li key={each.name}>
                  <button aria-pressed={i === mix} disabled={playing} onClick={() => open(i)}>
                    <span>{capital(each.name)}</span>
                    <b className={each.passed < each.runs.length ? "x" : undefined}>
                      {each.passed} of {each.runs.length} right
                    </b>
                  </button>
                </li>
              ))}
            </ol>
          </section>

          <section className="trace" aria-label="One recorded run">
            <div className="vh">
              <h2>{capital(current.name)}</h2>
              <div className="pips" role="group" aria-label="Runs">
                {current.runs.map((each, i) => (
                  <button
                    key={each.seed}
                    className={each.ok ? undefined : "x"}
                    aria-pressed={i === run}
                    aria-label={`Run ${i + 1}, ${each.ok ? "right" : "wrong"}`}
                    disabled={playing}
                    onClick={() => setRun(i)}
                  >
                    {i + 1}
                  </button>
                ))}
              </div>
            </div>
            <ol className="calls">
              {steps.map((step, i) => (
                <li key={i}>
                  <code>
                    {step.tool}({inputs(step)})
                  </code>
                  <code className="d">{JSON.stringify(step.result)}</code>
                  <small>
                    {step.from === "fake" ? "Answered by a fake" : "Answered from the recording"}
                  </small>
                </li>
              ))}
            </ol>
            <div className={`outcome ${ok ? "" : "bad"}`}>
              <b>
                Run {run + 1} was {ok ? "right" : "wrong"}
              </b>
              {problems.map((problem) => (
                <code key={problem}>{problem}</code>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
