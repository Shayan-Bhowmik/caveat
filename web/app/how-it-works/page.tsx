import type { Metadata } from "next";
import { Luck } from "@/components/Luck";
import { PageHead } from "@/components/PageHead";
import { PageLink } from "@/components/PageLink";
import how from "@/data/how.json";
import { guilty, product } from "@/lib/product";

export const metadata: Metadata = {
  title: "How it works",
  description:
    "Caveat records your agent while it works, replays it after a change, and tests your edits in smaller and smaller mixes until one is left.",
};

const sizes = Object.keys(how.tables);
const cases = Object.keys(product.cases).length;
const { before, after, step } = product.difference;

const LAYERS = [
  {
    who: "record",
    name: "Record",
    text: "Every model reply and tool call is saved while the agent still works. Passwords and keys that it recognises are removed first.",
    fact: `${product.old.runs} runs of each of ${cases} tasks`,
  },
  {
    who: "replay",
    name: "Replay",
    text: "The changed agent gets the same tasks. The model runs for real, but every tool call is answered from the recording or by a fake. If neither fits, the run stops and says so.",
    fact: `${product.new.runs} new runs of each task, and no real refund`,
  },
  {
    who: "compare",
    name: "Compare",
    text: "Both groups of runs are lined up. The first step where they differ is marked.",
    fact: `Step ${step}: ${before} became ${after}`,
  },
  {
    who: "decide",
    name: "Decide",
    text: `Fixed rules check every run. Then statistics ask if the drop is too big for luck. While that is unclear, each side grows from ${sizes.join(" to ")} runs. No AI judges the result.`,
    fact: `Right before: ${product.old.passed} of ${product.old.runs}. After: ${product.new.passed} of ${product.new.runs}`,
  },
  {
    who: "blame",
    name: "Blame",
    text: "Your edits are tested in smaller and smaller mixes until one is left. It must break the agent alone, and the agent must work without it. Edits that only break it together are named together.",
    fact: `Edit ${product.guilty} of ${product.edits.length}: ${guilty.file}, line ${guilty.line}`,
  },
];

const LIMITS = [
  {
    who: "decide",
    name: "It doesn’t judge writing",
    text: "It checks facts: which tools were called, with what, and how things ended. It can’t tell you if a reply is friendly.",
  },
  {
    who: "replay",
    name: "It doesn’t see into tools that only read",
    text: "Such a tool gives its recorded answer, so new code inside it doesn’t run in a test. Caveat warns you about that. Record again after a change like this.",
  },
  {
    who: "compare",
    name: "It doesn’t guess",
    text: "A small drop often ends as Unsure, because a few runs can’t tell it from luck. An Unsure never becomes a Pass.",
  },
  {
    who: "record",
    name: "It doesn’t watch live agents",
    text: "It tests a change on your computer before you ship it. The small local model may act differently from a larger one, and a fake tool is only as good as the person who wrote it.",
  },
];

export default function HowItWorks() {
  return (
    <>
      <section className="panel start">
        <PageHead
          title={["Five helpers.", "One answer."]}
          lead="Each helper does one job and hands its result to the next. The facts on the cards come from one real test of a small refund agent."
        />
        <ol className="layers">
          {LAYERS.map(({ who, name, text, fact }) => (
            <li key={who} className={who}>
              <div>
                <h2>{name}</h2>
                <p>{text}</p>
                <p className="fact">{fact}</p>
              </div>
              <img src={`/crew/${who}.webp`} alt="" />
            </li>
          ))}
        </ol>
      </section>

      <section className="panel">
        <div className="head">
          <h2>How sure is sure enough?</h2>
          <p className="lead">
            Even a good agent fails now and then. Move the slider and see when a drop is too big for
            luck.
          </p>
        </div>
        <Luck />
      </section>

      <section className="panel">
        <div className="head">
          <h2>What it won’t do.</h2>
          <p className="lead">Know these limits before you trust a result.</p>
        </div>
        <div className="bento">
          {LIMITS.map(({ who, name, text }, i) => (
            <div key={who} className={`cell ${i % 3 ? "c7" : "c5"}`}>
              <img className="top" src={`/crew/${who}.webp`} alt="" loading="lazy" />
              <h3>{name}</h3>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="panel end">
        <h2>
          <span>See it catch</span> <span>a real one.</span>
        </h2>
        <div className="row">
          <PageLink className="btn" href="/playground">
            Open the playground
          </PageLink>
          <PageLink className="btn alt" href="/benchmark">
            See the benchmark
          </PageLink>
        </div>
      </section>
    </>
  );
}
