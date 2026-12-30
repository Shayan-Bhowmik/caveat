import { CopyCommand } from "@/components/CopyCommand";

export type Shown = { command: string; seconds: number; output: string[] };

// The end is what counts, and some commands print more than a hundred lines.
const LINES: Record<string, number> = { "caveat test": 30, "caveat blame": 21 };

function ending({ command, output }: Shown) {
  const lines = LINES[command] ?? 12;
  const hidden = output.length - lines;
  return hidden > 0 ? [`(${hidden} lines before this)`, ...output.slice(-lines)] : output;
}

/** Commands to copy, each with what it really printed (scripts/first_run.py). */
export function Terminal({ steps, name }: { steps: Shown[]; name: string }) {
  return (
    <div className="win term">
      <div className="wb">
        <span className="dots" />
        <b className="path">Git Bash</b>
      </div>
      <div className="shell">
        {steps.map(({ command, ...rest }) => (
          <div key={command}>
            <CopyCommand command={command} />
            {rest.output.length > 0 && (
              <pre tabIndex={0} role="region" aria-label={`Output of ${command}, ${name}`}>
                {ending({ command, ...rest }).join("\n")}
              </pre>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
