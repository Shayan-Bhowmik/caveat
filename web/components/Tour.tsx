"use client";

import { useEffect, useRef } from "react";
import { clamp, gsap, isCalm, ScrollTrigger, scrollToY } from "@/lib/motion";
import { bars, guilty, isPaid, paid, percent, product } from "@/lib/product";

const CAPTIONS = [
  [
    "Record",
    "Save real runs while the agent still works. Then run the changed version on the same tasks.",
  ],
  ["Compare", "Line up both groups step by step and find the first place they differ."],
  ["Blame", "Test smaller and smaller mixes of your edits until one line is left."],
  ["Decide", "Get one clear verdict, and a check that fails until it’s fixed."],
];

/** What each helper does, and in which stage. */
const TEAM = [
  { id: "record", name: "Record", does: "Saving the old runs", stage: 0 },
  { id: "replay", name: "Replay", does: "Running the new version", stage: 0 },
  { id: "compare", name: "Compare", does: "Looking for a difference", stage: 1 },
  { id: "blame", name: "Blame", does: "Testing mixes of edits", stage: 2 },
  { id: "decide", name: "Decide", does: "Giving the verdict", stage: 3 },
];

const { edits, mixes, difference, runs, old, new: changed } = product;
const rows = [
  ...runs.old.map((run) => ({ ...run, side: "old" })),
  ...runs.new.map((run) => ({ ...run, side: "new" })),
];
const isGuilty = (edit: number) => edit === product.guilty;
const blocked = Object.values(product.cases).filter((verdict) => verdict === "block").length;
const tested = new Date(product.tested).toLocaleDateString("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const files = new Set(edits.map((edit) => edit.file)).size;
const steps = runs.old[0].steps.slice(difference.step - 3, difference.step).map((x) => x.tool);
/** Each one appears when its stage is over, the verdict with its stage. */
const FINDINGS = [
  ["First difference", `step ${difference.step}`],
  ["Guilty edit", `${guilty.file}, line ${guilty.line}`],
  ["Verdict", "Blocked"],
];
const COLUMNS = [90, 400, 730];

/** Shows the state of the whole window for a scroll position from 0 to 1. */
function show(root: HTMLElement, progress: number) {
  const all = (query: string) => [...root.querySelectorAll<HTMLElement>(query)];
  const position = progress * CAPTIONS.length;
  const stage = Math.min(CAPTIONS.length - 1, Math.floor(position));
  const part = clamp(0, 1, (position - stage) / 0.8);

  all(".vw").forEach((view, i) => view.classList.toggle("on", i === stage));
  all("#caps li").forEach((caption, i) => {
    caption.classList.toggle("on", i === stage);
    caption.style.setProperty("--p", String(clamp(0, 1, position - i)));
  });
  const [status] = all(".stat");
  status.textContent = ["Running", "Running", "Finding the cause", "Blocked"][stage];
  status.classList.toggle("bad", stage === 3);

  all(".mate").forEach((mate) => {
    const own = Number(mate.dataset.stage);
    mate.classList.toggle("now", own === stage && part < 1);
    mate.classList.toggle("done", own < stage || (own === stage && part === 1));
    const does = own === stage ? mate.dataset.does : own < stage ? "Done" : "Waiting";
    mate.querySelector("small")!.textContent = part === 1 && own === stage ? "Done" : does!;
  });
  all(".found li").forEach((finding, i) => {
    finding.classList.toggle("done", stage > i + 1 || (stage === i + 1 && (part === 1 || i === 2)));
  });

  let finished = 0;
  all(".rn").forEach((row, i) => {
    const done = stage > 0 ? 1 : clamp(0, 1, (part * (rows.length + 4) - i) / 3.6);
    const run = bars(rows[i]);
    const end = run[run.length - 1].left + run[run.length - 1].width;
    row.querySelectorAll<HTMLElement>("i").forEach((bar, j) => {
      const { left, width } = run[j];
      bar.style.transform = `scaleX(${clamp(0, 1, (done * end - left) / width)})`;
    });
    (row.lastElementChild as HTMLElement).style.opacity = done === 1 ? "1" : "0";
    if (done === 1) finished += 1;
  });
  all(".count")[0].textContent = `${finished} of ${rows.length} runs`;

  root.querySelectorAll<SVGPathElement>(".sk path").forEach((path, i) => {
    const late = (i % 5) * 0.03 + (i >= runs.old.length ? 0.12 : 0);
    const drawn = stage === 1 ? clamp(0, 1, (part * 1.35 - late) / 0.8) : stage > 1 ? 1 : 0;
    path.style.strokeDashoffset = String(1 - drawn);
  });

  const at = stage < 2 ? -1 : stage > 2 ? mixes.length : Math.floor(part * (mixes.length + 1));
  const mix = mixes[at];
  const alone = mix?.edits.length === 1 && isGuilty(mix.edits[0]);
  all(".df").forEach((edit, i) => {
    edit.classList.toggle("off", !!mix && !mix.edits.includes(i + 1));
    edit.classList.toggle("hit", isGuilty(i + 1) && (at >= mixes.length || alone));
  });
  all(".tr2").forEach((row, i) => row.classList.toggle("no", i > at));
}

export function Tour() {
  const root = useRef<HTMLElement>(null);

  useEffect(() => {
    const tour = root.current;
    if (!tour) return;
    const context = gsap.context(() => {
      const update = ({ progress }: { progress: number }) => show(tour, progress);
      const scroll = ScrollTrigger.create({
        trigger: tour,
        start: "top top",
        end: "bottom bottom",
        onUpdate: update,
        onRefresh: update,
      });
      update(scroll);
      if (!isCalm()) {
        gsap.fromTo(
          ".win",
          { rotateX: 14, y: 90, scale: 0.94, transformPerspective: 1500 },
          {
            rotateX: 0,
            y: 0,
            scale: 1,
            ease: "none",
            scrollTrigger: { trigger: tour, start: "top 85%", end: "top top", scrub: true },
          },
        );
      }
    }, tour);
    return () => context.revert();
  }, []);

  function goTo(stage: number) {
    const tour = root.current;
    if (!tour) return;
    const top = tour.getBoundingClientRect().top + scrollY;
    scrollToY(top + ((stage + 0.82) / CAPTIONS.length) * (tour.offsetHeight - innerHeight));
  }

  return (
    <section className="tour" ref={root} aria-label="One real test from start to end">
      <div className="pin">
        <div className="win">
          <div className="wb">
            <span className="dots" />
            <span className="path">refund-agent</span>
            <span className="br">a real test from {tested}</span>
            <span className="grow" />
            <span className="stat">Running</span>
          </div>
          <div className="wm">
            <div className="side">
              <ol id="caps">
                {CAPTIONS.map(([name, text], i) => (
                  <li key={name} className={i === 0 ? "on" : undefined}>
                    <button onClick={() => goTo(i)}>
                      <img src={`/crew/${name.toLowerCase()}.webp`} alt="" />
                      <b>{name}</b>
                      <span>{text}</span>
                    </button>
                  </li>
                ))}
              </ol>
              <h4>Tests</h4>
              <Cases />
            </div>
            <div className="views">
              <Runs />
              <Difference />
              <Blame />
              <Verdict />
            </div>
            <Team />
          </div>
        </div>
      </div>
    </section>
  );
}

function Cases() {
  return (
    <ul className="cases">
      {Object.entries(product.cases).map(([name, verdict]) => (
        <li key={name} className={verdict === "block" ? "x" : undefined}>
          {name}
          <svg viewBox="0 0 14 14" role="img" aria-label={verdict}>
            <path d={verdict === "block" ? "M3 3 11 11M11 3 3 11" : "M2.5 7.5 5.5 10.5 11.5 4"} />
          </svg>
        </li>
      ))}
    </ul>
  );
}

function Team() {
  return (
    <div className="side team">
      <h4>Team</h4>
      {TEAM.map(({ id, name, does, stage }) => (
        <div className="mate" key={id} data-stage={stage} data-does={does}>
          <img src={`/crew/${id}.webp`} alt="" />
          <b>{name}</b>
          <small>Waiting</small>
          <i />
        </div>
      ))}
      <h4>Findings</h4>
      <ul className="found">
        {FINDINGS.map(([name, value], i) => (
          <li key={name} className={i === 2 ? "bad" : undefined}>
            <span>{name}</span>
            <b>{value}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Runs() {
  return (
    <div className="vw on">
      <div className="vh">
        <h3>{product.case}</h3>
        <span className="count">
          {rows.length} of {rows.length} runs
        </span>
      </div>
      <div className="runs">
        {rows.map((run) => {
          const wrong = isPaid(run);
          return (
            <div className="rn" key={run.side + run.seed}>
              <span>
                {run.side} {String(run.seed).padStart(2, "0")}
              </span>
              <div>
                {bars(run).map((bar, i) => (
                  <i
                    key={i}
                    className={
                      wrong && i >= difference.step - 1 ? "x" : ["", "b", "c"][i % 3] || undefined
                    }
                    style={{ left: `${bar.left}%`, width: `calc(${bar.width}% - 4px)` }}
                  />
                ))}
              </div>
              <em className={wrong ? "x" : undefined}>{wrong ? "refunded" : "refused"}</em>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Difference() {
  const straight = runs.old.map((_, i) => 84 + i * 24);
  const turning = runs.new.map((_, i) => 316 + i * 24);
  return (
    <div className="vw">
      <div className="vh">
        <h3>First difference</h3>
        <span>
          Step {difference.step}, {difference.after}
        </span>
      </div>
      <svg className="sk" viewBox="0 0 860 560" aria-hidden="true">
        {straight.map((y) => (
          <path key={y} pathLength="1" stroke="#1b1b1d" strokeOpacity=".75" d={`M0 ${y}H860`} />
        ))}
        {turning.map((y) => (
          <path key={y} pathLength="1" stroke="#1b1b1d" strokeOpacity=".75" d={`M0 ${y}H480`} />
        ))}
        {turning.map((y) => (
          <path
            key={y}
            pathLength="1"
            stroke="#d3241a"
            strokeOpacity=".85"
            d={`M480 ${y}C590 ${y} 580 ${y + 80} 690 ${y + 80}H860`}
          />
        ))}
        {steps.map((tool, i) => (
          <text key={tool} x={COLUMNS[i]} y="42" textAnchor="middle">
            {tool}
          </text>
        ))}
        <text x={COLUMNS[2]} y="536" textAnchor="middle" fill="#d3241a">
          {difference.after}
        </text>
        <text x="245" y="286" textAnchor="middle" fill="#5f646d">
          the first {difference.step - 1} steps are the same
        </text>
      </svg>
      <div className="cmp">
        <div>
          <p>Before</p>
          <code>{difference.before}(…)</code>
          <code className="d">
            {difference.before_runs[0]} of {difference.before_runs[1]} runs refuse the refund
          </code>
        </div>
        <div>
          <p>After</p>
          <code className="r">
            {difference.after}(amount={paid})
          </code>
          <code className="d">
            {difference.after_runs[0]} of {difference.after_runs[1]} runs pay money back
          </code>
        </div>
      </div>
    </div>
  );
}

function Blame() {
  return (
    <div className="vw">
      <div className="vh">
        <h3>{edits.length} edits</h3>
        <span>in {files} files</span>
      </div>
      <div className="bl">
        <div className="diff">
          {edits.map((edit, i) => (
            <div className={isGuilty(i + 1) ? "df cause" : "df"} key={edit.file + edit.line}>
              <b>
                <small>{edit.file}</small>
                {edit.line}
              </b>
              <div>
                <s>{edit.before}</s>
                <u>{edit.after}</u>
              </div>
            </div>
          ))}
        </div>
        <div className="tlog">
          <p>Mixes tested</p>
          {mixes.map((mix, i) => {
            const works = mix.passed === mix.runs;
            return (
              <div className="tr2 no" key={i}>
                {edits.map((edit, j) => {
                  const used = mix.edits.includes(j + 1);
                  return (
                    <i
                      key={edit.file + edit.line}
                      className={used ? (isGuilty(j + 1) ? "k" : "f") : undefined}
                    />
                  );
                })}
                <span className={works ? undefined : "x"}>{works ? "Works" : "Broken"}</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function Verdict() {
  const count = Object.keys(product.cases).length;
  return (
    <div className="vw">
      <div className="rep">
        <p>{product.case}</p>
        <h3>Blocked</h3>
        <p className="rl">
          Line {guilty.line} of {guilty.file} makes the agent pay back money when it’s too late.
        </p>
        <dl>
          <div>
            <dt>Before</dt>
            <dd>
              {old.passed} of {old.runs} correct
            </dd>
          </div>
          <div>
            <dt>After</dt>
            <dd>
              {changed.passed} of {changed.runs} correct
            </dd>
          </div>
          <div>
            <dt>Chance this is luck</dt>
            <dd>{percent(product.chance)}</dd>
          </div>
          <div>
            <dt>Safe to keep</dt>
            <dd>the other {edits.length - 1} edits</dd>
          </div>
        </dl>
        <div className="gh">
          <i />
          <span>
            <b>Caveat</b> failing, {blocked} of {count} tests blocked
          </span>
          <em>Check failed</em>
        </div>
      </div>
    </div>
  );
}
