"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "@/components/ui/sonner";
import { AlertTriangle, Bell, CheckCircle2, GitBranch, Loader2, RefreshCw, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  fetchParallelBranches,
  forceCompleteParallelBranch,
  remindParallelBranch,
} from "@/lib/correspondence-parallel";
import type { ParallelBranch } from "@/lib/npa-structure";
import { formatRoutingDateTime } from '@/lib/datetime';

const STATUS_LABELS: Record<ParallelBranch["status"], string> = {
  pending: "Pending",
  overdue: "Overdue",
  completed: "Completed",
  force_completed: "Force completed",
};

const OUTCOME_LABELS: Record<"respond" | "treat" | "onward", string> = {
  respond: "Respond",
  treat: "Treat document",
  onward: "Minute onward",
};

const statusBadgeVariant = (status: ParallelBranch["status"]) => {
  if (status === "completed" || status === "force_completed") return "default";
  if (status === "overdue") return "destructive";
  return "secondary";
};

function useParallelBranches(correspondenceId: string) {
  const [branches, setBranches] = useState<ParallelBranch[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const branchData = await fetchParallelBranches(correspondenceId);
      setBranches(branchData);
      setLoadError(false);
    } catch {
      // Keep whatever is on screen; a failed refresh must not read as "no assignments".
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  }, [correspondenceId]);

  useEffect(() => {
    void load();
  }, [load]);

  return { branches, loading, loadError, load };
}

const branchSummary = (branches: ParallelBranch[]) => {
  const total = branches.length;
  const complete = branches.filter(
    (branch) => branch.status === "completed" || branch.status === "force_completed",
  ).length;
  const overdue = branches.filter((branch) => branch.status === "overdue").length;
  return { total, complete, overdue, progress: total > 0 ? Math.round((complete / total) * 100) : 0 };
};

interface ParallelRoutingSummaryProps {
  correspondenceId: string;
  /** Switches to the tab that holds the full tracker. */
  onViewAssignments?: () => void;
  /** Reports the branch addressed to this viewer, so their turn can include it. */
  onAssignmentChange?: (branch: ParallelBranch | null) => void;
}

/**
 * The Action tab's state line: a muted strip, never a card. A branch recipient
 * gets their own assignment; anyone who supervises gets the progress line and a
 * link to the full tracker in Info.
 */
export function ParallelRoutingSummary({
  correspondenceId,
  onViewAssignments,
  onAssignmentChange,
}: ParallelRoutingSummaryProps) {
  // Loading stays quiet: the strip appears with data instead of flashing.
  const { branches } = useParallelBranches(correspondenceId);

  const canManage = branches.some((branch) => branch.canManage);
  // Only an open branch is the viewer's turn; a closed one stays in the Info
  // tracker but must not keep the Action tab unlocked after a refresh.
  const assignedBranch = canManage
    ? null
    : branches.find((branch) => branch.status === "pending" || branch.status === "overdue") ?? null;

  useEffect(() => {
    onAssignmentChange?.(assignedBranch);
  }, [assignedBranch, onAssignmentChange]);

  if (branches.length === 0) return null;

  if (!canManage) {
    if (!assignedBranch) return null;
    const branch = assignedBranch;
    return (
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 rounded-xl bg-muted/30 px-3 py-2 text-[13px] leading-snug">
        <span className="font-medium">Routed to your office</span>
        <span className="text-muted-foreground" aria-hidden="true">·</span>
        <span className="text-muted-foreground">Expects: {OUTCOME_LABELS[branch.expectedOutcome]}</span>
        {branch.deadline ? (
          <>
            <span className="text-muted-foreground" aria-hidden="true">·</span>
            <span className="whitespace-nowrap text-muted-foreground">
              Due {formatRoutingDateTime(branch.deadline)}
            </span>
          </>
        ) : null}
      </div>
    );
  }

  const summary = branchSummary(branches);
  return (
    <div className="flex items-center justify-between gap-2 rounded-xl bg-muted/30 px-3 py-2 text-[13px] leading-snug">
      <span className="min-w-0 truncate">
        <span className="font-medium">Assigned separately</span>
        <span className="text-muted-foreground">
          {" · "}
          {summary.complete} of {summary.total} handled
          {summary.overdue > 0 ? ` · ${summary.overdue} overdue` : ""}
        </span>
      </span>
      {onViewAssignments ? (
        <Button
          variant="ghost"
          size="sm"
          className="h-7 shrink-0 px-2 text-[12px] text-muted-foreground"
          onClick={onViewAssignments}
        >
          View
        </Button>
      ) : null}
    </div>
  );
}

interface ParallelRoutingStatusPanelProps {
  correspondenceId: string;
  onRefresh?: () => Promise<unknown> | void;
  /** Hide reminder/force-complete controls for archived records. */
  readOnly?: boolean;
}

export function ParallelRoutingStatusPanel({
  correspondenceId,
  onRefresh,
  readOnly = false,
}: ParallelRoutingStatusPanelProps) {
  const [busyBranchId, setBusyBranchId] = useState<string | null>(null);
  const [forceTarget, setForceTarget] = useState<ParallelBranch | null>(null);

  const { branches, loading, loadError, load } = useParallelBranches(correspondenceId);

  const summary = useMemo(() => branchSummary(branches), [branches]);

  const refreshAfterAction = async () => {
    await load();
    await onRefresh?.();
  };

  const handleRemind = async (branch: ParallelBranch) => {
    setBusyBranchId(branch.minuteId);
    try {
      await remindParallelBranch(correspondenceId, { minute_id: branch.minuteId });
      toast.success(`Reminder sent to ${branch.targetLabel}`);
      await refreshAfterAction();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to send branch reminder");
    } finally {
      setBusyBranchId(null);
    }
  };

  const handleForceComplete = async (branch: ParallelBranch) => {
    setBusyBranchId(branch.minuteId);
    try {
      await forceCompleteParallelBranch(correspondenceId, { minute_id: branch.minuteId });
      toast.success(`${branch.targetLabel} marked complete`);
      await refreshAfterAction();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to force-complete branch");
    } finally {
      setBusyBranchId(null);
    }
  };

  if (loading && branches.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border/60 py-4 px-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        Loading assignment status...
      </div>
    );
  }

  if (loadError && branches.length === 0) {
    return (
      <div className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3">
        <p className="flex items-center gap-2 text-sm font-medium text-foreground">
          <AlertTriangle className="h-4 w-4 flex-shrink-0 text-destructive" />
          Couldn&apos;t load assignment status
        </p>
        <p className="mt-1 text-xs text-muted-foreground">
          This record is routed in parallel, so assignments may still be open. Retry to see who still needs to act.
        </p>
        {/* Clicking Retry switches the panel to the loading state above, so this
            button never has to render its own busy state. */}
        <Button
          variant="outline"
          size="sm"
          className="mt-2 h-8 gap-1.5 px-2 text-xs"
          onClick={() => void load()}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </Button>
      </div>
    );
  }

  if (branches.length === 0) return null;

  // The API returns every branch to the owner/supervising seat and Super Admin,
  // and only the viewer's own branch to a branch recipient.
  const canManage = branches.some((branch) => branch.canManage);

  return (
    <>
    <section
      role="region"
      aria-labelledby="parallel-routing-heading"
      className="min-w-0 rounded-xl border border-border/60 bg-background"
    >
      <div className="border-b border-border/60 px-3 py-2">
        <h4 id="parallel-routing-heading" className="flex items-center gap-1.5 text-[13px] font-semibold tracking-tight">
          <GitBranch className="h-3.5 w-3.5 flex-shrink-0 text-muted-foreground" />
          {canManage ? "Assigned separately" : "Your assignment"}
        </h4>
      </div>
      <div className="min-w-0 px-3 py-2">
        {loadError && (
          <div className="mb-3 flex items-start gap-2 rounded-lg bg-destructive/5 px-2.5 py-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0 text-destructive" />
            <p className="min-w-0 flex-1 text-xs text-muted-foreground">
              Couldn&apos;t refresh assignment status. Showing the last loaded values.
            </p>
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs"
              onClick={() => void load()}
              disabled={loading}
            >
              {loading ? "Retrying..." : "Retry"}
            </Button>
          </div>
        )}
        {canManage && (
          <div className="mb-1 space-y-2">
            <div className="flex items-center justify-between gap-2 text-[12px]">
              <span className="font-medium">
                {summary.complete} of {summary.total} assignments handled
              </span>
              {summary.overdue > 0 && (
                <Badge variant="destructive" className="gap-1">
                  <AlertTriangle className="h-3 w-3" />
                  {summary.overdue} overdue
                </Badge>
              )}
            </div>
            <Progress value={summary.progress} className="h-1 bg-muted" />
          </div>
        )}

        <ul className="divide-y divide-border/60" aria-label={canManage ? "Parallel assignments" : "Your assignment"}>
          {branches.map((branch) => {
            const isBusy = busyBranchId === branch.minuteId;
            const isClosed = branch.status === "completed" || branch.status === "force_completed";
            return (
              <li key={branch.minuteId} className="min-w-0 py-1.5 first:pt-1 last:pb-1">
                <div className="flex min-w-0 items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    {isClosed ? (
                      <CheckCircle2 className="h-3.5 w-3.5 flex-shrink-0 text-success" />
                    ) : branch.status === "overdue" ? (
                      <AlertTriangle className="h-3.5 w-3.5 flex-shrink-0 text-destructive" />
                    ) : (
                      <GitBranch className="h-3.5 w-3.5 flex-shrink-0 text-muted-foreground" />
                    )}
                    <p className="min-w-0 break-words text-[12px] font-medium leading-snug">{branch.targetLabel}</p>
                  </div>
                  <Badge variant={statusBadgeVariant(branch.status)} className="h-4 shrink-0 px-1.5 text-[10px] font-medium">
                    {STATUS_LABELS[branch.status]}
                  </Badge>
                </div>
                <div className="mt-0.5 flex min-w-0 flex-nowrap items-center gap-1 pl-[22px]">
                  <div className="flex min-w-0 flex-1 flex-nowrap items-center gap-x-2 overflow-hidden text-[11px] leading-snug text-muted-foreground">
                    <span className="shrink-0 whitespace-nowrap">
                      {branch.completedOutcome
                        ? `Completed: ${OUTCOME_LABELS[branch.completedOutcome]}`
                        : isClosed
                          ? "Closed without a recorded action"
                          : `Expects: ${OUTCOME_LABELS[branch.expectedOutcome]}`}
                    </span>
                    {branch.deadline && (
                      <span className="shrink-0 whitespace-nowrap">Due {formatRoutingDateTime(branch.deadline)}</span>
                    )}
                  </div>

                  {!isClosed && !readOnly && branch.canManage && (
                    <div className="flex shrink-0 items-center gap-0.5">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7 w-7 min-w-7 shrink-0 p-0 text-muted-foreground hover:text-foreground"
                      aria-label={`Remind ${branch.targetLabel}`}
                      title={`Remind ${branch.targetLabel}`}
                      onClick={() => void handleRemind(branch)}
                      disabled={isBusy}
                    >
                      {isBusy ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Bell className="h-3.5 w-3.5" />
                      )}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7 w-7 min-w-7 shrink-0 p-0 text-destructive hover:bg-destructive/5 hover:text-destructive"
                      aria-label={`Force complete ${branch.targetLabel}`}
                      title={`Force complete ${branch.targetLabel}`}
                      onClick={() => setForceTarget(branch)}
                      disabled={isBusy}
                    >
                      {isBusy ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <ShieldCheck className="h-3.5 w-3.5" />
                      )}
                    </Button>
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </section>

    <ConfirmDialog
      open={forceTarget !== null}
      onOpenChange={(next) => {
        if (!next) setForceTarget(null);
      }}
      title="Force complete this assignment?"
      description={
        forceTarget
          ? `This marks ${forceTarget.targetLabel}'s assignment complete without a response. This cannot be undone.`
          : "This marks the assignment complete without a response. This cannot be undone."
      }
      confirmLabel="Force complete"
      tone="destructive"
      onConfirm={() => {
        const branch = forceTarget;
        if (branch) void handleForceComplete(branch);
      }}
    />
    </>
  );
}
