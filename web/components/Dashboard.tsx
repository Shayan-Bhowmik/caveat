"use client";

import { useEffect, useState } from "react";
import { ask, canSignIn } from "@/lib/account";
import { Blamed, type Charts, PassRate } from "./DashboardCharts";
import { PageHead } from "./PageHead";
import { PageLink } from "./PageLink";
import { useAccount } from "./useAccount";
import { useQuestion } from "./useQuestion";

export type Verdict = "pass" | "block" | "unsure";
export type Test = {
  tested: string;
  verdict: Verdict;
  passed: number;
  judged: number;
  unknown: number;
};
type Report = Test & { link: string; visibility: "unlisted" | "private" };
type Project = { id: string; name: string; reports: number; tested: string; verdict: Verdict };
type List<T> = { items: T[]; total: number };
type Projects = List<Project> & { reports: number; most_reports: number };

const SIZE = 10; // Rows in one page of the API.
export const VERDICTS = { block: "Blocked", unsure: "Unsure", pass: "Passed" };
const NO_FILTER = { verdict: "" as Verdict | "", from: "", to: "" };

export const day = (date: string) =>
  new Date(date).toLocaleDateString("en-GB", { dateStyle: "medium" });
const time = (date: string) => new Date(date).toLocaleTimeString("en-GB", { timeStyle: "short" });
export const many = (n: number, what: string) => `${n} ${what}${n === 1 ? "" : "s"}`;
export const right = ({ passed, judged, unknown }: Test) =>
  (judged ? `${passed} of ${many(judged, "run")} right` : "No run with a known result") +
  (unknown ? `, ${unknown} unknown` : "");

/** The start of a day where the user is. */
function midnight(date: string, later = 0) {
  const start = new Date(`${date}T00:00`);
  start.setDate(start.getDate() + later);
  return Number.isNaN(start.getTime()) ? "" : start.toISOString();
}

function query(filter: typeof NO_FILTER, page: number) {
  const all = {
    page: `${page}`,
    verdict: filter.verdict,
    since: midnight(filter.from),
    until: midnight(filter.to, 1), // The last day counts as well.
  };
  return new URLSearchParams(Object.entries(all).filter(([, value]) => value));
}

export function Dashboard() {
  const { user, busy, problem, status, setNote, run } = useAccount();
  const [confirm, question] = useQuestion(run);
  const [version, setVersion] = useState(0); // Goes up when something has to be loaded again.
  const [projects, setProjects] = useState<Projects>();
  const [projectPage, setProjectPage] = useState(1);
  const [project, setProject] = useState<Project>();
  const [charts, setCharts] = useState<Charts>();
  const [history, setHistory] = useState<List<Report>>();
  const [filter, setFilter] = useState(NO_FILTER);
  const [page, setPage] = useState(1);

  /** Loads something, and forgets the answer if the user has moved on. */
  function load<T>(path: string, use: (answer: T) => void) {
    let gone = false;
    run(async () => {
      const answer = await ask<T>("GET", path);
      if (!gone) use(answer);
    });
    return () => {
      gone = true;
    };
  }

  const userId = user?.id;
  useEffect(() => {
    if (userId)
      return load<Projects>(`/projects?page=${projectPage}`, (answer) => {
        if (!answer.items.length && projectPage > 1) return setProjectPage(projectPage - 1);
        setProjects(answer);
        setProject(
          (old) => answer.items.find(({ id }) => id === old?.id) ?? old ?? answer.items[0],
        );
      });
    setProjects(undefined);
    setProject(undefined);
  }, [userId, projectPage, version]);

  const projectId = project?.id;
  useEffect(() => {
    setCharts(undefined);
    setHistory(undefined);
  }, [projectId]);
  useEffect(() => {
    if (projectId) return load(`/projects/${projectId}/charts`, setCharts);
  }, [projectId, version]);
  useEffect(() => {
    if (projectId)
      return load<List<Report>>(
        `/projects/${projectId}/reports?${query(filter, page)}`,
        (answer) => {
          if (!answer.items.length && page > 1) return setPage(page - 1);
          setHistory(answer);
        },
      );
  }, [projectId, filter, page, version]);

  function open(project: Project) {
    setNote("");
    setProject(project);
    setFilter(NO_FILTER);
    setPage(1);
  }
  function choose(change: Partial<typeof NO_FILTER>) {
    setNote("");
    setFilter({ ...filter, ...change });
    setPage(1);
  }

  const copy = (report: Report) =>
    run(async () => {
      const link = `${location.origin}/r/${report.link}`;
      await navigator.clipboard.writeText(link).catch(() => {
        throw new Error(
          "Your browser doesn’t allow copying. Open the report and copy its address.",
        );
      });
      setNote(
        report.visibility === "private"
          ? "The link is copied. The report is private, so it only opens for you."
          : "The link is copied. Anyone who has it can read the report.",
      );
    });

  async function setVisibility(report: Report, visibility: Report["visibility"]) {
    await ask("PATCH", `/reports/${report.link}`, { visibility });
    setNote(
      visibility === "private"
        ? "The report is private now. Its link only opens for you."
        : "The report is shared again, with the same link as before.",
    );
    setVersion((n) => n + 1);
  }

  const shareAgain = (report: Report) =>
    confirm({
      title: "Share it again?",
      text: "The report gets its old link back. Everyone who has that link can read it again.",
      yes: "Share report",
      action: () => setVisibility(report, "unlisted"),
    });

  const remove = (report: Report) =>
    confirm({
      title: "Delete this report?",
      text: `The report of ${day(report.tested)} at ${time(report.tested)} is deleted, and its link stops working. Nobody can undo this.`,
      yes: "Delete report",
      action: async () => {
        await ask("DELETE", `/reports/${report.link}`);
        setNote("The report is deleted.");
        // The last report takes its project with it.
        if (project?.reports === 1) setProject(undefined);
        setVersion((n) => n + 1);
      },
    });

  const full = projects && projects.reports >= projects.most_reports;
  const filtered = filter.verdict || filter.from || filter.to;

  return (
    <>
      <section className="panel start account dashboard">
        <PageHead
          title={["Your", "reports."]}
          lead={
            user
              ? "Every test that you shared, and what broke your agents."
              : "Sign in to see every test that you shared."
          }
        >
          {!canSignIn && <p className="quiet">Signing in isn’t set up on this copy of the site.</p>}
          {canSignIn && user === undefined && <p className="quiet">Checking your login.</p>}
          <noscript>
            <p className="quiet">The dashboard needs JavaScript.</p>
          </noscript>
          {user === null && (
            <div className="row">
              <PageLink className="btn" href="/account">
                Sign in
              </PageLink>
              <PageLink className="btn alt" href="/r/sample">
                See a sample report
              </PageLink>
            </div>
          )}
          {!!projects?.total && (
            <p className="quiet">
              {projects.reports} of {projects.most_reports} reports used.
              {full && " Delete one before you share the next."}
            </p>
          )}
        </PageHead>
        {projects?.total === 0 && <FirstSteps />}

        {!!projects?.total && (
          <section aria-labelledby="projects">
            <h2 id="projects">Projects</h2>
            <ul className="projects">
              {projects.items.map((each) => (
                <li key={each.id}>
                  <button aria-pressed={each.id === projectId} onClick={() => open(each)}>
                    <b>{each.name}</b>
                    <span>{many(each.reports, "report")}</span>
                    <Result verdict={each.verdict} />
                    <span>{day(each.tested)}</span>
                  </button>
                </li>
              ))}
            </ul>
            <Pages what="projects" page={projectPage} total={projects.total} go={setProjectPage} />
          </section>
        )}

        {project && (
          <>
            <div className="duo">
              <PassRate tests={charts?.tests} busy={busy} />
              <Blamed files={charts?.blamed} busy={busy} />
            </div>
            <section className="history" aria-labelledby="history">
              <h2 id="history">
                History of <span>{project.name}</span>
              </h2>
              <div className="filters">
                <div className="pick" role="group" aria-label="Result">
                  {(["", "block", "unsure", "pass"] as const).map((verdict) => (
                    <button
                      key={verdict}
                      aria-pressed={filter.verdict === verdict}
                      onClick={() => choose({ verdict })}
                    >
                      {verdict ? VERDICTS[verdict] : "All"}
                    </button>
                  ))}
                </div>
                {(["from", "to"] as const).map((end) => (
                  <label key={end}>
                    {end === "from" ? "From" : "To"}
                    <input
                      type="date"
                      max="9999-12-31"
                      value={filter[end]}
                      onChange={(event) => choose({ [end]: event.target.value })}
                    />
                  </label>
                ))}
              </div>
              {!history && (
                <p>{busy ? "Loading the history." : "The history couldn’t be loaded."}</p>
              )}
              {history?.total === 0 && (
                <div className="none">
                  <p>No report matches{filtered ? " these filters" : ""}.</p>
                  {filtered && (
                    <button className="btn alt" onClick={() => choose(NO_FILTER)}>
                      Show all reports
                    </button>
                  )}
                </div>
              )}
              <ul className="reports">
                {history?.items.map((report) => {
                  const name = `the report of ${day(report.tested)}, ${time(report.tested)}`;
                  return (
                    <li key={report.link}>
                      <Result verdict={report.verdict} />
                      <div>
                        <h3>
                          {day(report.tested)}, {time(report.tested)}
                        </h3>
                        <p className="quiet">
                          {right(report)}
                          {report.visibility === "private" && " · Private"}
                        </p>
                      </div>
                      <div className="acts">
                        <PageLink href={`/r/${report.link}`} aria-label={`Open ${name}`}>
                          Open
                        </PageLink>
                        <button aria-label={`Copy link to ${name}`} onClick={() => copy(report)}>
                          Copy link
                        </button>
                        {report.visibility === "private" ? (
                          <button
                            aria-label={`Share again: ${name}`}
                            onClick={() => shareAgain(report)}
                          >
                            Share again
                          </button>
                        ) : (
                          <button
                            aria-label={`Make private: ${name}`}
                            onClick={() => run(() => setVisibility(report, "private"))}
                          >
                            Make private
                          </button>
                        )}
                        <button aria-label={`Delete ${name}`} onClick={() => remove(report)}>
                          Delete
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
              {history && <Pages what="reports" page={page} total={history.total} go={setPage} />}
            </section>
          </>
        )}
        {/* Stays in view, because the buttons can be far down the page. */}
        <div className="say">
          <p role="status">{status}</p>
          <p role="alert">{problem}</p>
          {user && problem && (
            <button className="btn alt" disabled={busy} onClick={() => setVersion(version + 1)}>
              Load again
            </button>
          )}
        </div>
      </section>
      {question}
    </>
  );
}

function Result({ verdict }: { verdict: Verdict }) {
  return <span className={`result ${verdict}`}>{VERDICTS[verdict]}</span>;
}

function Pages(props: { what: string; page: number; total: number; go: (page: number) => void }) {
  const { what, page, total, go } = props;
  const last = Math.ceil(total / SIZE);
  if (last < 2) return null;
  return (
    <nav className="pages" aria-label={`Pages of ${what}`}>
      <button className="btn alt" disabled={page === 1} onClick={() => go(page - 1)}>
        Newer
      </button>
      <span>
        Page {page} of {last}
      </span>
      <button className="btn alt" disabled={page >= last} onClick={() => go(page + 1)}>
        Older
      </button>
    </nav>
  );
}

function FirstSteps() {
  return (
    <section aria-labelledby="first">
      <h2 id="first">Share your first report</h2>
      <ol className="needs">
        <li>
          <h3>1. Test an agent</h3>
          <p>
            Reports come from tests on your own computer. If you have none yet,{" "}
            <PageLink href="/get-started">get started here</PageLink>.
          </p>
        </li>
        <li>
          <h3>2. Create a token</h3>
          <p>
            Make one on your <PageLink href="/account">Account page</PageLink>. Then run{" "}
            <b>caveat login</b> in your project and paste it.
          </p>
        </li>
        <li>
          <h3>3. Share the report</h3>
          <p>
            Run <b>caveat share</b>. It shows what will be uploaded and asks first. The report then
            appears here.
          </p>
        </li>
      </ol>
      <PageLink className="btn alt" href="/r/sample">
        See a sample report
      </PageLink>
    </section>
  );
}
