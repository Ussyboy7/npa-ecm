"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { APP_ROUTES } from "@/lib/app-routes";

/** Archived correspondence lives in the registry records list; keep /archives as an entry point. */
export default function ArchivesRedirectPage() {
  const router = useRouter();

  useEffect(() => {
    const query = window.location.search;
    router.replace(`${APP_ROUTES.records}${query}${window.location.hash}`);
  }, [router]);

  return null;
}
