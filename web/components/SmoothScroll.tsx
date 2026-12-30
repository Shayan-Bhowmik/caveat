"use client";

import { usePathname } from "next/navigation";
import { useEffect } from "react";
import { resetScroll, ScrollTrigger, startSmoothScroll } from "@/lib/motion";

export function SmoothScroll() {
  const path = usePathname();
  useEffect(() => {
    const stop = startSmoothScroll();
    document.fonts.ready.then(() => ScrollTrigger.refresh());
    return stop;
  }, []);
  useEffect(() => {
    resetScroll();
    document.getElementById("main")?.classList.remove("out");
  }, [path]);
  return null;
}
