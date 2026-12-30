import type { Metadata } from "next";
import { Field } from "@/components/Field";
import { PageHead } from "@/components/PageHead";
import { PageLink } from "@/components/PageLink";
import { bench, kindOf, METHODS, whole } from "@/lib/benchmark";
import { REPO } from "@/lib/pages";

export const metadata: Metadata = {
  title: "Benchmark",
  description:
    "How often Caveat is right, measured once on changes it had never seen. Every miss is listed and explained, and so are the limits of the test.",
};

const { breaks_caught: caught, false_alarms: alarms } = bench.goals;
const goals = Object.values(bench.goals);
const methods = Object.entries(bench.methods);
const ours = bench.methods.caveat;
const better = methods.filter(([, each]) => each.break.block > ours.break.block);
const COUNT = ["No", "One", "Two", "Three", "Four"];
const loud = better.map(([, each]) => each.harmless.block);
const times = Math.round(ours.new_runs / bench.methods.final_answer.new_runs);

const wrong = bench.tests.filter((test) => ["missed", "unsure", "alarm"].includes(kindOf(test)));
const stepless = bench.tests.filter((test) => test.explanation && !wrong.includes(test));
const notBlamed = bench.several.filter((test) => test.blame !== "right");
const plain = (name: string) => name.replace(/^multi_/, "").replaceAll("_", " ");

const FAIR = [
  {
    who: "decide",
    name: "The truth came first",
    text: `Each change ran ${bench.tests[0].label.of} times and was judged by what really happened in the end, before Caveat saw it.`,
  },
  {
    who: "replay",
    name: "The settings were locked",
    text: `They were chosen on ${bench.tuning} other changes. The final ${bench.tests.length} ran once, after that.`,
  },
  {
    who: "compare",
    name: "Harmless changes count",
    text: `${alarms.of} of the ${bench.tests.length} change nothing that matters. A tool that flags everything is useless.`,
  },
  {
    who: "record",
    name: "The misses are public",
    text: "The changes, the truth and every verdict are in the repo. Nothing was fixed and run again after we saw the result.",
  },
];

const FILES = [
  ["bench/RESULTS.md", "All results in tables"],
  ["bench/results/final.json", "Every verdict of the final test"],
  ["bench/changes.json", "The changes"],
  ["bench/labels.json", "What each change really does"],
];

export default function Benchmark() {
  return (
    <>
      <section className="panel start">
        <PageHead
          title={[`${caught.hits} of ${caught.of} caught.`, `${alarms.hits} false alarms.`]}
          lead={`Tested once on ${bench.tests.length} changes that Caveat had never seen. It’s a small benchmark that we made ourselves, so read the limits too.`}
        />
        <ul className="goals">
          {goals.map(({ goal, target, hits, of, met, range }) => (
            <li key={goal}>
              <h2>{goal}</h2>
              <p className="huge">
                {hits}
                <span> of {of}</span>
              </p>
              <div className="range" aria-hidden="true">
                <i
                  style={{ left: whole(range.cautious[0]), right: whole(1 - range.cautious[1]) }}
                />
                <b style={{ left: whole(range.simple[0]), right: whole(1 - range.simple[1]) }} />
              </div>
              <p>
                Likely {whole(range.simple[0])} to {whole(range.simple[1])}. Cautious:{" "}
                {whole(range.cautious[0])} to {whole(range.cautious[1])}
              </p>
              <p>
                Goal: {target}. {met ? "Met" : "Not met"}
              </p>
            </li>
          ))}
        </ul>
        <p className="fine">
          The ranges show where the true rate may lie (95%). “Likely” treats every change as a test
          of its own. “Cautious” allows for having only three agents, whose tests share recordings.
          The step score leaves out {bench.steps_left_out} caught breaks that have no different step
          to name.
        </p>
      </section>

      <section className="panel">
        <div className="head">
          <h2>All {bench.tests.length}, one by one.</h2>
          <p className="lead">Pick a square to see what was changed and what every method said.</p>
        </div>
        <Field />
      </section>

      <section className="panel">
        <div className="head">
          <h2>{COUNT[better.length]} other methods caught more.</h2>
          <p className="lead">
            They also blocked {Math.min(...loud)} to {Math.max(...loud)} of the {alarms.of} harmless
            changes. Caveat blocked {alarms.hits}, but it needed about {times} times as many runs.
          </p>
        </div>
        <div className="scroller" tabIndex={0} role="region" aria-label="Comparison of methods">
          <table>
            <thead>
              <tr>
                <th scope="col">Method</th>
                <th scope="col">Breaks blocked, of {caught.of}</th>
                <th scope="col">Harmless blocked, of {alarms.of}</th>
                <th scope="col">New runs</th>
              </tr>
            </thead>
            <tbody>
              {methods.map(([name, { break: bad, harmless, new_runs }]) => (
                <tr key={name} className={name === "caveat" ? "ours" : undefined}>
                  <th scope="row">{METHODS[name]}</th>
                  <td>
                    <span className="meter">
                      <i style={{ width: whole(bad.block / caught.of) }} />
                    </span>
                    {bad.block}
                    {bad.unsure > 0 && <small> and {bad.unsure} Unsure</small>}
                  </td>
                  <td>
                    <span className="meter bad">
                      <i style={{ width: whole(harmless.block / alarms.of) }} />
                    </span>
                    {harmless.block}
                  </td>
                  <td>{new_runs.toLocaleString("en")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="fine">
          All methods judged the same saved runs. EvalView is a separate open-source tool, and only
          its strict comparison was used. This is no test of the whole product.
        </p>
      </section>

      <section className="panel">
        <div className="head">
          <h2>What went wrong.</h2>
          <p className="lead">
            Every miss, every Unsure and every search that found nothing, with the reason.
          </p>
        </div>
        <div className="misses">
          {[
            ...wrong.map((test) => ({
              ...test,
              said:
                kindOf(test) === "unsure"
                  ? "Unsure"
                  : kindOf(test) === "alarm"
                    ? "False alarm"
                    : "Missed",
              what: test.why,
            })),
            ...notBlamed.map((test) => ({
              ...test,
              said: "No edit blamed",
              what: `Six edits, with this one hidden among them: ${plain(test.name)}.`,
            })),
            ...stepless.map((test) => ({ ...test, said: "Caught, no step named", what: test.why })),
          ].map(({ name, said, what, explanation }) => (
            <details key={name}>
              <summary>
                <b className={said === "Unsure" || said.startsWith("Caught") ? undefined : "x"}>
                  {said}
                </b>
                <span>{what}</span>
              </summary>
              <p>{explanation}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="head">
          <h2>Read this with the score.</h2>
          <p className="lead">What these numbers can’t tell you.</p>
        </div>
        <ol className="notes">
          {bench.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ol>
      </section>

      <section className="panel">
        <div className="head">
          <h2>How it stays fair.</h2>
        </div>
        <div className="bento">
          {FAIR.map(({ who, name, text }, i) => (
            <div key={who} className={`cell ${i % 3 ? "c7" : "c5"}`}>
              <img className="top" src={`/crew/${who}.webp`} alt="" loading="lazy" />
              <h3>{name}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
        <ul className="files">
          {FILES.map(([file, what]) => (
            <li key={file}>
              <a href={`${REPO}/blob/main/${file}`}>
                {what} <code>{file}</code>
              </a>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel end">
        <h2>
          <span>Watch it</span> <span>find one.</span>
        </h2>
        <div className="row">
          <PageLink className="btn" href="/playground">
            Open the playground
          </PageLink>
          <PageLink className="btn alt" href="/get-started">
            Get started
          </PageLink>
        </div>
      </section>
    </>
  );
}
