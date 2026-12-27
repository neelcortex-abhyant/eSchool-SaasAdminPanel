import { describe, expect, it } from "vitest";
import { idCardTextWarnings } from "@/lib/extras/idCards";
import { problems } from "@/lib/extras/form";
import { EXTRA_PAGES } from "@/lib/extras/pages";
import type { ResourceConfig } from "@/lib/extras/types";
import { shownValue, toCustomFields } from "@/components/people/CustomFields";

describe("ID card text warnings", () => {
  it("flags fixed text that looks like one person's details (seen in the QA screenshot)", () => {
    const warnings = idCardTextWarnings("student", "front", "DIVYA KUMAR\nCLASS NO. 12");
    expect(warnings.join(" ")).toMatch(/prints the same on every card/);
  });
  it("flags placeholders the front already prints", () => {
    expect(idCardTextWarnings("student", "front", "Name: {name}").join(" ")).toMatch(/\{name\} is already printed/);
    expect(idCardTextWarnings("student", "back", "Ward of {guardian}")).toEqual([]);
  });
  it("asks for a label on a bare number on the back", () => {
    expect(idCardTextWarnings("student", "back", "384938483").join(" ")).toMatch(/Emergency: 384938483/);
    expect(idCardTextWarnings("student", "back", "Emergency: 384938483")).toEqual([]);
  });
  it("is quiet for ordinary text", () => {
    expect(idCardTextWarnings("staff", "front", "Valid for {session}")).toEqual([]);
    expect(idCardTextWarnings("staff", "front", "")).toEqual([]);
  });
});

describe("settings form validation", () => {
  const fields = (slug: string) => (EXTRA_PAGES[slug] as ResourceConfig).fields;
  it("refuses a field key with spaces or capitals", () => {
    const values = { entity_type: "student", label: "Blood group", field_key: "Blood Group", field_type: "text", options: "", sort_order: "0", required: "0" };
    expect(problems(fields("additional-user-fields"), values, false).field_key).toMatch(/lowercase/);
    expect(problems(fields("additional-user-fields"), { ...values, field_key: "blood_group" }, false).field_key).toBeUndefined();
  });
  it("refuses a bad template key and negative leave days", () => {
    expect(problems(fields("email-template"), { key: "fee reminder", subject: "Fees", locale: "en", body_text: "", body_html: "" }, false).key).toBeTruthy();
    expect(problems(fields("leave-settings"), { name: "Casual", code: "CL", days_per_year: "-1", applies_to: "staff", is_paid: "1", is_active: "1", description: "" }, false).days_per_year).toMatch(/0 or more/);
  });
});

describe("custom field values", () => {
  it("reads the server's fields and shows yes/no and empty values", () => {
    const fields = toCustomFields({
      items: [
        { field_key: "blood_group", label: "Blood group", field_type: "select", required: 1, options: ["A+", "O+"], value: "O+" },
        { field_key: "bus", label: "Uses bus", field_type: "boolean", required: 0, options: null, value: "1" },
        { field_key: "note", label: "Note", field_type: "text", required: 0, value: null },
      ],
    });
    expect(fields.map((field) => [field.key, field.type, field.required])).toEqual([["blood_group", "select", true], ["bus", "boolean", false], ["note", "text", false]]);
    expect(fields[0].choices).toEqual(["A+", "O+"]);
    expect(fields.map(shownValue)).toEqual(["O+", "Yes", null]);
  });
});
