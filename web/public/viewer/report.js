/* Shows a report.json. Used by the page from `caveat report` and by the website.
   All texts in a report are untrusted. They are only ever added as text, never as HTML. */
const CaveatReport = (() => {
  "use strict";
  const VERSION = 1;
  const SVG = "http://www.w3.org/2000/svg";
  const VERDICTS = { block: "Blocked", unsure: "Unsure", pass: "Passed" };
  const ORDER = ["block", "unsure", "pass"];
  const SHORT = 160; // Longer answers are folded.
  const MOST_RUNS = 100; // Drawn as boxes for each side of a case.
  const MOST_BOXES = 5000; // For the mixes. More could freeze the page, so only the numbers stay.

  const el = (tag, name, ...children) => {
    const node = document.createElement(tag);
    if (name) node.className = name;
    node.append(...children.flat().filter((child) => child !== null && child !== ""));
    return node;
  };
  const many = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
  const and = (words) =>
    words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;
  const rate = (counts) =>
    `${counts.passed} of ${counts.runs} correct${counts.left ? `, ${counts.left} unknown` : ""}`;
  const chip = (verdict) => el("span", `chip ${verdict}`, VERDICTS[verdict]);
  const place = (edit) => (edit.line === null ? edit.file : `${edit.file}, line ${edit.line}`);

  function logo() {
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 22 22");
    svg.setAttribute("aria-hidden", "true");
    for (const [line, name] of [["M1 6h20M1 11h9M1 16h20", ""], ["M12.5 11H21", "fault"]]) {
      const path = document.createElementNS(SVG, "path");
      path.setAttribute("d", line);
      path.setAttribute("class", name);
      svg.append(path);
    }
    return el("p", "logo", svg, "Caveat");
  }

  function summary(report) {
    const { blame, cases, edits, verdict } = report;
    const count = (wanted) => cases.filter((each) => each.verdict === wanted).length;
    if (verdict === "pass") {
      return `No drop was found in ${many(cases.length, "case")}. A small drop can still be missed.`;
    }
    if (verdict === "unsure") {
      return `Nothing is proven to be broken, but ${many(count("unsure"), "case")} of ${cases.length} can’t be called safe.`;
    }
    const broken = `${count("block")} of ${many(cases.length, "case")} got worse.`;
    if (!blame) return `${broken} Run “caveat blame” to find the edit that did it.`;
    if (blame.ending === "unknown") {
      return `${broken} Caveat couldn’t tell which of the ${many(edits.length, "edit")} did it.`;
    }
    const places = and(blame.guilty.map((number) => place(edits[number - 1])));
    if (blame.need_each_other) return `${places} broke the agent. These edits can’t run without each other.`;
    if (blame.ending === "together") return `${places} broke the agent, but only together.`;
    if (blame.ending === "each") return `${places} each break the agent.`;
    return `${places} broke the agent.`;
  }

  function facts(rows) {
    return el("dl", "facts", rows.map(([name, value]) => el("div", "", el("dt", "", name), el("dd", "", value))));
  }

  function top(report) {
    const [before, after] = report.models;
    const tested = new Date(report.tested).toLocaleString("en-GB", { dateStyle: "long", timeStyle: "short" });
    return el("header", "top",
      logo(),
      el("p", "mute", report.agent),
      el("h1", report.verdict, VERDICTS[report.verdict]),
      el("p", "lead", summary(report)),
      facts([
        ["Compared with", report.against],
        ["Tested", tested],
        ["Model", before === after ? after : `${before}, then ${after}`],
      ]));
  }

  function warnings(report) {
    if (!report.warnings.length) return "";
    return el("section", "warnings",
      el("h2", "", "Keep in mind"),
      el("ul", "", report.warnings.map((text) => el("li", "", `${text}.`))));
  }

  /* One edit, with the lines around it if the report has them. */
  function diff(edit, state) {
    const row = (kind, number, sign, text) =>
      el("div", `line ${kind}`, el("b", "", String(number)), el("i", "", sign), el("code", "", text));
    const removed = edit.before === null ? [] : edit.before.split("\n").map((text) => row("was", "", "−", text));
    const added = edit.after === null ? [] : edit.after.split("\n").map((text, n) =>
      row("now", edit.line === null ? "" : edit.line + n, "+", text));
    const around = edit.around;
    const first = around.filter((each) => !each.edited && each.line < edit.line);
    const edited = around.filter((each) => each.edited).map((each) => row("now", each.line, "+", each.text));
    const last = around.filter((each) => !each.edited && each.line >= edit.line);
    const plain = (each) => row("", each.line, "", each.text);
    return el("div", `win ${state}`,
      el("div", "bar", el("span", "path", place(edit)), el("span", "mute", `edit ${edit.number}, ${edit.kind}`)),
      el("div", "diff", first.map(plain), removed, edited.length ? edited : added, last.map(plain)));
  }

  function evidence(blame, edits) {
    const drawn = blame.evidence.length * edits.length <= MOST_BOXES ? edits : [];
    const row = (each) => {
      const boxes = drawn.map((edit) => {
        const guilty = blame.guilty.includes(edit.number) ? "fault" : "in";
        return el("i", each.edits.includes(edit.number) ? guilty : "");
      });
      const result = each.counts ? rate(each.counts) : each.text;
      return el("li", "", el("span", "boxes", boxes), el("span", "", each.mix), el("span", "end", result));
    };
    return el("ul", "evidence", blame.evidence.map(row));
  }

  function others(edits, name) {
    if (!edits.length) return "";
    return el("details", "more",
      el("summary", "", `${name} (${edits.length})`),
      el("div", "stack", edits.map((edit) => diff(edit, ""))));
  }

  function cause(report) {
    const { blame, edits, verdict } = report;
    if (!blame) return edits.length ? el("section", "", el("h2", "", "What changed"), others(edits, "Show the edits")) : "";
    const unknown = blame.ending === "unknown";
    const looked = unknown ? blame.suspects : blame.guilty;
    const title = unknown ? "Couldn’t tell which edit" : looked.length > 1 ? "The guilty edits" : "The guilty edit";
    const words = { pass: "works again", block: "is still broken, so another edit matters there", unsure: "is unclear", "not checked": "was not checked" };
    return el("section", "",
      el("h2", "", title),
      el("p", "mute", `${blame.reason}.`),
      unknown && looked.length ? el("p", "note", `Still under suspicion, but not proven: ${looked.length} of ${many(edits.length, "edit")}.`) : "",
      el("div", "stack", looked.map((number) => diff(edits[number - 1], unknown ? "suspect" : "guilty"))),
      el("h3", "", "Mixes tested"),
      el("p", "mute", `Runs of the case ${blame.case}. Each box is one edit, and a filled box means it was in.`),
      evidence(blame, edits),
      blame.other_cases.length ? el("ul", "mute plain", blame.other_cases.map((each) =>
        el("li", "", `Without the cause, ${each.name} ${words[each.verdict]}.`))) : "",
      el("p", "mute", `${many(blame.runs, "new run")} of at most ${blame.budget}.`),
      others(edits.filter((edit) => !looked.includes(edit.number)), "The other edits"));
  }

  function bars(name, counts) {
    const failed = counts.runs - counts.passed - counts.left;
    const kinds = counts.runs > MOST_RUNS ? [] : [["in", counts.passed], ["fault", failed], ["left", counts.left]];
    const boxes = kinds.flatMap(([kind, count]) => Array.from({ length: count }, () => el("i", kind)));
    return el("div", "rate", el("span", "mute", name), el("span", "boxes", boxes), el("span", "end", rate(counts)));
  }

  function difference(found) {
    if (!found) return "";
    const side = (name, value, runs, kind) =>
      el("div", "", el("p", "mute", name), el("code", kind, value), el("p", "mute", `${runs[0]} of ${runs[1]} runs`));
    const what = found.what === "tool" ? "which tool it uses" : found.what;
    return el("div", "first",
      el("h4", "", `First difference: step ${found.step}, ${what}`),
      el("div", "two", side("Before", found.before, found.before_runs, ""), side("After, in the failed runs", found.after, found.after_runs, "fault")));
  }

  function answer(step) {
    const text = step.error ? `Error: ${step.answer}` : step.answer;
    if (text.length <= SHORT) return el("p", "answer", text);
    return el("details", "answer", el("summary", "", `Show the answer, ${text.length} characters`), el("p", "", text));
  }

  function steps(name, run, marked, kind) {
    const results = { pass: "correct", fail: "wrong", left: "unknown, it left the recording" };
    const rows = run.steps.map((step, index) =>
      el("li", index + 1 === marked ? kind : "",
        el("code", "", el("b", "", step.tool), ` ${step.inputs}`),
        answer(step),
        el("p", "source", { recording: "from the recording", fake: "from the fake", real: "from the real tool" }[step.source])));
    if (marked > run.steps.length && !run.stopped) rows.push(el("li", kind, el("code", "", "No more tools")));
    return el("div", "steps",
      el("h4", "", name),
      el("p", "mute", `Run ${run.seed}: ${results[run.result]}. ${run.alike} of ${run.runs} runs used the same tools in this order.`),
      el("ol", "", rows),
      run.stopped ? el("p", "stopped", `Stopped: ${run.stopped}`) : "",
      run.reply ? el("div", "reply", el("p", "mute", "Last text from the agent"), el("p", "", run.reply)) : "");
  }

  function reasons(title, found) {
    if (!found.length) return "";
    return el("div", "", el("h4", "", title), el("ul", "reasons", found.map((each) =>
      el("li", "", el("span", "", `${many(each.runs, "run")}`), el("span", "", each.text)))));
  }

  function oneCase(found, open) {
    const marked = found.first_difference ? found.first_difference.step : 0;
    const node = el("details", "case",
      el("summary", "",
        el("h3", "name", found.name),
        el("span", "mute", `${found.old.passed}/${found.old.runs} before, ${found.new.passed}/${found.new.runs} now${found.new.left ? `, ${found.new.left} unknown` : ""}`),
        chip(found.verdict)),
      el("div", "body",
        el("p", "", `${found.reason.charAt(0).toUpperCase()}${found.reason.slice(1)}.`),
        bars("Before", found.old), bars("After", found.new),
        reasons("What went wrong", found.failures),
        reasons("Why runs left the recording", found.left_because),
        difference(found.first_difference),
        el("div", "two runs",
          steps("Steps before", found.old_run, marked, "was"),
          steps("Steps after", found.new_run, marked, "fault")),
        el("details", "more", el("summary", "", "What the agent was given"), el("p", "given", found.given))));
    node.open = open;
    return node;
  }

  function cases(report) {
    const blamed = report.blame ? report.blame.case : "";
    const rank = (each) => ORDER.indexOf(each.verdict) * 2 + (each.name === blamed ? 0 : 1);
    const sorted = [...report.cases].sort((a, b) => rank(a) - rank(b));
    return el("section", "", el("h2", "", many(sorted.length, "case")),
      el("div", "cases", sorted.map((each, index) => oneCase(each, index === 0))));
  }

  function replay(report) {
    const side = (name, each) => {
      const answers = each.recorded + each.faked;
      return el("div", "", el("h3", "", name), facts([
        ["From the recording", `${each.recorded} of ${many(answers, "answer")}`],
        ["From fakes", String(each.faked)],
        ["Used out of order", String(each.out_of_order)],
        ["Left the recording", `${each.left} of ${many(each.runs, "run")}`],
      ]));
    };
    return el("section", "", el("h2", "", "Replay score"),
      el("p", "mute", "Caveat answered the tool calls itself, from the recording or from a fake version of the tool."),
      el("div", "two", side("Old agent", report.replay.old), side("New agent", report.replay.new)));
  }

  function render(target, report) {
    const box = report.version === VERSION
      ? el("div", "caveat-report", top(report), warnings(report), cause(report), cases(report), replay(report))
      : el("div", "caveat-report", logo(), el("p", "lead", `This report has format version ${report.version}, but this page reads version ${VERSION}.`));
    target.replaceChildren(box);
  }

  const start = () =>
    render(document.getElementById("report"), JSON.parse(document.getElementById("report-data").textContent));
  return { render, start };
})();
