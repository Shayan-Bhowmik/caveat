import { useState } from "react";
import { VERDICTS, type Test, day, many, rate } from "./Dashboard";

export type Charts = { tests: Test[]; blamed: { file: string; tests: number }[] };

/** One column for each test. Runs without a known result are drawn apart, never as right or wrong. */
export function PassRate({ tests, busy }: { tests?: Test[]; busy: boolean }) {
  const [picked, setPicked] = useState<number>();
  const shown = tests?.[picked ?? tests.length - 1];
  const used = (Object.keys(VERDICTS) as Test["verdict"][]).filter((verdict) =>
    tests?.some((test) => test.verdict === verdict),
  );
  return (
    <section className="cell plain" aria-labelledby="rate">
      <h2 id="rate">Pass rate</h2>
      <p>
        How often the new agent was right, in each of the last 20 tests at most. Every case counts
        the same.
      </p>
      {!shown && <p>{busy || tests ? "Loading the chart." : "The chart couldn’t be loaded."}</p>}
      {shown && (
        <>
          <div className="rate" onPointerLeave={() => setPicked(undefined)}>
            <div className="scale" aria-hidden="true">
              <span>100%</span>
              <span>50%</span>
              <span>0%</span>
            </div>
            <ol>
              {tests!.map((test, i) => (
                <li
                  key={i}
                  className={test === shown ? "on" : undefined}
                  onPointerEnter={() => setPicked(i)}
                  onClick={() => setPicked(i)}
                >
                  {test.unknown > 0 && (
                    <i className="unknown" style={{ height: `${test.unknown}%` }} />
                  )}
                  {test.unknown < 100 && (
                    <i className={test.verdict} style={{ height: `${test.right}%` }} />
                  )}
                  <span className="heard">
                    {day(test.tested)}: {VERDICTS[test.verdict]}, {rate(test)}
                  </span>
                </li>
              ))}
            </ol>
          </div>
          <p className="shown" aria-hidden="true">
            <b>{day(shown.tested)}</b> {VERDICTS[shown.verdict]}, {rate(shown)}
          </p>
          <ul className="key">
            {used.map((verdict) => (
              <li key={verdict}>
                <i className={verdict} /> {VERDICTS[verdict]}
              </li>
            ))}
            {tests!.some((test) => test.unknown > 0) && (
              <li>
                <i className="unknown" /> Result unknown
              </li>
            )}
          </ul>
        </>
      )}
    </section>
  );
}

export function Blamed({ files, busy }: { files?: Charts["blamed"]; busy: boolean }) {
  const most = files?.[0]?.tests ?? 1;
  return (
    <section className="cell plain" aria-labelledby="blamed">
      <h2 id="blamed">Most blamed files</h2>
      <p>Files with an edit that was proven guilty. Suspects don’t count.</p>
      {!files && <p>{busy ? "Loading the chart." : "The chart couldn’t be loaded."}</p>}
      {files?.length === 0 && (
        <p>
          Nothing yet. Run <b>caveat blame</b> after a blocked test, then share the report.
        </p>
      )}
      <ol className="blamed">
        {files?.map(({ file, tests }) => (
          <li key={file}>
            <span>{file}</span>
            <span>{many(tests, "test")}</span>
            <i style={{ width: `${(100 * tests) / most}%` }} />
          </li>
        ))}
      </ol>
    </section>
  );
}
