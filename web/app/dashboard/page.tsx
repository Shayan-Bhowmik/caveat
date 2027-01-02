import type { Metadata } from "next";
import { Dashboard } from "@/components/Dashboard";

export const metadata: Metadata = {
  title: "Dashboard",
  description: "Your projects, the history of their test reports, and what broke them most often.",
  robots: { index: false },
};

export default function Page() {
  return <Dashboard />;
}
