"use client";

import { useEffect, useRef, useState } from "react";
import { peopleService, type GuardianLink } from "@/lib/people";
import { whatsappUrl } from "@/lib/tableExport";

/**
 * "Message family" for one student's record (IE-019): the parent's WhatsApp, SMS or e-mail,
 * opened on this device with the message filled in. The school's server can only send app
 * notifications to everyone in an audience, so a message to one family goes this way.
 */
export function FamilyMessage({ studentId, subject, text }: { studentId: number; subject: string; text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="link-btn" type="button" onClick={() => setOpen(true)}>
        Message family
      </button>
      {open ? <FamilyMessageDialog studentId={studentId} subject={subject} text={text} onClose={() => setOpen(false)} /> : null}
    </>
  );
}

function FamilyMessageDialog({ studentId, subject, text, onClose }: { studentId: number; subject: string; text: string; onClose: () => void }) {
  const [guardians, setGuardians] = useState<GuardianLink[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState(text);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let cancelled = false;
    peopleService("students")
      .getStudent(studentId)
      .then((student) => !cancelled && setGuardians([...student.guardians].sort((a, b) => Number(b.is_primary) - Number(a.is_primary))))
      .catch(() => !cancelled && setError("The family's contact details couldn't be loaded."));
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      cancelled = true;
      window.removeEventListener("keydown", onKey);
    };
  }, [studentId, onClose]);

  return (
    <div className="modal-backdrop" role="presentation" onClick={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal-card acad-modal record-dialog" role="dialog" aria-modal="true" aria-labelledby="family-message-title">
        <h2 id="family-message-title">Message the family</h2>
        <label className="form-field field-span family-message-field" htmlFor="family-message-text">
          <span className="field-label">Message</span>
          <textarea id="family-message-text" rows={5} value={message} onChange={(event) => setMessage(event.target.value)} />
        </label>
        {error ? <p className="field-error">{error}</p> : null}
        {!guardians && !error ? <p className="muted">Loading the family’s contacts…</p> : null}
        {guardians && guardians.length === 0 ? <p className="muted">No parent or guardian is linked to this student.</p> : null}
        {guardians?.length ? (
          <ul className="family-contacts">
            {guardians.map((guardian) => (
              <li key={guardian.parent_id}>
                <strong>{guardian.name}</strong>
                <span className="muted">
                  {" "}
                  · {guardian.relationship}
                  {guardian.is_primary ? " · primary" : ""}
                </span>
                <div className="family-contact-actions">
                  {guardian.mobile ? (
                    <>
                      <a className="link-btn" href={whatsappUrl(message, guardian.mobile)} target="_blank" rel="noopener noreferrer">
                        WhatsApp
                      </a>
                      <a className="link-btn" href={`sms:${guardian.mobile.replace(/[^\d+]/g, "")}?body=${encodeURIComponent(message)}`}>
                        SMS
                      </a>
                    </>
                  ) : (
                    <span className="muted">No mobile</span>
                  )}
                  {guardian.email ? (
                    <a className="link-btn" href={`mailto:${encodeURIComponent(guardian.email)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(message)}`}>
                      E-mail
                    </a>
                  ) : (
                    <span className="muted">No e-mail</span>
                  )}
                </div>
              </li>
            ))}
          </ul>
        ) : null}
        <div className="resource-actions acad-modal-actions">
          <button ref={closeRef} type="button" className="btn-pill btn-pill-green" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
