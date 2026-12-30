"use client";

import { useEffect, useRef } from "react";
import { gsap, isCalm, whenSeen } from "@/lib/motion";
import { memory, product } from "@/lib/product";

const CALLS = [
  ["find_order", "saved reply"],
  ["send_message", "fake message"],
  ["issue_refund", "fake refund"],
];
const MARKS = Object.entries(product.marks).map(([name, mark]) => [name, mark.slice(0, 12)]);
const BLOCKS = 60;
const FILLED = Math.round(memory.share * BLOCKS);

/** A bell curve, with its top at 280. */
const bell = Array.from({ length: 111 }, (_, i) => {
  const x = i * 4;
  return `L${x} ${(230 - 190 * Math.exp(-(((x - 280) / 62) ** 2) / 2)).toFixed(2)}`;
}).join("");

const randomMark = () =>
  Array.from({ length: 12 }, () => "0123456789abcdef"[Math.floor(Math.random() * 16)]).join("");

export function Bento() {
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const bento = root.current;
    if (!bento || isCalm()) return;
    const timers = new Set<ReturnType<typeof setTimeout>>();
    const context = gsap.context((self) => {
      const all = (query: string): Element[] => self.selector!(query);
      showCalls(all);
      showLuck(all);
      showMemory(all);
    }, bento);
    showMarks([...bento.querySelectorAll<HTMLElement>(".marks > div")], timers);
    return () => {
      timers.forEach(clearInterval);
      context.revert();
    };
  }, []);

  return (
    <div className="bento" ref={root}>
      <div className="cell c7">
        <img className="top" src="/crew/replay.webp" alt="" />
        <svg className="calls show" viewBox="0 0 640 270" aria-hidden="true">
          {CALLS.map(([tool, answer], i) => {
            const y = 55 + i * 80;
            return (
              <g key={tool}>
                <path d={`M150 ${y}H318`} stroke="#cfd2d8" />
                <path d={`M322 ${y}H640`} stroke="#e3e5e9" strokeDasharray="2 6" />
                <text x="0" y={y + 5}>
                  {tool}
                </text>
                <text className="an" x="352" y={y - 9}>
                  {answer}
                </text>
                <rect className="pk" x="286" y={y - 5} width="18" height="10" rx="3" />
              </g>
            );
          })}
          <rect x="318" y="14" width="5" height="242" rx="2.5" />
          <text className="quiet" x="640" y="262" textAnchor="end">
            real shop
          </text>
        </svg>
        <h3>Nothing real is touched</h3>
        <p>
          Every tool call is caught during a test and answered from the recording or a fake. No
          email is sent and no money moves.
        </p>
      </div>
      <div className="cell c5">
        <img className="top" src="/crew/compare.webp" alt="" />
        <svg className="luck show" viewBox="0 0 440 270" aria-hidden="true">
          <path className="bell" d={`M0 230${bell}`} pathLength="1" />
          <path d="M0 230H440" stroke="#cfd2d8" />
          <g className="fault">
            <line x1="86" x2="86" y1="60" y2="230" strokeWidth="1.6" />
            <circle cx="86" cy="60" r="5" />
            <text x="86" y="40" textAnchor="middle">
              your change
            </text>
          </g>
          <text className="quiet" x="280" y="256" textAnchor="middle">
            what luck looks like
          </text>
        </svg>
        <h3>Luck is ruled out</h3>
        <p>It compares groups of runs. If the drop could be chance, it runs more or says Unsure.</p>
      </div>
      <div className="cell c5">
        <img className="top" src="/crew/record.webp" alt="" />
        <div className="marks show" aria-hidden="true">
          {MARKS.map(([name, mark]) => (
            <div key={name}>
              <span>{name}</span>
              <span>{mark}</span>
              <em>matches</em>
            </div>
          ))}
        </div>
        <h3>Results can’t go stale</h3>
        <p>
          The results file is tied to your prompt, code and model. Change any of them and the check
          fails until you test again.
        </p>
      </div>
      <div className="cell c7">
        <img className="top" src="/crew/decide.webp" alt="" />
        <div className="card show">
          <div className="gb">
            <b>{memory.gigabytes} GB</b>
            <span>of a 6 GB laptop graphics card, for a model with 4 billion parameters</span>
          </div>
          <div className="vr" aria-hidden="true">
            {Array.from({ length: BLOCKS }, (_, i) => (
              <i key={i} className={i < FILLED ? "f" : undefined} />
            ))}
          </div>
        </div>
        <h3>Runs on your laptop</h3>
        <p>
          Uses a small local model, so there’s no API key, no bill, and your prompts stay on your
          machine.
        </p>
      </div>
    </div>
  );
}

type Find = (query: string) => Element[];

function showCalls(all: Find) {
  const answers = all(".an");
  const packets = all(".pk");
  gsap.set(answers, { opacity: 0 });
  gsap.set(packets, { attr: { x: 150 } });
  whenSeen(all(".calls")[0], () =>
    packets.forEach((packet, i) => {
      gsap
        .timeline({ repeat: -1, repeatDelay: 1.2, delay: i * 0.7 })
        .fromTo(
          packet,
          { attr: { x: 150 }, opacity: 1 },
          { attr: { x: 300 }, duration: 1, ease: "power2.in" },
        )
        .to(packet, { attr: { x: 286 }, duration: 0.18, ease: "power2.out" })
        .to(answers[i], { opacity: 1, duration: 0.25 }, "<")
        .to(packet, { attr: { x: 150 }, duration: 0.9, ease: "power2.inOut" }, "+=.35")
        .to(packet, { opacity: 0, duration: 0.2 })
        .to(answers[i], { opacity: 0, duration: 0.4 }, "+=.5");
    }),
  );
}

function showLuck(all: Find) {
  whenSeen(all(".luck")[0], () => {
    gsap.fromTo(
      all(".bell"),
      { strokeDasharray: 1, strokeDashoffset: 1 },
      { strokeDashoffset: 0, duration: 1.6, ease: "power2.inOut" },
    );
    gsap.from(all(".fault"), {
      attr: { transform: "translate(194 0)" },
      opacity: 0,
      duration: 1.6,
      delay: 0.7,
      ease: "expo.inOut",
    });
  });
}

function showMemory(all: Find) {
  const blocks = all(".vr i");
  const fill = (count: number) => blocks.forEach((b, i) => b.classList.toggle("f", i < count));
  fill(0);
  whenSeen(all(".card")[0], () => {
    const now = { count: 0 };
    gsap.to(now, {
      count: FILLED,
      duration: 1.6,
      ease: "power2.inOut",
      onUpdate: () => fill(Math.round(now.count)),
    });
  });
}

/** One after another, a mark changes and no longer matches. */
function showMarks(rows: HTMLElement[], timers: Set<ReturnType<typeof setTimeout>>) {
  let next = 0;
  timers.add(
    setInterval(() => {
      const row = rows[next % rows.length];
      const [, right] = MARKS[next % rows.length];
      next += 1;
      const [, mark, state] = row.children;
      row.className = "ch";
      state.textContent = "changed";
      let turns = 0;
      const turning = setInterval(() => {
        mark.textContent = randomMark();
        turns += 1;
        if (turns < 10) return;
        clearInterval(turning);
        timers.delete(turning);
        const back = setTimeout(() => {
          timers.delete(back);
          row.className = "";
          mark.textContent = right;
          state.textContent = "matches";
        }, 1700);
        timers.add(back);
      }, 45);
      timers.add(turning);
    }, 3200),
  );
}
