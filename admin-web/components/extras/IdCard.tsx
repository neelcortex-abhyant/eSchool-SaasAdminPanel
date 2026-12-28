"use client";

import { useCallback, useEffect, useState } from "react";
import { useOptions } from "@/components/ui/hooks";
import { apiBlobUrl } from "@/lib/api";
import { certificateVerifyHref } from "@/lib/certificateVerify";
import { ownSchool } from "@/lib/domains/school";
import type { CardKind } from "@/lib/extras/idCards";

export type CardSchool = { name: string; logo: string | null; address: string | null; phone: string | null };

export type CardData = {
  kind: CardKind;
  title: string;
  /** Up to five label/value pairs on the front. */
  lines: [string, string][];
  image: string | null;
  front: string | null;
  back: string | null;
  /** A QR code or barcode image from the server, when it makes one. */
  code?: string | null;
};

/** The school's name, logo, address and phone for the card header and back, from /school-admin/school. */
export function useCardSchool(): CardSchool {
  const state = useOptions(
    useCallback(
      () =>
        ownSchool()
          .then((school) => [{ name: school.name || "School", logo: safeImage(school.logo), address: school.address || null, phone: school.support_phone || null }])
          .catch(() => [{ name: "School", logo: null, address: null, phone: null }]),
      [],
    ),
  );
  return state.options[0] ?? { name: "School", logo: null, address: null, phone: null };
}

/** Only web or site-relative image addresses are shown. */
export function safeImage(value: string | null | undefined): string | null {
  if (!value) return null;
  return /^https?:\/\//i.test(value) || value.startsWith("/") || /^data:image\/(png|jpeg|gif|svg\+xml);base64,/i.test(value) ? value : null;
}

/** True when the value is already a picture, not a verify link that should become a QR code. */
export function isCardImage(value: string | null | undefined): boolean {
  const text = (value ?? "").trim();
  if (!text) return false;
  if (/^data:image\//i.test(text) || text.startsWith("blob:")) return true;
  return /\.(png|jpe?g|gif|svg|webp)(\?|$)/i.test(text);
}

export function initials(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() ?? "")
      .join("") || "?"
  );
}

function CardPhoto({ image, name }: { image: string | null; name: string }) {
  const [src, setSrc] = useState<string | null>(safeImage(image));
  useEffect(() => {
    let live = true;
    let blobUrl: string | null = null;
    const raw = (image || "").trim();
    if (!raw) {
      setSrc(null);
      return;
    }
    if (raw.startsWith("blob:")) {
      setSrc(raw);
      return;
    }
    const route = raw.startsWith("/api/v1") ? raw.replace(/^\/api\/v1/, "") : raw.startsWith("/school-admin") ? raw : "";
    if (!route) {
      setSrc(safeImage(raw));
      return;
    }
    void apiBlobUrl(route).then((url) => {
      blobUrl = url;
      if (live) setSrc(url);
      else URL.revokeObjectURL(url);
    }).catch(() => {
      if (live) setSrc(null);
    });
    return () => {
      live = false;
      if (blobUrl) URL.revokeObjectURL(blobUrl);
    };
  }, [image]);
  return src ? <img className="idc-photo" src={src} alt="" /> : <span className="idc-photo idc-photo-text">{initials(name)}</span>;
}

/** Draws a QR code for a verify link, or shows an image the server already made. */
function CardCode({ code }: { code: string | null | undefined }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    const raw = (code || "").trim();
    if (!raw) {
      setSrc(null);
      return;
    }
    if (isCardImage(raw)) {
      setSrc(safeImage(raw));
      return;
    }
    const href = certificateVerifyHref(raw) || raw;
    void import("qrcode")
      .then((mod) => {
        const QR = "toDataURL" in mod ? mod : (mod as { default: typeof mod }).default;
        return QR.toDataURL(href, { margin: 1, width: 128, errorCorrectionLevel: "M" });
      })
      .then((url) => {
        if (live) setSrc(url);
      })
      .catch(() => {
        if (live) setSrc(null);
      });
    return () => {
      live = false;
    };
  }, [code]);
  return src ? <img className="idc-code" src={src} alt="QR code" /> : null;
}

/** One ID card, front and back, at CR80 size (85.6 × 54 mm) when printed. */
export function IdCardView({ card, school }: { card: CardData; school: CardSchool }) {
  const label = card.kind === "student" ? "Student" : "Staff";
  return (
    <div className={`idc-pair is-${card.kind}`}>
      <article className="idc idc-front" aria-label={`${label} ID card, front`}>
        <header className="idc-band">
          {school.logo ? <img className="idc-logo" src={school.logo} alt="" /> : <span className="idc-logo idc-logo-text">{initials(school.name)}</span>}
          <span className="idc-school">{school.name}</span>
          <span className="idc-kind">{label}</span>
        </header>
        <div className="idc-body">
          <CardPhoto image={card.image} name={card.title} />
          <div className="idc-details">
            <strong className="idc-name">{card.title}</strong>
            <dl>
              {card.lines
                .slice(0, 5)
                .filter(([name, value]) => {
                  const front = (card.front || "").toLowerCase();
                  if (!front) return true;
                  return !front.includes(name.toLowerCase()) && !front.includes(value.toLowerCase());
                })
                .map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
        <CardCode code={card.code} />
        {card.front ? <p className="idc-note">{card.front}</p> : null}
      </article>
      <article className="idc idc-back" aria-label={`${label} ID card, back`}>
        <header className="idc-band idc-band-thin">
          <span className="idc-school">{school.name}</span>
        </header>
        <div className="idc-back-body">
          {card.back ? (
            <>
              <p className="idc-small">Additional information</p>
              <p className="idc-back-text">{card.back}</p>
            </>
          ) : (
            <p className="idc-small">No extra back text.</p>
          )}
          <div className="idc-back-contact">
            {school.address ? <p className="idc-small">{school.address}</p> : null}
            {school.phone ? <p className="idc-small">Phone: {school.phone}</p> : null}
            <p className="idc-small idc-return">If found, please return to the school.</p>
          </div>
        </div>
      </article>
    </div>
  );
}
