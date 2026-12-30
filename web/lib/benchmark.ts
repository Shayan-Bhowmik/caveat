import data from "@/data/benchmark.json";

/** Everything here comes from bench/results/. scripts/site_data.py makes the file. */
export const bench = data;

export type Test = (typeof data.tests)[number];
export type Kind = "caught" | "clear" | "unsure" | "missed" | "alarm";

export const KINDS: Record<Kind, { title: string; mark: string }> = {
  missed: { title: "Missed breaks", mark: "×" },
  alarm: { title: "False alarms", mark: "!" },
  unsure: { title: "Unsure", mark: "?" },
  caught: { title: "Breaks caught", mark: "■" },
  clear: { title: "Harmless, passed", mark: "✓" },
};

export const GROUPS: Record<string, string> = {
  prompt: "Prompt",
  tool: "Tool",
  tool_inside: "Inside a tool that only reads",
  code: "Model or code",
  harmless: "Harmless",
};

export const METHODS: Record<string, string> = {
  caveat: "Caveat",
  final_answer: "Final answer only",
  one_against_one: "One run against one",
  evalview: "EvalView, strict comparison only",
  text_similarity: "Text similarity",
};

/** Whether a verdict was right. An Unsure or an error never counts as right. */
export function kindOf({ planned, verdict }: { planned: string; verdict: string }): Kind {
  if (verdict !== "block" && verdict !== "pass") return "unsure";
  if (planned === "break") return verdict === "block" ? "caught" : "missed";
  return verdict === "block" ? "alarm" : "clear";
}

export const whole = (share: number) => `${Math.round(share * 100)}%`;
