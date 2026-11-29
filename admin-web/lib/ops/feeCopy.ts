/**
 * One explanation of how fees apply, used by the page, the empty table and the assign dialog.
 * On the school's server (since b18e11a) an active fee structure with a class is assigned to every
 * enrolled student of that class and session when it's created; "Assign to whole class" repeats
 * that for students admitted later. Individual assignment is for optional fees (like transport)
 * or a student outside the class. A concession lowers one student's amount for one structure.
 * The sample data applies class structures automatically too.
 */
export function feeAssignmentCopy(live: boolean) {
  return live
    ? {
        page: "An active class fee structure is assigned to every enrolled student of that class when it's added. Use \"Assign to whole class\" to include students admitted later, assign optional fees (like transport) to the students who take them, and record concessions to lower what a student owes.",
        section: "Fee assignments",
        button: "Assign to a student",
        classButton: "Assign to whole class",
        empty: "No fee assignments to show. Class fee structures are assigned to enrolled students when they're added; choose a structure and use \"Assign to whole class\" for students admitted since.",
        dialogTitle: "Assign a fee structure to a student",
        dialogDescription: "For optional fees such as transport, or a student who isn't in the structure's class. The student will owe this structure's installments, less any concession.",
      }
    : {
        page: "Students pay their class's fee structures automatically. Add extra fees (like transport) for individual students, and record discounts or exemptions.",
        section: "Extra fees for individual students",
        button: "Assign to a student",
        classButton: "",
        empty: "No individual assignments. Class fee structures already apply to every student in the class.",
        dialogTitle: "Assign fees to a student",
        dialogDescription: "For fees outside the student's class structure, like transport.",
      };
}

/** The toast after "Assign to whole class", from the server's counts. */
export function classAssignmentMessage(result: { eligible_students: number; created: number; already_assigned: number }): string {
  if (result.eligible_students === 0) return "No enrolled students in this class yet, so nothing was assigned.";
  const students = (n: number) => `${n} student${n === 1 ? "" : "s"}`;
  if (result.created === 0) return `All ${students(result.eligible_students)} in the class already have this fee structure.`;
  return `Assigned to ${students(result.created)}.${result.already_assigned ? ` ${students(result.already_assigned)} already had it.` : ""}`;
}
