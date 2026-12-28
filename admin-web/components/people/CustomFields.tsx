"use client";

import { useCallback, useMemo, useState } from "react";
import { ErrorAlert } from "@/components/ui/ErrorAlert";
import { SelectField, TextField } from "@/components/ui/Fields";
import { useFormErrors, useOptions } from "@/components/ui/hooks";
import { useToast } from "@/components/ui/Toasts";
import { FormSection, InfoCard } from "@/components/people/Profile";
import { AcademicApiError, errorMessage } from "@/lib/academics";
import { getOne, listRows, type Raw } from "@/lib/extras/api";
import { num, request, str } from "@/lib/teaching/client";

export type CustomFieldEntity = "student" | "staff" | "parent" | "user";

type FormValue = {
  id: number;
  label: string;
  field_type: string;
  required: boolean;
  options: string[];
  value: string;
};

function parseOptions(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map((item) => String(item).trim()).filter(Boolean);
  if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw) as unknown;
      if (Array.isArray(parsed)) return parsed.map((item) => String(item).trim()).filter(Boolean);
    } catch {
      return raw.split(",").map((item) => item.trim()).filter(Boolean);
    }
  }
  return [];
}

function toField(row: Raw): FormValue {
  return {
    id: num(row.id),
    label: str(row.label) || str(row.field_key),
    field_type: str(row.field_type) || "text",
    required: Number(row.required) === 1,
    options: parseOptions(row.options ?? row.options_json),
    value: str(row.value),
  };
}

/** Loads and saves extra details defined under Additional user fields. */
export async function saveCustomFieldValues(entityType: CustomFieldEntity, entityId: number, values: Record<number, string>): Promise<void> {
  const entries = Object.entries(values).filter(([, value]) => value.trim());
  if (!entries.length) return;
  await request(
    `/school-admin/form-values?entity_type=${encodeURIComponent(entityType)}&entity_id=${entityId}`,
    { method: "PUT", body: JSON.stringify({ values: Object.fromEntries(entries.map(([id, value]) => [id, value])) }) },
    "Unable to save the additional details.",
  );
}

/** Extra details collected while creating a person, before the profile exists. */
export function CustomFieldsDraft({
  entityType,
  values,
  onChange,
  sectionTitle,
  sectionDescription,
}: {
  entityType: CustomFieldEntity;
  values: Record<number, string>;
  onChange: (values: Record<number, string>) => void;
  sectionTitle?: string;
  sectionDescription?: string;
}) {
  const loader = useCallback(
    () => listRows("/user-form-fields", { entity_type: entityType }).then((rows) => rows.map(toField)).catch(() => [] as FormValue[]),
    [entityType],
  );
  const state = useOptions(loader);
  const fields = state.options;
  if (!fields.length) return null;
  const body = (
    <div className="resource-fields">
      {fields.map((field) => {
        const id = `cf-draft-${entityType}-${field.id}`;
        const value = values[field.id] ?? "";
        const set = (next: string) => onChange({ ...values, [field.id]: next });
        if (field.field_type === "select") {
          return <SelectField key={field.id} id={id} label={field.label} required={field.required} value={value} onChange={set} options={field.options.map((option) => ({ value: option, label: option }))} />;
        }
        if (field.field_type === "boolean") {
          return <SelectField key={field.id} id={id} label={field.label} required={field.required} value={value} onChange={set} options={[{ value: "yes", label: "Yes" }, { value: "no", label: "No" }]} />;
        }
        return <TextField key={field.id} id={id} label={field.label} required={field.required} type={field.field_type === "number" ? "number" : field.field_type === "date" ? "date" : "text"} value={value} onChange={set} />;
      })}
    </div>
  );
  if (sectionTitle) return <FormSection title={sectionTitle} description={sectionDescription}>{body}</FormSection>;
  return body;
}

export function CustomFieldsCard({ entityType, entityId }: { entityType: CustomFieldEntity; entityId: number }) {
  const toast = useToast();
  const loader = useCallback(
    () => getOne("/form-values", { entity_type: entityType, entity_id: entityId }).then((row) => (Array.isArray(row.items) ? (row.items as Raw[]).map(toField) : [])),
    [entityType, entityId],
  );
  const state = useOptions(loader);
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<number, string>>({});
  const [saving, setSaving] = useState(false);
  const errors = useFormErrors();
  const fields = state.options;
  const shown = useMemo(() => fields.map((field) => [field.label, field.value || "—"] as [string, string]), [fields]);

  if (state.error instanceof AcademicApiError && state.error.status === 404) {
    return (
      <InfoCard title="Additional details">
        <p className="muted">Additional details can be saved after the school server is updated.</p>
      </InfoCard>
    );
  }
  if (state.error) return <InfoCard title="Additional details"><ErrorAlert error={state.error} onRetry={() => void state.reload()} /></InfoCard>;
  if (state.loading && !fields.length) return <InfoCard title="Additional details"><div className="skeleton" style={{ height: 48 }} /></InfoCard>;
  if (!fields.length) return null;

  return (
    <InfoCard
      title="Additional details"
      action={
        editing ? undefined : (
          <button className="link-btn" type="button" onClick={() => { setValues(Object.fromEntries(fields.map((field) => [field.id, field.value]))); setEditing(true); }}>
            Edit
          </button>
        )
      }
    >
      {editing ? (
        <form
          className="resource-fields"
          onSubmit={async (event) => {
            event.preventDefault();
            const invalid: Record<string, string> = {};
            for (const field of fields) {
              const value = (values[field.id] ?? "").trim();
              if (field.required && !value) invalid[`f${field.id}`] = `Enter ${field.label}.`;
              else if (field.field_type === "number" && value && Number.isNaN(Number(value))) invalid[`f${field.id}`] = `${field.label} must be a number.`;
              else if (field.field_type === "date" && value && !/^\d{4}-\d{2}-\d{2}$/.test(value)) invalid[`f${field.id}`] = `${field.label} must be a date.`;
            }
            if (Object.keys(invalid).length) {
              errors.setFieldErrors(invalid);
              return;
            }
            errors.clear();
            setSaving(true);
            try {
              await request(
                `/school-admin/form-values?entity_type=${encodeURIComponent(entityType)}&entity_id=${entityId}`,
                { method: "PUT", body: JSON.stringify({ values: Object.fromEntries(fields.map((field) => [String(field.id), values[field.id] ?? ""])) }) },
                "Unable to save the additional details.",
              );
              toast("success", "Additional details saved.");
              setEditing(false);
              void state.reload();
            } catch (caught) {
              errors.fromError(caught, errorMessage(caught, "Unable to save the additional details."));
            } finally {
              setSaving(false);
            }
          }}
        >
          {fields.map((field) => {
            const id = `cf-${entityType}-${field.id}`;
            const value = values[field.id] ?? "";
            const set = (next: string) => setValues((current) => ({ ...current, [field.id]: next }));
            if (field.field_type === "select") {
              return <SelectField key={field.id} id={id} label={field.label} required={field.required} value={value} onChange={set} options={field.options.map((option) => ({ value: option, label: option }))} error={errors.fieldErrors[`f${field.id}`]} />;
            }
            if (field.field_type === "boolean") {
              return <SelectField key={field.id} id={id} label={field.label} required={field.required} value={value} onChange={set} options={[{ value: "yes", label: "Yes" }, { value: "no", label: "No" }]} error={errors.fieldErrors[`f${field.id}`]} />;
            }
            return <TextField key={field.id} id={id} label={field.label} required={field.required} type={field.field_type === "number" ? "number" : field.field_type === "date" ? "date" : "text"} value={value} onChange={set} error={errors.fieldErrors[`f${field.id}`]} />;
          })}
          {errors.formError ? <p className="field-error">{errors.formError}</p> : null}
          <div className="resource-actions">
            <button className="btn-pill btn-pill-green" type="submit" disabled={saving}>{saving ? "Saving…" : "Save"}</button>
            <button className="btn-pill btn-pill-green-soft" type="button" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <dl className="people-info">
          {shown.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </InfoCard>
  );
}
