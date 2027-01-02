import type { Metadata } from "next";
import { Account } from "@/components/Account";

export const metadata: Metadata = {
  title: "Account",
  description: "Sign in with GitHub, manage your upload tokens or delete your account.",
  robots: { index: false },
};

export default function Page() {
  return <Account />;
}
