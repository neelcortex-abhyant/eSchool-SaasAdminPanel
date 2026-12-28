"use client";

import { useState } from "react";
import { FormModal } from "@/components/ui/FormModal";
import { useToast } from "@/components/ui/Toasts";
import { StudentSearch } from "@/components/extras/Frame";
import { sendNotification } from "@/lib/operations/notices";
import { AUDIENCES, type Audience } from "@/lib/operations/types";
import type { StudentRow } from "@/lib/people";

export type NotifyDraft = { title: string; body: string; audience?: Audience[]; studentId?: number };

/**
 * Sends an app notification about a record (holiday, exam, leave, online class…) through the
 * school's Notifications (POST /school-admin/notifications). The text is filled in from the record
 * and can be changed; the admin chooses who gets it. It also appears under Notifications.
 */
export function NotifyDialog({ draft, onClose }: { draft: NotifyDraft; onClose: () => void }) {
  const toast = useToast();
  const [title, setTitle] = useState(draft.title.slice(0, 255));
  const [body, setBody] = useState(draft.body);
  const [audience, setAudience] = useState<Audience[]>(draft.audience?.length ? draft.audience : ["students", "parents"]);
  const [student, setStudent] = useState<StudentRow | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  function toggle(value: Audience) {
    setAudience((current) => {
      if (value === "all") return current.includes("all") ? [] : ["all"];
      const without = current.filter((item) => item !== "all" && item !== value);
      return current.includes(value) ? without : [...without, value];
    });
  }

  return (
    <FormModal
      title="Send a notification"
      description="Goes to the InstituteEra app of the people you choose, and is listed under Notifications."
      error={error}
      saving={saving}
      submitLabel="Send"
      onClose={onClose}
      onSubmit={async () => {
        setError("");
        setSaving(true);
        try {
          await sendNotification({ title, body, audience, student_id: student?.id ?? draft.studentId });
          toast("success", "Notification sent.");
          onClose();
        } catch (caught) {
          setError(caught instanceof Error ? caught.message : "Unable to send the notification.");
        } finally {
          setSaving(false);
        }
      }}
    >
      <label className="form-field field-span">
        <span>Title</span>
        <input value={title} maxLength={255} onChange={(event) => setTitle(event.target.value)} required />
      </label>
      <label className="form-field field-span">
        <span>Message</span>
        <textarea rows={5} value={body} onChange={(event) => setBody(event.target.value)} required />
      </label>
      <fieldset className="form-field field-span notify-audience">
        <legend>Send to</legend>
        {AUDIENCES.map((option) => (
          <label key={option.value} className="checkbox-row">
            <input type="checkbox" checked={audience.includes(option.value)} onChange={() => toggle(option.value)} /> {option.label}
          </label>
        ))}
      </fieldset>
      <StudentSearch id="notify-student" label="One student and family (optional)" value={student} onChange={setStudent} />
    </FormModal>
  );
}
