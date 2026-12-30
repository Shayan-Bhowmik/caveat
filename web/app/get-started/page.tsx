import type { Metadata } from "next";
import { PageHead } from "@/components/PageHead";
import { PageLink } from "@/components/PageLink";
import { Terminal } from "@/components/Terminal";
import agent from "@/data/agent.json";
import first from "@/data/first_run.json";
import start from "@/data/start.json";
import { REPO } from "@/lib/pages";
import { memory } from "@/lib/product";

export const metadata: Metadata = {
  title: "Get started",
  description:
    "Install Caveat, record a sample agent, break it with one edit and let Caveat find that edit. Every command on this page was run in a fresh copy.",
};

const printed = new Map(first.steps.map((step) => [step.command, step]));
const seconds = first.steps.reduce((sum, step) => sum + step.seconds, 0);
const minutes = Math.ceil(seconds / 60);
const day = new Date(first.date).toLocaleDateString("en-GB", {
  dateStyle: "long",
  timeZone: "UTC",
});

const NEEDS = [
  ["Windows with Git Bash", "The setup scripts are made for it. Mac and Linux are not tested."],
  [
    `An NVIDIA card with ${Math.ceil(Number(memory.gigabytes))} GB free`,
    `The model used ${memory.gigabytes} GB on our 6 GB laptop card.`,
  ],
  ["Python 3.12", "The setup script looks for exactly this version."],
  ["10 GB of disk space", "For the models, their server and your runs."],
];

const QUESTIONS = [
  {
    who: "record",
    ask: "Does it work with my agent?",
    answer:
      "If it’s written in plain Python and can use a local Qwen model through me, yes. LangGraph isn’t supported yet.",
  },
  {
    who: "replay",
    ask: "Will it send real emails or payments?",
    answer:
      "Not in a test. While you record, a tool marked “reads” really runs. One marked “fake” never does. One marked “changes” is refused unless you allow it. Code that skips me isn’t stopped, so only test code that you trust.",
  },
  {
    who: "compare",
    ask: "Can’t I just use pip install caveat?",
    answer:
      "It works, but version 0.0.1 is an early one without blame and report, and it can’t download the model for you. Use the repo for now.",
  },
  {
    who: "blame",
    ask: "Can it run in GitHub Actions?",
    answer:
      "The check that your last test still fits your files needs no graphics card: caveat verify. A ready-made action isn’t there yet.",
  },
];

export default function GetStarted() {
  return (
    <>
      <section className="panel start">
        <PageHead
          title={["Your first", "real test."]}
          lead={`Five steps, from an empty folder to the edit that broke an agent. We ran these commands in a fresh copy on ${day}. They took about ${minutes} minutes, without the downloads.`}
        />
        <ul className="needs">
          {NEEDS.map(([what, why]) => (
            <li key={what}>
              <h2>{what}</h2>
              <p>{why}</p>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel">
        <ol className="todo">
          {start.steps.map(({ name, why, commands }, i) => (
            <li key={name}>
              <div>
                <p className="quiet">Step {i + 1}</p>
                <h2>{name}</h2>
                <p className="lead">{why}</p>
              </div>
              <Terminal name={name} steps={commands.map((command) => printed.get(command)!)} />
            </li>
          ))}
        </ol>
        <p className="fine">
          This is what the commands really printed, with only the end of long outputs. The model
          files were already on this PC, so the two download commands show that they found them.
        </p>
      </section>

      <section className="panel">
        <div className="head">
          <h2>Then your own agent.</h2>
          <p className="lead">
            Caveat needs one small file that runs a task, and a few settings. These are the ones of
            the sample agent.
          </p>
        </div>
        <div className="duo">
          {Object.entries(agent).map(([file, text]) => (
            <div key={file} className="cell plain">
              <h3>{file}</h3>
              <pre tabIndex={0} role="region" aria-label={file}>
                {text}
              </pre>
            </div>
          ))}
        </div>
        <ul className="files">
          <li>
            <a href={`${REPO}/tree/main/agents/refund`}>
              See all files of this agent <code>agents/refund</code>
            </a>
          </li>
        </ul>
      </section>

      <section className="panel ask">
        <div className="head">
          <h2>Ask the helpers.</h2>
          <p className="lead">Before you spend time on it.</p>
        </div>
        <img className="hill" src="/crew/hill.webp" alt="" loading="lazy" />
        <dl className="talk">
          {QUESTIONS.map(({ who, ask, answer }) => (
            <div key={who}>
              <dt className="u">{ask}</dt>
              <dd className="said">
                <img src={`/crew/${who}.webp`} alt="" loading="lazy" />
                <p className="a">{answer}</p>
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="panel end">
        <h2>
          <span>Break it here.</span> <span>Not in public.</span>
        </h2>
        <div className="row">
          <a className="btn" href={REPO}>
            Open GitHub
          </a>
          <PageLink className="btn alt" href="/how-it-works">
            See how it works
          </PageLink>
        </div>
      </section>
    </>
  );
}
