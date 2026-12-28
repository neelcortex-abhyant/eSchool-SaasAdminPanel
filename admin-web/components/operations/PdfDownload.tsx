"use client";

import { useState } from "react";
import { apiBlobUrl } from "@/lib/api";
import { certificatePdfFallback } from "@/lib/certificatePdf";

/** Downloads a PDF the server makes for signed-in users (fetched with the session token, then saved). */
export function PdfDownload({ path, fileName, label = "Download PDF", className = "btn-pill btn-pill-green-soft" }: { path: string; fileName: string; label?: string; className?: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <span>
      <button
        className={className}
        type="button"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            let url: string;
            try {
              url = await apiBlobUrl(path, 20_000);
            } catch (caught) {
              const fallback = await certificatePdfFallback(path).catch(() => null);
              if (!fallback) throw caught;
              url = fallback;
            }
            const link = document.createElement("a");
            link.href = url;
            link.download = fileName.replace(/[^A-Za-z0-9._-]+/g, "-");
            document.body.appendChild(link);
            link.click();
            link.remove();
            setTimeout(() => URL.revokeObjectURL(url), 60_000);
          } catch (caught) {
            setError(caught instanceof Error ? caught.message : "Couldn't download the PDF.");
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "Downloading…" : error ? "Couldn't download, try again" : label}
      </button>
      {error ? <span className="muted"> {error}</span> : null}
    </span>
  );
}
