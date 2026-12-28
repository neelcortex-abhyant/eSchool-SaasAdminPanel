"use client";

import { useRouter } from "next/navigation";
import { uploadFiles } from "@/components/people/Files";
import { PeoplePage, flashMessage } from "@/components/people/PeoplePage";
import { saveCustomFieldValues } from "@/components/people/CustomFields";
import { StudentForm } from "@/components/people/StudentForm";
import { peopleService, type StudentCreateInput } from "@/lib/people";
import { IconUsers } from "@/lib/icons";
import { STUDENT_LOGIN_BY_ADMISSION_NO, useSchoolCode } from "@/components/school/appSignIn";

const service = peopleService("students");

export default function AdmitStudentPage() {
  const router = useRouter();
  const schoolCode = useSchoolCode();
  return (
    <PeoplePage
      module="students"
      title="Admit student"
      description="Fill in each section. Fields marked * are required."
      icon={<IconUsers width={18} height={18} />}
      back={{ href: "/school/students", label: "Students" }}
    >
      <StudentForm
        student={null}
        cancelHref="/school/students"
        onSave={async ({ input, photo, documents, customValues }) => {
          const student = await service.createStudent(input as StudentCreateInput);
          await saveCustomFieldValues("student", student.id, customValues).catch(() => undefined);
          const failures = await uploadFiles(service, "students", student.id, photo, documents);
          if (failures.length) {
            flashMessage(`${student.name} was admitted (${student.admission_no}), but some files didn't upload. ${failures.join(" ")} Upload them again from Edit.`, "error");
          } else {
            flashMessage(
              `${student.name} was admitted with admission number ${student.admission_no}.` +
                (schoolCode ? ` App sign-in: school code ${schoolCode}${STUDENT_LOGIN_BY_ADMISSION_NO ? ` and admission number ${student.admission_no}` : ""}; set a password under Students → Reset password.` : ""),
            );
          }
          router.push(`/school/students/${student.id}`);
        }}
      />
    </PeoplePage>
  );
}
