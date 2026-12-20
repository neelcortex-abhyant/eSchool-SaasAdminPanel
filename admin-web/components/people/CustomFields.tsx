"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { SelectField, TextField } from "@/components/ui/Fields";
import { FormModal } from "@/components/ui/FormModal";
import { useFormErrors, useOptions } from "@/components/ui/hooks";
import { useToast } from "@/components/ui/Toasts";
import { InfoCard } from "@/components/people/Profile";
import { getOne, replace, type Raw } from "@/lib/extras/api";
import { peopleSource, type PeopleModule } from "@/lib/people";
import { num, str } from "@/lib/teaching/client";

/** Whose extra fields: a student (students.id), or a staff member, teacher or parent (users.id). */
export type CustomFieldEntity = "student" | "staff" | "parent";

export type CustomFieldValue = {
  key: string;
  label: string;
  type: "text" | "number" | "date" | "select" | "boolean";
  required: boolean;
  choices: string[];
  value: string | null;
};

function choicesOf(raw: unknown): string[] {
  const list = Array.isArray(raw) ? raw : raw && typeof raw === "object" ? Object.values(raw as Record<string, unknown>) : [];
  return list.map((item) => str(item).trim()).filter(Boolean);
}

export function toCustomFields(data: Raw): CustomFieldValue[] {
  return (Array.isArray(data.items) ? (data.items as Raw[]) : []).map((row) => ({
    key: str(row.field_key),
    label: str(row.label) || str(row.field_key),
    type: (["number", "date", "select", "boolean"].includes(str(row.field_type)) ? str(row.field_type) : "text") as CustomFieldValue["type"],
    required: num(row.required) === 1,
    choices: choicesOf(row.options),
    value: row.value === null || row.value === undefined ? null : str(row.value),
  }));
}

export function shownValue(field: CustomFieldValue): string | null {
  if (field.value === null || field.value === "") return null;
  if (field.type === "boolean") return field.value === "1" ? "Yes" : "No";
  return field.value;
}

const ENTITY: Record<PeopleModule, CustomFieldEntity> = { students: "student", teachers: "staff", staff: "staff", parents: "parent" };

/**
 * The school's extra fields for one person, with what was entered, and an Edit form.
 * Sample-data people pages have no server records, so the card only shows on live pages.
 */
export function CustomFieldsCard({ module, id }: { module: PeopleModule; id: number }) {
  if (peopleSource(module) !== "live") return null;
  return <CustomFieldsBody entity={ENTITY[module]} id={id} />;
}

function CustomFieldsBody({ entity, id }: { entity: CustomFieldEntity; id: number }) {
  const toast = useToast();
  const state = useOptions(useCallback(() => getOne(`/user-form-field-values/${entity}/${id}`).then((data) => [toCustomFields(data)]), [entity, id]));
  const fields = state.options[0] ?? [];
  const [editing, setEditing] = useState(false);

  // Nothing to show when the school hasn't added extra fields for this kind of person.
  if (!state.loading && !state.error && fields.length === 0) return null;
  return (
    <InfoCard
      title="Additional details"
      action={
        fields.length ? (
          <button className="link-btn" type="button" onClick={() => setEditing(true)}>
            Edit
          </button>
        ) : null
      }
      rows={fields.map((field) => ({ label: field.label, value: shownValue(field) }))}
    >
      {state.loading && !fields.length ? <div className="skeleton" style={{ height: 40 }} /> : null}
      {state.error ? <p className="muted people-empty">Additional details couldn&apos;t load right now.</p> : null}
      <p className="muted people-empty">
        These fields are set up under <Link href="/school/additional-user-fields">Additional user fields</Link>.
      </p>
      {editing ? (
        <CustomFieldsForm
          entity={entity}
          id={id}
          fields={fields}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            toast("success", "Additional details saved.");
            void state.reload();
          }}
        />
      ) : null}
    </InfoCard>
  );
}

function CustomFieldsForm({ entity, id, fields, onClose, onSaved }: { entity: CustomFieldEntity; id: number; fields: CustomFieldValue[]; onClose: () => void; onSaved: () => void }) {
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((field) => [field.key, field.value ?? ""])));
  const [saving, setSaving] = useState(false);
  const errors = useFormErrors();

  async function submit() {
    const invalid: Record<string, string> = {};
    for (const field of fields) {
      const value = (values[field.key] ?? "").trim();
      if (field.required && !value) invalid[field.key] = `Enter ${field.label.toLowerCase()}.`;
      else if (value && field.type === "number" && !Number.isFinite(Number(value))) invalid[field.key] = "Enter a number.";
    }
    if (Object.keys(invalid).length) {
      errors.setFieldErrors(invalid);
      return;
    }
    errors.clear();
    setSaving(true);
    try {
      await replace(`/user-form-field-values/${entity}/${id}`, { values: Object.fromEntries(fields.map((field) => [field.key, (values[field.key] ?? "").trim() || null])) });
      onSaved();
    } catch (caught) {
      errors.fromError(caught, "Unable to save the additional details.");
      setSaving(false);
    }
  }

  const set = (key: string) => (value: string) => setValues((current) => ({ ...current, [key]: value }));
  return (
    <FormModal title="Additional details" error={errors.formError} saving={saving} submitLabel="Save" onSubmit={() => void submit()} onClose={onClose}>
      {fields.map((field) => {
        const common = { id: `cf-${field.key}`, label: field.label, required: field.required, value: values[field.key] ?? "", onChange: set(field.key), error: errors.fieldErrors[field.key] };
        if (field.type === "select") return <SelectField key={field.key} {...common} placeholder="Choose" options={field.choices.map((choice) => ({ value: choice, label: choice }))} />;
        if (field.type === "boolean") return <SelectField key={field.key} {...common} placeholder="Not set" options={[{ value: "1", label: "Yes" }, { value: "0", label: "No" }]} />;
        return <TextField key={field.key} {...common} type={field.type === "number" ? "number" : field.type === "date" ? "date" : "text"} maxLength={field.type === "text" ? 2000 : undefined} />;
      })}
    </FormModal>
  );
}
