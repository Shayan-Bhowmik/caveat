import type { ReactNode } from "react";

/** The top of every page except the Product page. */
export function PageHead({
  title,
  lead,
  children,
}: {
  title: [string, string];
  lead: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="hello">
      <h1 className="rise">
        {title.map((line, i) => (
          <span className="l" key={line}>
            {i > 0 && " "}
            <span>{line}</span>
          </span>
        ))}
      </h1>
      <div>
        <p className="lead">{lead}</p>
        {children}
      </div>
    </div>
  );
}
