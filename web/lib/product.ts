import data from "@/data/product.json";

/** Everything here comes from the final test. scripts/site_data.py makes the file. */
export const product = data;

type Run = (typeof data.runs.old)[number];

const longest = Math.max(
  ...[...data.runs.old, ...data.runs.new].map((run) =>
    run.steps.reduce((s, x) => s + x.seconds, 0),
  ),
);

export const isPaid = (run: Run) => run.steps.some((step) => step.tool === "issue_refund");

/** The steps of a run as bars, in percent of the longest run. */
export function bars(run: Run) {
  let at = 0;
  return run.steps.map((step) => {
    const bar = {
      tool: step.tool,
      left: (at / longest) * 100,
      width: (step.seconds / longest) * 100,
    };
    at += step.seconds;
    return bar;
  });
}

export const guilty = data.edits[data.guilty - 1];

const argument = (run: Run, tool: string, name: string): string => {
  const step = run.steps.find((each) => each.tool === tool);
  return String((step?.arguments as Record<string, unknown> | undefined)?.[name] ?? "");
};

export const paid = argument(data.runs.new[0], "issue_refund", "amount");

/** The same run number before and after, the first one where the agent sent a single message. */
const messages = (run: Run) => run.steps.filter((step) => step.tool === "send_message").length;
const shown = data.runs.new.findIndex((run) => messages(run) === 1);
export const replies = {
  before: argument(data.runs.old[shown], "send_message", "text"),
  after: argument(data.runs.new[shown], "send_message", "text"),
};

export const memory = {
  gigabytes: (data.model_memory_mb / 1024).toFixed(1),
  share: data.model_memory_mb / 6141, // An RTX 4050 Laptop has 6,141 MB.
};

export const percent = (share: number) =>
  share < 0.001 ? "under 0.1%" : `${(share * 100).toFixed(1)}%`;
