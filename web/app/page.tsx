import { Bento } from "@/components/Bento";
import { BigLine } from "@/components/BigLine";
import { CopyCommand } from "@/components/CopyCommand";
import { Crew } from "@/components/Crew";
import { PageLink } from "@/components/PageLink";
import { Tour } from "@/components/Tour";
import { paid, product, replies } from "@/lib/product";

const days = product.why.match(/\d+ days/)?.[0];

const FACTS = [
  "Runs on your laptop",
  "No API key",
  "No bill",
  "Open source",
  "Python 3.12",
  "Qwen3.5-4B",
  "llama.cpp",
  "No AI judge",
];

const QUESTIONS = [
  {
    who: "replay",
    ask: "Does a test call my real tools?",
    answer:
      "No. I answer each call from the recording or with a fake. If neither fits, I stop the run and say so. I’m not a sandbox though, so only test code that you trust.",
  },
  {
    who: "decide",
    ask: "Does an AI decide whether my agent passed?",
    answer:
      "No. Fixed checks and statistics do. The answer is Pass, Block or Unsure, and an Unsure never turns into a Pass.",
  },
  {
    who: "compare",
    ask: "What can it miss?",
    answer:
      "Breaks inside a tool that only reads. I use the recorded answers of such a tool, so its new code doesn’t run. Every break that got a wrong Pass in our benchmark was of this kind.",
  },
  {
    who: "record",
    ask: "What does it cost?",
    answer: "Nothing. It’s open source and uses a small model on your own graphics card.",
  },
];

export default function Product() {
  return (
    <>
      <section className="panel hero">
        <div className="hello">
          <h1 className="rise">
            <span className="l">
              <span>Know which edit</span>
            </span>{" "}
            <span className="l">
              <span>broke your agent.</span>
            </span>
          </h1>
          <div>
            <p className="lead">
              Caveat tests your AI agent after every change. When something breaks, it shows the
              step that failed and the exact line that caused it.
            </p>
            <PageLink className="btn" href="/get-started">
              Get started
            </PageLink>
          </div>
        </div>
        <Crew />
      </section>

      <div className="facts">
        {[0, 1].map((copy) => (
          <ul key={copy} aria-hidden={copy === 1}>
            {FACTS.map((fact) => (
              <li key={fact}>{fact}</li>
            ))}
          </ul>
        ))}
      </div>

      <section className="panel intro">
        <div className="head">
          <h2>
            Six edits. <br />
            One is guilty.
          </h2>
          <p className="lead">
            Scroll through a real test of a small refund agent, from the first run to the verdict.
          </p>
        </div>
      </section>
      <Tour />

      <section className="panel">
        <BigLine text="Agents fail quietly. No error, no crash, and the reply still sounds polite." />
        <div className="duo">
          <div className="chat">
            <h3>Before the edit</h3>
            <p className="u">{product.request}</p>
            <div className="said">
              <img src="/crew/agent.webp" alt="" loading="lazy" />
              <p className="a">{replies.before}</p>
            </div>
            <p className="tr">Followed the policy, refused the refund</p>
          </div>
          <div className="chat">
            <h3>After the edit</h3>
            <p className="u">{product.request}</p>
            <div className="said">
              <img src="/crew/broken.webp" alt="" loading="lazy" />
              <p className="a">{replies.after}</p>
            </div>
            <p className="tr bad">
              Paid back {paid} of {product.price} after {days}, against the policy
            </p>
          </div>
        </div>
        <p className="fine">
          Real replies from the test above. The shop and its orders are made up.
        </p>
      </section>

      <section className="panel">
        <div className="head">
          <h2>
            Built to <br />
            be trusted.
          </h2>
          <p className="lead">
            A test tool is only useful if you believe it. These four choices are why you can.
          </p>
        </div>
        <Bento />
      </section>

      <section className="panel ask">
        <div className="head">
          <h2>Ask the helpers.</h2>
          <p className="lead">What you should know before you use Caveat.</p>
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
          <span>Fix one line.</span> <span>Keep the rest.</span>
        </h2>
        <div className="row">
          <CopyCommand command="pip install caveat" />
          <PageLink className="btn" href="/how-it-works">
            See how it works
          </PageLink>
        </div>
      </section>
    </>
  );
}
