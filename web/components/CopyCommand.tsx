"use client";

import { useState } from "react";

export function CopyCommand({ command }: { command: string }) {
  const [label, setLabel] = useState("Copy");
  async function copy() {
    try {
      await navigator.clipboard.writeText(command);
      setLabel("Copied");
    } catch {
      setLabel("Select to copy"); // The browser doesn't allow it.
    }
    setTimeout(() => setLabel("Copy"), 1500);
  }
  return (
    <button className="cmd" onClick={copy}>
      <code>{command}</code>
      <span aria-live="polite">{label}</span>
    </button>
  );
}
