/** Builds a PDF of left-aligned text lines, used when the API cannot return a file. */
export type PdfSignature = { jpeg: string; width: number; height: number };

function latin1(value: string): string {
  return value.replace(/[^\x00-\xff]/g, "?").replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
}

export async function loadPdfSignature(src: string): Promise<PdfSignature | null> {
  if (!src || typeof document === "undefined") return null;
  try {
    let url = src;
    const stored = src.match(/\/(?:api\/v1\/public\/schools\/logos|api\/school-logos)\/([^/?#]+)$/);
    if (stored) url = `/api/school-logos/${stored[1]}`;
    else if (!src.startsWith("/") && !/^data:image\/(png|jpeg|gif|webp);base64,/i.test(src) && !/^https?:\/\//i.test(src)) return null;
    if (src.startsWith("//")) return null;

    const response = await fetch(url);
    if (!response.ok) return null;
    const blob = await response.blob();
    if (!blob.type.startsWith("image/") || blob.size > 2 * 1024 * 1024) return null;
    const objectUrl = URL.createObjectURL(blob);
    try {
      const image = new Image();
      await new Promise<void>((resolve, reject) => {
        image.onload = () => resolve();
        image.onerror = () => reject(new Error("Unable to load signature"));
        image.src = objectUrl;
      });
      if (!image.naturalWidth || !image.naturalHeight) return null;
      const scale = Math.min(1, 600 / image.naturalWidth, 300 / image.naturalHeight);
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const context = canvas.getContext("2d");
      if (!context) return null;
      context.fillStyle = "#ffffff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      const binary = atob(canvas.toDataURL("image/jpeg", 0.92).split(",")[1]);
      return { jpeg: binary, width: canvas.width, height: canvas.height };
    } finally {
      URL.revokeObjectURL(objectUrl);
    }
  } catch {
    return null;
  }
}

export function simplePdf(lines: string[], signature?: PdfSignature | null): Uint8Array {
  const wrapped: string[] = [];
  for (const line of lines) {
    const text = String(line ?? "");
    if (!text) {
      wrapped.push("");
      continue;
    }
    for (const paragraph of text.split(/\r?\n/)) {
      let remaining = paragraph;
      if (!remaining) wrapped.push("");
      while (remaining.length > 80) {
        const split = remaining.lastIndexOf(" ", 80);
        const end = split > 0 ? split : 80;
        wrapped.push(remaining.slice(0, end));
        remaining = remaining.slice(end).trimStart();
      }
      if (remaining) wrapped.push(remaining);
    }
  }

  const pages: { lines: string[]; signature: boolean }[] = [];
  for (let i = 0; i < wrapped.length; i += 40) {
    pages.push({ lines: wrapped.slice(i, i + 40), signature: false });
  }
  if (!pages.length) pages.push({ lines: [], signature: false });
  if (signature) {
    const last = pages[pages.length - 1];
    if (last.lines.length > 34) pages.push({ lines: [], signature: true });
    else last.signature = true;
  }

  const objects: string[] = ["", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"];
  let imageId = 0;
  if (signature) {
    objects.push(`<< /Type /XObject /Subtype /Image /Width ${signature.width} /Height ${signature.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${signature.jpeg.length} >>stream\n${signature.jpeg}\nendstream`);
    imageId = objects.length;
  }
  const pageIds: number[] = [];
  for (const page of pages) {
    const commands = ["BT", "/F1 12 Tf", "50 780 Td"];
    page.lines.forEach((line, index) => {
      if (index) commands.push("0 -18 Td");
      commands.push(`(${latin1(line)}) Tj`);
    });
    commands.push("ET");
    if (page.signature && signature) {
      const scale = Math.min(140 / signature.width, 65 / signature.height);
      const width = signature.width * scale;
      const height = signature.height * scale;
      const top = 780 - page.lines.length * 18;
      commands.push(`q ${width.toFixed(2)} 0 0 ${height.toFixed(2)} ${(545 - width).toFixed(2)} ${(top - height).toFixed(2)} cm /Sig Do Q`);
      commands.push(`BT /F1 10 Tf 405 ${(top - height - 15).toFixed(2)} Td (Principal) Tj ET`);
    }
    const stream = commands.join("\n");
    objects.push(`<< /Length ${stream.length} >>stream\n${stream}\nendstream`);
    const contentId = objects.length;
    const resources = `/Font << /F1 3 0 R >>${page.signature && imageId ? ` /XObject << /Sig ${imageId} 0 R >>` : ""}`;
    objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents ${contentId} 0 R /Resources << ${resources} >> >>`);
    pageIds.push(objects.length);
  }
  objects[0] = "<< /Type /Catalog /Pages 2 0 R >>";
  objects[1] = `<< /Type /Pages /Kids [${pageIds.map((id) => `${id} 0 R`).join(" ")}] /Count ${pageIds.length} >>`;

  let body = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((object, index) => {
    offsets.push(body.length);
    body += `${index + 1} 0 obj${object}\nendobj\n`;
  });
  const xref = body.length;
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets) body += `${String(offset).padStart(10, "0")} 00000 n \n`;
  body += `trailer<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  const bytes = new Uint8Array(body.length);
  for (let i = 0; i < body.length; i++) bytes[i] = body.charCodeAt(i) & 0xff;
  return bytes;
}
