/** Builds a simple one-page PDF of left-aligned text lines, used when the API cannot return a file. */
function latin1(value: string): string {
  return value.replace(/[^\x00-\xff]/g, "?").replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
}

export function simplePdf(lines: string[]): Uint8Array {
  const wrapped: string[] = [];
  for (const line of lines) {
    const text = String(line ?? "");
    if (!text) {
      wrapped.push("");
      continue;
    }
    for (let i = 0; i < text.length; i += 90) wrapped.push(text.slice(i, i + 90));
  }
  const commands = ["BT", "/F1 12 Tf", "50 780 Td"];
  wrapped.slice(0, 40).forEach((line, index) => {
    if (index) commands.push("0 -18 Td");
    commands.push(`(${latin1(line)}) Tj`);
  });
  commands.push("ET");
  const stream = commands.join("\n");
  const objects = [
    "1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n",
    "2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n",
    "3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>endobj\n",
    `4 0 obj<< /Length ${stream.length} >>stream\n${stream}\nendstream\nendobj\n`,
    "5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n",
  ];
  let body = "%PDF-1.4\n";
  const offsets = [0];
  for (const object of objects) {
    offsets.push(body.length);
    body += object;
  }
  const xref = body.length;
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets.slice(1)) body += `${String(offset).padStart(10, "0")} 00000 n \n`;
  body += `trailer<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return new TextEncoder().encode(body);
}
