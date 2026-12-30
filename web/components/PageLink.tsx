"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ComponentProps, MouseEvent } from "react";
import { isCalm } from "@/lib/motion";

type Props = ComponentProps<typeof Link> & { href: string; onNavigate?: () => void };

/** A link inside the site. The old page fades out first. */
export function PageLink({ href, onNavigate, ...rest }: Props) {
  const router = useRouter();
  const here = usePathname();

  function leave(event: MouseEvent) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; // A new tab.
    onNavigate?.();
    if (href === here || isCalm()) return;
    event.preventDefault();
    document.getElementById("main")?.classList.add("out");
    setTimeout(() => router.push(href), 220);
  }

  return <Link href={href} onClick={leave} {...rest} />;
}
