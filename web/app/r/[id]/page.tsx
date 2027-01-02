import type { Metadata } from "next";
import { SharedReport } from "@/components/SharedReport";
import sample from "@/data/sample.json";

export const metadata: Metadata = {
  title: "Report",
  description: "A test report of an AI agent, shared with Caveat.",
  robots: { index: false },
};

// The server never sees a report. The browser gets it from the API.
export const dynamic = "force-static";
export const generateStaticParams = () => [{ id: "sample" }];

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <SharedReport key={id} id={id} sample={id === "sample" ? sample : undefined} />;
}
