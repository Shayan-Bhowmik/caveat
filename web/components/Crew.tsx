"use client";

import { type CSSProperties, useEffect, useRef } from "react";
import { HELPERS } from "@/lib/crew";

/** The five helpers behind the leaves of a branch, built from flat cut-outs. They lean and blink. */
export function Crew() {
  const scene = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const point = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      scene.current?.style.setProperty("--mouse", (event.clientX / innerWidth).toFixed(3));
    };
    addEventListener("pointermove", point, { passive: true });
    return () => removeEventListener("pointermove", point);
  }, []);

  return (
    <div className="crew" ref={scene}>
      <ul>
        {HELPERS.map(({ id, name, says, box: [left, top, width, height], eyes }) => {
          const place = {
            left: `${left}%`,
            top: `${top}%`,
            width: `${width}%`,
            height: `${height}%`,
            "--at": (left + width / 2) / 100,
          } as CSSProperties;
          return (
            <li key={id} style={place}>
              <button>
                <span className="bubble">
                  <b>Hi, I’m {name}.</b> {says}
                </span>
              </button>
              <span className="lean">
                <span className="sway">
                  <img src={`/crew/scene/${id}.webp`} alt="" />
                  {eyes && (
                    <img
                      className="eyes"
                      src={`/crew/scene/${id}-eyes.webp`}
                      alt=""
                      style={{ transformOrigin: `50% ${eyes}%` }}
                    />
                  )}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
      <img className="branch" src="/crew/scene/branch.webp" alt="" fetchPriority="high" />
    </div>
  );
}
