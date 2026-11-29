import type { Metadata } from "next";
import PortalLogin from "@/components/portal/PortalLogin";

export const metadata: Metadata = { title: "Student & parent sign in — InstituteEra" };

export default function StudentLoginPage() {
  return <PortalLogin />;
}
