"use client";

import { useToast } from "@/components/ui/Toasts";
import { shareText, whatsappUrl } from "@/lib/tableExport";

/** Copy, send (share sheet) and WhatsApp for one link, e.g. an online class or study material. */
export function LinkActions({ url, title, text }: { url: string; title: string; text?: string }) {
  const toast = useToast();
  if (!/^https?:\/\//i.test(url)) return null;
  const message = text || title;
  return (
    <>
      <button
        type="button"
        className="link-btn"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(url);
            toast("success", "Link copied.");
          } catch {
            toast("error", "Couldn't copy. Select the link and copy it.");
          }
        }}
      >
        Copy link
      </button>
      <button
        type="button"
        className="link-btn"
        onClick={async () => {
          const result = await shareText(title, message, url);
          if (result === "copied") toast("success", "Copied with the link. Paste it into a message or e-mail.");
        }}
      >
        Send link
      </button>
      <a className="link-btn" href={whatsappUrl(`${message}\n${url}`)} target="_blank" rel="noopener noreferrer">
        WhatsApp
      </a>
    </>
  );
}
