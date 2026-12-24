"use client";

import { useEffect, useState } from "react";
import { User as UserIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { OfficeCombobox } from "@/components/correspondence/OfficeCombobox";
import { ChoiceCombobox } from "@/components/shared/search-combobox";
import {
  sheetCaptionClass, sheetErrorClass, sheetFieldClass, sheetFooterButtonClass, sheetLabelClass,
} from "@/components/shared/sheet-chrome";
import { toast } from "@/components/ui/sonner";
import { logError } from "@/lib/client-logger";
import { cn } from "@/lib/utils";
import { createActingRequest, getEligibleActingCandidates, type ActingCandidate } from "@/lib/api/acting-appointments";
import type { Office, OfficeMembership } from "@/lib/organization-types";
import { getSelectableOffices } from "@/lib/office-choice-utils";

const requiredMark = <span className="text-destructive">*</span>;

interface ActingRequestDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Offices the signed-in user actively belongs to; scoping is decided by the caller. */
  memberOffices: OfficeMembership[];
  offices: Office[];
  onCompleted: () => void | Promise<void>;
}

export function ActingRequestDialog({ open, onOpenChange, memberOffices, offices, onCompleted }: ActingRequestDialogProps) {
  const [officeId, setOfficeId] = useState("");
  const [suggestedId, setSuggestedId] = useState("");
  const [reason, setReason] = useState("");
  const [candidates, setCandidates] = useState<ActingCandidate[]>([]);
  const [candidateLoading, setCandidateLoading] = useState(false);
  const [candidatesFailed, setCandidatesFailed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [reasonTouched, setReasonTouched] = useState(false);

  const reset = () => {
    setOfficeId(""); setSuggestedId(""); setReason(""); setCandidates([]);
    setCandidatesFailed(false); setReasonTouched(false);
  };
  const close = () => {
    onOpenChange(false);
    reset();
  };

  useEffect(() => {
    if (!open || !officeId) {
      setCandidates([]);
      setCandidatesFailed(false);
      setCandidateLoading(false);
      return;
    }
    let ignore = false;
    setCandidateLoading(true);
    setCandidatesFailed(false);
    void getEligibleActingCandidates({ office: officeId }).then((eligible) => {
      if (!ignore) setCandidates(eligible);
    }).catch((error: unknown) => {
      logError("Failed to load acting request candidates", error);
      if (!ignore) {
        setCandidates([]);
        setCandidatesFailed(true);
      }
    }).finally(() => {
      if (!ignore) setCandidateLoading(false);
    });
    return () => { ignore = true; };
  }, [officeId, open]);

  const formValid = Boolean(officeId) && reason.trim().length > 0;

  const submit = async () => {
    if (!formValid) return;
    setSubmitting(true);
    try {
      await createActingRequest({ office: officeId, suggestedActingUser: suggestedId || undefined, reason: reason.trim() });
      toast({ title: "Request sent to Super Admin" });
      close();
      await onCompleted();
    } catch (error) {
      logError("Acting request failed", error);
      toast({ title: "Could not submit acting request", description: error instanceof Error ? error.message : undefined, variant: "destructive" });
    } finally { setSubmitting(false); }
  };

  const availableOffices = getSelectableOffices(offices, {
    allowedOfficeIds: new Set(memberOffices.filter((membership) => membership.isActive).map((membership) => String(membership.officeId))),
    selectedOfficeId: officeId,
  }).map((office) => ({ id: String(office.id), name: office.name, officeType: office.officeType }));

  return (
    <Dialog open={open} onOpenChange={(value) => { if (value) onOpenChange(true); else close(); }}>
      <DialogContent size="sm" height="fill" density="flush" className="overflow-hidden">
        <DialogHeader className="shrink-0 space-y-1 border-b border-border/60 px-5 pb-3.5 pr-12 pt-4">
          <DialogTitle className="text-[15px]">Request acting appointment</DialogTitle>
          <DialogDescription>
            Use this when the seat holder is unreachable. Super Admin reviews the request and appoints.
          </DialogDescription>
        </DialogHeader>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <div className="space-y-2">
            <Label className={sheetLabelClass}>Office {requiredMark}</Label>
            <OfficeCombobox
              offices={availableOffices}
              value={officeId}
              onSelect={(value) => { setOfficeId(value); setSuggestedId(""); }}
              placeholder="Select office"
              ariaLabel="Office"
              className={sheetFieldClass}
            />
          </div>

          <div className="space-y-2">
            <Label className={sheetLabelClass}>
              Suggested acting officer <span className="font-normal text-muted-foreground">(optional)</span>
            </Label>
            <ChoiceCombobox
              options={[
                { id: "none", name: "No suggestion", keywords: ["none", "no suggestion"] },
                ...candidates.map((candidate) => ({
                  id: candidate.id,
                  name: candidate.name,
                  meta: [candidate.gradeLevel, candidate.officeName].filter(Boolean).join(" · ") || undefined,
                  keywords: [candidate.name, candidate.username ?? "", candidate.officeName ?? ""],
                })),
              ]}
              value={suggestedId || "none"}
              onSelect={(value) => setSuggestedId(value === "none" ? "" : value)}
              placeholder={candidateLoading ? "Loading colleagues…" : "Optional suggestion"}
              searchPlaceholder="Search colleagues..."
              emptyMessage="No eligible officers found"
              icon={<UserIcon className="h-4 w-4" />}
              ariaLabel="Suggested acting officer"
              className={sheetFieldClass}
              disabled={!officeId || candidateLoading || candidatesFailed}
            />
            {officeId && !candidateLoading && candidatesFailed ? (
              <p className={sheetErrorClass} role="alert">
                Couldn&apos;t load eligible officers. Select the office again to retry.
              </p>
            ) : (
              <p className={sheetCaptionClass}>Super Admin can appoint someone else.</p>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="acting-request-reason" className={sheetLabelClass}>Reason {requiredMark}</Label>
            <Textarea
              id="acting-request-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              onBlur={() => setReasonTouched(true)}
              placeholder="Seat holder unreachable, leave without handover, backlog…"
              rows={3}
              aria-required="true"
              aria-invalid={(reasonTouched && !reason.trim()) || undefined}
              className="min-h-[72px] resize-none rounded-xl text-[13px]"
            />
            {reasonTouched && !reason.trim() ? (
              <p className={sheetErrorClass} role="alert">Add a reason for the request.</p>
            ) : null}
          </div>
        </div>

        <DialogFooter className="shrink-0 border-t border-border/60 bg-background/70 px-5 py-3 backdrop-blur-xl">
          <Button variant="ghost" className={cn(sheetFooterButtonClass, "px-3 text-[13px] text-muted-foreground")} onClick={close}>
            Cancel
          </Button>
          <Button
            className={cn(sheetFooterButtonClass, "rounded-full px-4 text-[13px]")}
            onClick={() => void submit()}
            disabled={submitting || !formValid}
          >
            {submitting ? "Sending…" : "Send to Super Admin"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
