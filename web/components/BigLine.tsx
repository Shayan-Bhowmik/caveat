"use client";

import { Fragment, useEffect, useRef } from "react";
import { clamp, isCalm, ScrollTrigger } from "@/lib/motion";

/** A large sentence whose words appear one after another while scrolling. */
export function BigLine({ text }: { text: string }) {
  const line = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (!line.current || isCalm()) return;
    const words = [...line.current.children] as HTMLElement[];
    const show = (progress: number) =>
      words.forEach((word, i) => {
        word.style.opacity = String(clamp(0.14, 1, (progress * 1.15 - i / words.length) * 7));
      });
    const scroll = ScrollTrigger.create({
      trigger: line.current,
      start: "top 82%",
      end: "top 32%",
      onUpdate: ({ progress }) => show(progress),
      onRefresh: ({ progress }) => show(progress),
    });
    show(scroll.progress);
    return () => scroll.kill();
  }, []);
  return (
    <h2 className="big" ref={line}>
      {text.split(" ").map((word, i) => (
        <Fragment key={i}>
          <span>{word}</span>{" "}
        </Fragment>
      ))}
    </h2>
  );
}
