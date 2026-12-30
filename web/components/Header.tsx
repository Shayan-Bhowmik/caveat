"use client";

import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { PAGES } from "@/lib/pages";
import { Logo } from "./Logo";
import { PageLink } from "./PageLink";

export function Header() {
  const here = usePathname();
  const [open, setOpen] = useState(false);
  const header = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      if (!header.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      toggle.current?.focus();
    };
    addEventListener("pointerdown", outside);
    addEventListener("focusin", outside);
    addEventListener("keydown", escape);
    return () => {
      removeEventListener("pointerdown", outside);
      removeEventListener("focusin", outside);
      removeEventListener("keydown", escape);
    };
  }, [open]);

  return (
    <header ref={header}>
      <div className="bar">
        <Logo />
        <button
          className="toggle"
          ref={toggle}
          aria-label="Menu"
          aria-expanded={open}
          aria-controls="menu"
          onClick={() => setOpen(!open)}
        >
          <svg viewBox="0 0 20 20" aria-hidden="true">
            <path d="M3 6.5H17" />
            <path d="M3 13.5H17" />
          </svg>
        </button>
      </div>
      <div className={open ? "drop open" : "drop"} id="menu" inert={!open}>
        <nav aria-label="Pages">
          <ul>
            {PAGES.map(({ path, name }) => (
              <li key={path}>
                <PageLink
                  href={path}
                  aria-current={path === here ? "page" : undefined}
                  onNavigate={() => setOpen(false)}
                >
                  {name}
                </PageLink>
              </li>
            ))}
          </ul>
          <img className="peek" src="/crew/blame.webp" alt="" />
        </nav>
      </div>
    </header>
  );
}
