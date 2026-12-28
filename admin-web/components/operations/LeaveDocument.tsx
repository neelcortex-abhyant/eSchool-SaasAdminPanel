"use client";

import { openFile } from "@/components/people/Files";

/** Opens a leave supporting document, including files that need the sign-in token. */
export function LeaveDocument({ url, title }: { url: string; title?: string | null }) {
  return (
    <button className="link-btn" type="button" onClick={() => void openFile(url)}>
      {title?.trim() || "Open document"}
    </button>
  );
}
