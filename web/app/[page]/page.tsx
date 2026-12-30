import type { Metadata } from "next";
import { PAGES, REPO } from "@/lib/pages";

/** Holds the place of the four pages that T17 builds. */
export const dynamicParams = false;

const waiting = PAGES.filter((page) => page.path !== "/");

export const generateStaticParams = () => waiting.map((page) => ({ page: page.path.slice(1) }));

type Props = { params: Promise<{ page: string }> };

const nameOf = async (params: Props["params"]) => {
  const { page } = await params;
  return waiting.find((each) => each.path === `/${page}`)?.name;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: await nameOf(params), robots: { index: false } };
}

export default async function Waiting({ params }: Props) {
  return (
    <section className="panel wait">
      <div className="head">
        <img src="/crew/agent.webp" alt="" />
        <h1>{await nameOf(params)}</h1>
        <p className="lead">
          This page isn’t finished yet. Until it is, everything is in the repo.
        </p>
        <a className="btn" href={REPO}>
          Open GitHub
        </a>
      </div>
    </section>
  );
}
