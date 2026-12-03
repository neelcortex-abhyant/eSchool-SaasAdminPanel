"use client";

import { useParams } from "next/navigation";
import { MoreSection } from "@/components/portal/sections";

export default function Page() {
  const params = useParams<{ slug: string }>();
  return <MoreSection slug={params.slug} />;
}
