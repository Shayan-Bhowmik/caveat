import type { Metadata } from "next";
import { PageHead } from "@/components/PageHead";
import { PageLink } from "@/components/PageLink";
import { Playground } from "@/components/Playground";
import data from "@/data/playground.json";

export const metadata: Metadata = {
  title: "Playground",
  description:
    "Six edits, one of them broke the agent. Guess which, then play back the real recorded runs that proved it.",
};

const [{ edits, mixes }] = data;

export default function Page() {
  return (
    <>
      <section className="panel start">
        <PageHead
          title={["Find the", "guilty edit."]}
          lead="Three agents were changed, and each time one of six edits broke them. You see real runs, recorded in our final test. Nothing runs live on this page."
        />
        <Playground />
      </section>

      <section className="panel">
        <div className="duo">
          <div className="cell plain">
            <h3>Why can’t I switch edits on and off freely?</h3>
            <p>
              Six edits can be mixed in {2 ** edits.length} ways. For the first agent, Caveat needed
              only {mixes.length} of them. The others never ran, and this page doesn’t invent
              results.
            </p>
          </div>
          <div className="cell plain">
            <h3>What is real here?</h3>
            <p>
              The model’s decisions, every tool call and every count. The shop, the calendar and the
              files are made up, and we planted the broken edits ourselves.
            </p>
          </div>
        </div>
      </section>

      <section className="panel end">
        <h2>
          <span>Now try</span> <span>your own.</span>
        </h2>
        <div className="row">
          <PageLink className="btn" href="/get-started">
            Get started
          </PageLink>
          <PageLink className="btn alt" href="/benchmark">
            See the benchmark
          </PageLink>
        </div>
      </section>
    </>
  );
}
