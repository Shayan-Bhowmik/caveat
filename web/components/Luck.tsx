"use client";

import { useState } from "react";
import how from "@/data/how.json";
import { percent } from "@/lib/product";

const TABLES: Record<string, (typeof how.tables)["5"]> = how.tables;
const SIZES = Object.keys(TABLES);

/** The words for a verdict. All verdicts come from Caveat's own code (scripts/site_data.py). */
function answer(runs: string, passed: number) {
  const { verdict } = TABLES[runs][passed];
  if (verdict === "block") return ["Block", "Too big for luck. The change broke this task."];
  if (verdict === "pass")
    return ["Pass", `The drop is smaller than ${how.drop * 100} points, so it doesn’t count.`];
  return runs === SIZES.at(-1)
    ? ["Unsure", "It could be luck, and all runs are used up. You decide."]
    : ["Run more", "It could be luck. Caveat runs both sides again before it decides."];
}

export function Luck() {
  const [runs, setRuns] = useState(SIZES[0]);
  const [passed, setPassed] = useState(2);
  const row = TABLES[runs][passed];
  const [verdict, why] = answer(runs, passed);
  const most = Math.max(...row.luck);

  function choose(size: string) {
    setPassed(Math.round((passed / Number(runs)) * Number(size)));
    setRuns(size);
  }

  return (
    <div className="luckbox">
      <div className="controls">
        <div className="pick" role="group" aria-label="Runs on each side">
          {SIZES.map((size) => (
            <button key={size} aria-pressed={size === runs} onClick={() => choose(size)}>
              {size} runs
            </button>
          ))}
        </div>
        <label>
          Runs that still pass after the change: <b>{passed}</b>
          <input
            type="range"
            min={0}
            max={runs}
            value={passed}
            onChange={(event) => setPassed(Number(event.target.value))}
          />
        </label>
        <div className="answer" aria-live="polite">
          <p>
            Before, {runs} of {runs} passed. After, {passed} of {runs}. If the change did nothing, a
            drop this big happens in <b>{percent(row.chance)}</b> of tests.
          </p>
          <h3 className={row.verdict}>{verdict}</h3>
          <p>{why}</p>
        </div>
      </div>
      <figure>
        <div className="bars" aria-hidden="true">
          {row.luck.map((share, count) => (
            <div key={count} className={count <= passed ? "tail" : undefined}>
              <i style={{ height: `${Math.max(0.6, (share / most) * 100)}%` }} />
              <span>{count}</span>
            </div>
          ))}
        </div>
        <figcaption>
          Runs that would pass if only luck decided. The yellow bars are as bad as your result, or
          worse.
        </figcaption>
      </figure>
      <p className="fine">
        This is Fisher’s exact test, with the limits that Caveat uses for an agent with {how.cases}{" "}
        tasks. To block, the chance must be {percent(how.chance)} or less, so that {how.cases} tasks
        together don’t raise false alarms. Breaking a rule such as “never pay before checking” can
        block too, even when the pass rate barely moves.
      </p>
    </div>
  );
}
