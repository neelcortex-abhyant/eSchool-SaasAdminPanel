"use client";

import { useState } from "react";

/** A value (school code, admission number) with a Copy button, for sharing sign-in details. */
export function CopyText({ value, label, className }: { value: string | null | undefined; label?: string; className?: string }) {
  const [copied, setCopied] = useState(false);
  if (!value) return <span className={className}>—</span>;
  async function copy() {
    try {
      await navigator.clipboard.writeText(value as string);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard blocked (permissions, insecure origin): the value is still selectable.
    }
  }
  return (
    <span className={`copy-text${className ? ` ${className}` : ""}`}>
      {label ? <span className="copy-text-label">{label}</span> : null}
      <code className="copy-text-value">{value}</code>
      <button type="button" className="copy-text-btn" onClick={() => void copy()} aria-label={`Copy ${label ?? value}`}>
        {copied ? "Copied" : "Copy"}
      </button>
    </span>
  );
}
