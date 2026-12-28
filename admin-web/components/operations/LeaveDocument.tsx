"use client";

import { openFile } from "@/components/people/Files";
import { useToast } from "@/components/ui/Toasts";
import { errorMessage } from "@/lib/academics";

export type LeaveAttachment = { id?: number; url: string; title?: string | null };
export type EncodedLeaveAttachment = { filename: string; content: string };

/** Opens a leave supporting document, including files that need the sign-in token. */
export function LeaveDocument({
  url,
  title,
  documents,
}: {
  url: string;
  title?: string | null;
  documents?: unknown;
}) {
  const toast = useToast();
  const extra = Array.isArray(documents)
    ? (documents as LeaveAttachment[]).filter((doc) => doc && typeof doc.url === "string")
    : [];
  const files = extra.length ? extra : [{ url, title }];

  return (
    <div>
      {files.map((file, index) => (
        <div key={`${file.url}-${index}`}>
          <button
            className="link-btn"
            type="button"
            onClick={() => {
              const target = file.url.startsWith("/api/v1/school-admin/academics/leaves/")
                ? `auth:${file.url.slice("/api/v1".length)}`
                : file.url;
              void openFile(target).catch((caught) =>
                toast("error", errorMessage(caught, "Unable to open the document.")),
              );
            }}
          >
            {file.title?.trim() || "Open document"}
          </button>
        </div>
      ))}
    </div>
  );
}

export function LeaveAttachmentInput({
  files,
  onChange,
  editing = false,
}: {
  files: File[];
  onChange: (files: File[]) => void;
  editing?: boolean;
}) {
  return (
    <label className="form-field">
      <span className="field-label">Supporting documents (optional)</span>
      <input
        type="file"
        multiple
        accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"
        onChange={(event) => onChange(Array.from(event.target.files ?? []))}
      />
      <span className="muted">
        PDF, JPG, PNG or WebP. Up to 5 files, 4 MB in total.
        {editing ? " Selecting new files replaces the existing attachments." : ""}
      </span>
    </label>
  );
}
