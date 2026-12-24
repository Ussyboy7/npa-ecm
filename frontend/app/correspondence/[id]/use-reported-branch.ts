import { useCallback, useEffect, useState } from "react";
import type { ParallelBranch } from "@/lib/npa-structure";

interface ReportedBranch {
  recordId?: string;
  branch: ParallelBranch | null;
}

/**
 * The branch panel fetches its own endpoint, so it reports the viewer's
 * assignment to the page. Scope that report to the record that produced it:
 * navigating to another record must not keep the previous assignment, and a
 * refresh that reports nothing must clear it.
 */
export function useReportedBranch(recordId: string | undefined) {
  const [reported, setReported] = useState<ReportedBranch>({ branch: null });

  useEffect(() => {
    setReported({ recordId, branch: null });
  }, [recordId]);

  const report = useCallback(
    (branch: ParallelBranch | null) => setReported({ recordId, branch }),
    [recordId],
  );

  return {
    // Guard as well as reset: the first render after a record change must not
    // borrow the previous record's branch, even before the effect runs.
    branch: reported.recordId === recordId ? reported.branch : null,
    report,
  };
}
