"use client";

import { useEffect, useState } from "react";
import { Building2, User as UserIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ActingOfficerCombobox } from "@/components/acting/ActingOfficerCombobox";
import { OfficeCombobox } from "@/components/correspondence/OfficeCombobox";
import { ChoiceCombobox } from "@/components/shared/search-combobox";
import {
  sheetCaptionClass, sheetErrorClass, sheetFieldClass, sheetFooterButtonClass, sheetLabelClass,
} from "@/components/shared/sheet-chrome";
import { toast } from "@/components/ui/sonner";
import { logError } from "@/lib/client-logger";
import { cn } from "@/lib/utils";
import { listOfficeMembershipsForOffice } from "@/lib/office-memberships-client";
import { appointActing, getEligibleActingCandidates, type ActingCandidate, type ActingRequest } from "@/lib/api/acting-appointments";
import type { Office, OfficeMembership } from "@/lib/organization-types";
import type { User } from "@/lib/npa-structure";
import { getSelectableOffices } from "@/lib/office-choice-utils";

export type ActingMode = "self-service" | "admin";

/** Sentinel for appointing acting for an office that has no seated principal. */
const VACANT_PRINCIPAL = "__vacant__";

interface ActingAppointmentDialogProps {
  mode: ActingMode;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  currentUser: User;
  offices: Office[];
  principalOffices: OfficeMembership[];
  initialRequest?: ActingRequest | null;
  onCompleted: () => void | Promise<void>;
}

type TouchedField = "actingUser" | "reason";

const UNTOUCHED: Record<TouchedField, boolean> = {
  actingUser: false,
  reason: false,
};

const requiredMark = <span className="text-destructive">*</span>;

function toISODateTime(value: string, endOfDay: boolean): string | undefined {
  if (!value) return undefined;
  return new Date(`${value}${endOfDay ? "T23:59:59" : "T00:00:00"}`).toISOString();
}

export function ActingAppointmentDialog({
  mode, open, onOpenChange, currentUser, offices, principalOffices,
  initialRequest, onCompleted,
}: ActingAppointmentDialogProps) {
  const isAdmin = mode === "admin";
  const [officeId, setOfficeId] = useState("");
  const [principalId, setPrincipalId] = useState("");
  const [actingUserId, setActingUserId] = useState("");
  const [startsAt, setStartsAt] = useState("");
  const [endsAt, setEndsAt] = useState("");
  const [reason, setReason] = useState("");
  const [candidates, setCandidates] = useState<ActingCandidate[]>([]);
  const [seatOptions, setSeatOptions] = useState<{ id: string; name: string }[]>([]);
  const [seatOfficeId, setSeatOfficeId] = useState<string | null>(null);
  const [candidatesLoading, setCandidatesLoading] = useState(false);
  const [candidatesFailed, setCandidatesFailed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [touched, setTouched] = useState(UNTOUCHED);

  const touch = (field: TouchedField) => {
    setTouched((current) => (current[field] ? current : { ...current, [field]: true }));
  };

  const reset = () => {
    setOfficeId(""); setPrincipalId(""); setActingUserId("");
    setStartsAt(""); setEndsAt(""); setReason(""); setCandidates([]);
    setCandidatesFailed(false);
    setSeatOptions([]); setSeatOfficeId(null); setTouched(UNTOUCHED);
  };
  const close = () => {
    onOpenChange(false);
    reset();
  };

  useEffect(() => {
    if (!open || !initialRequest) return;
    setOfficeId(initialRequest.office);
    setPrincipalId(initialRequest.principal);
    setActingUserId(initialRequest.suggestedActingUser || "");
    setReason(initialRequest.reason);
  }, [initialRequest, open]);

  // The seat choice is settled together with the office's memberships: its
  // seated principals, or the vacancy when nobody holds the office. Keeping
  // both in one load avoids briefly offering a vacancy while memberships are
  // still arriving.
  useEffect(() => {
    if (!isAdmin || !officeId) {
      setSeatOptions([]);
      setSeatOfficeId(null);
      return;
    }
    let ignore = false;
    void listOfficeMembershipsForOffice(officeId).then((memberships) => {
      if (ignore) return;
      const principals = memberships.filter((membership) =>
        String(membership.officeId) === officeId &&
        membership.isActive &&
        membership.assignmentRole === "principal",
      );
      const options = principals.length
        ? principals.map((membership) => ({
            id: String(membership.userId),
            name: membership.userName || membership.userUsername || String(membership.userId),
          }))
        : [{ id: VACANT_PRINCIPAL, name: "Office vacant (no seated principal)" }];
      setSeatOptions(options);
      setSeatOfficeId(officeId);
      setPrincipalId((current) => current || options[0].id);
    }).catch((error: unknown) => {
      logError("Failed to load office memberships for acting appointment", error);
      if (!ignore) {
        setSeatOptions([]);
        setSeatOfficeId(officeId);
      }
    });
    return () => { ignore = true; };
  }, [isAdmin, officeId]);

  useEffect(() => {
    if (!open || !officeId || (isAdmin && !principalId)) {
      setCandidates([]);
      setCandidatesLoading(false);
      setCandidatesFailed(false);
      return;
    }
    const principal = isAdmin && principalId !== VACANT_PRINCIPAL ? principalId : undefined;
    let ignore = false;
    setCandidatesLoading(true);
    setCandidatesFailed(false);
    void getEligibleActingCandidates({ office: officeId, principal }).then((eligible) => {
      if (!ignore) setCandidates(eligible);
    }).catch((error: unknown) => {
      logError("Failed to load eligible acting candidates", error);
      if (!ignore) {
        setCandidates([]);
        setCandidatesFailed(true);
      }
    }).finally(() => {
      if (!ignore) setCandidatesLoading(false);
    });
    return () => { ignore = true; };
  }, [isAdmin, officeId, open, principalId]);

  const vacantSeat = isAdmin && principalId === VACANT_PRINCIPAL;
  const seatPending = isAdmin && Boolean(officeId) && seatOfficeId !== officeId;
  const seatsUnavailable = isAdmin && !seatPending && Boolean(officeId) && seatOptions.length === 0;
  const seatReady = !isAdmin || (!seatPending && !seatsUnavailable && Boolean(principalId));
  const dateRangeInvalid = !isAdmin && Boolean(startsAt && endsAt && startsAt > endsAt);
  const formValid =
    Boolean(officeId) &&
    seatReady &&
    !candidatesFailed &&
    Boolean(actingUserId) &&
    reason.trim().length > 0 &&
    !dateRangeInvalid;

  const submit = async () => {
    if (!formValid) return;
    setSubmitting(true);
    try {
      await appointActing({
        office: officeId,
        principal: isAdmin ? (vacantSeat ? undefined : principalId || undefined) : currentUser.id,
        ...(vacantSeat ? { vacant: true } : {}),
        actingUser: actingUserId,
        startsAt: isAdmin ? undefined : toISODateTime(startsAt, false),
        endsAt: toISODateTime(endsAt, true),
        reason: reason.trim(),
      });
      toast({ title: isAdmin ? "Acting appointment created" : "Acting officer appointed" });
      close();
      await onCompleted();
    } catch (error) {
      logError("Acting appointment failed", error);
      toast({ title: "Could not appoint acting officer", description: error instanceof Error ? error.message : undefined, variant: "destructive" });
    } finally {
      setSubmitting(false);
    }
  };

  const today = new Date().toISOString().slice(0, 10);
  const availableOffices = getSelectableOffices(offices, {
    allowedOfficeIds: isAdmin
      ? undefined
      : new Set(principalOffices.filter((membership) => membership.isActive).map((membership) => String(membership.officeId))),
    selectedOfficeId: officeId,
  }).map((office) => ({ id: String(office.id), name: office.name, officeType: office.officeType }));

  return (
    <Dialog open={open} onOpenChange={(value) => { if (value) onOpenChange(true); else close(); }}>
      <DialogContent size="sm" height="fill" density="flush" className="overflow-hidden">
        <DialogHeader className="shrink-0 space-y-1 border-b border-border/60 px-5 pb-3.5 pr-12 pt-4">
          <DialogTitle className="text-[15px]">{isAdmin ? "Appoint acting officer" : "Appoint acting for your seat"}</DialogTitle>
          <DialogDescription>
            {isAdmin
              ? "Choose an office and its absent principal. A vacant seat can be covered the same way."
              : "Choose who holds your seat and for how long. Candidates come from your hierarchy."}
          </DialogDescription>
        </DialogHeader>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <div className="space-y-2">
            <Label className={sheetLabelClass}>{isAdmin ? "Office" : "Your office"} {requiredMark}</Label>
            <OfficeCombobox
              offices={availableOffices}
              value={officeId}
              onSelect={(value) => { setOfficeId(value); setPrincipalId(""); setActingUserId(""); }}
              placeholder="Select office"
              ariaLabel={isAdmin ? "Office" : "Your office"}
              className={sheetFieldClass}
            />
          </div>

          {isAdmin ? (
            <div className="space-y-2">
              <Label className={sheetLabelClass}>Seat {requiredMark}</Label>
              {seatPending ? (
                <p className={sheetCaptionClass}>Checking the seat…</p>
              ) : seatsUnavailable ? (
                <p className={sheetErrorClass} role="alert">
                  Couldn&apos;t load this office&apos;s seat. Select the office again to retry.
                </p>
              ) : vacantSeat ? (
                <div className="flex items-center gap-2.5 rounded-xl bg-muted/40 px-3 py-2">
                  <Building2 className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-[13px] font-medium leading-snug text-foreground">Office vacant</p>
                    <p className="text-[11px] leading-snug text-muted-foreground">
                      No seated principal — this appointment holds the seat.
                    </p>
                  </div>
                </div>
              ) : (
                <ChoiceCombobox
                  options={seatOptions.map((seat) => ({ id: seat.id, name: seat.name, keywords: [seat.name] }))}
                  value={principalId}
                  onSelect={setPrincipalId}
                  placeholder="Select principal"
                  searchPlaceholder="Search principals..."
                  emptyMessage="No seated principal found"
                  icon={<UserIcon className="h-4 w-4" />}
                  ariaLabel="Seat"
                  className={sheetFieldClass}
                  disabled={!officeId}
                />
              )}
              {!seatPending && !seatsUnavailable && !vacantSeat ? (
                <p className={sheetCaptionClass}>The absent principal whose seat the acting officer covers.</p>
              ) : null}
            </div>
          ) : null}

          <div className="space-y-2">
            <Label className={sheetLabelClass}>Acting officer {requiredMark}</Label>
            <ActingOfficerCombobox
              candidates={candidates}
              value={actingUserId}
              onSelect={setActingUserId}
              onOpenChange={(next) => { if (!next) touch("actingUser"); }}
              placeholder={candidatesLoading ? "Loading colleagues…" : "Select colleague"}
              ariaLabel="Acting officer"
              ariaInvalid={touched.actingUser && !actingUserId}
              className={sheetFieldClass}
              disabled={!officeId || seatPending || candidatesLoading || candidatesFailed}
            />
            {officeId && !candidatesLoading && candidatesFailed ? (
              <p className={sheetErrorClass} role="alert">
                Couldn&apos;t load eligible officers. Select the office again to retry.
              </p>
            ) : officeId && !candidatesLoading && candidates.length === 0 ? (
              <p className={sheetCaptionClass}>No eligible officers found in this office hierarchy.</p>
            ) : touched.actingUser && !actingUserId ? (
              <p className={sheetErrorClass} role="alert">Choose an acting officer.</p>
            ) : null}
          </div>

          {isAdmin ? (
            <div className="space-y-2">
              <Label htmlFor="acting-admin-ends" className={sheetLabelClass}>
                Ends on <span className="font-normal text-muted-foreground">(optional)</span>
              </Label>
              <Input id="acting-admin-ends" type="date" value={endsAt} onChange={(event) => setEndsAt(event.target.value)} className={sheetFieldClass} />
            </div>
          ) : (
            <div className="space-y-2">
              <Label className={sheetLabelClass}>Period</Label>
              <div className="grid grid-cols-2 gap-2.5">
                <div className="space-y-1.5">
                  <Label htmlFor="acting-starts" className="text-[11px] text-muted-foreground">Starts</Label>
                  <Input id="acting-starts" type="date" value={startsAt} min={today} onChange={(event) => setStartsAt(event.target.value)} aria-invalid={dateRangeInvalid || undefined} className={sheetFieldClass} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="acting-ends" className="text-[11px] text-muted-foreground">Ends</Label>
                  <Input id="acting-ends" type="date" value={endsAt} min={startsAt || today} onChange={(event) => setEndsAt(event.target.value)} aria-invalid={dateRangeInvalid || undefined} className={sheetFieldClass} />
                </div>
              </div>
              {dateRangeInvalid ? (
                <p className={sheetErrorClass} role="alert">End date must be on or after the start date.</p>
              ) : null}
              <p className={sheetCaptionClass}>Starts now if left empty; no end date means open-ended.</p>
            </div>
          )}

          <div className="space-y-2">
            <Label htmlFor="acting-reason" className={sheetLabelClass}>Reason {requiredMark}</Label>
            <Textarea
              id="acting-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              onBlur={() => touch("reason")}
              placeholder="Leave, assignment, emergency…"
              rows={3}
              aria-required="true"
              aria-invalid={(touched.reason && !reason.trim()) || undefined}
              className="min-h-[72px] resize-none rounded-xl text-[13px]"
            />
            {touched.reason && !reason.trim() ? (
              <p className={sheetErrorClass} role="alert">Add a reason for the appointment.</p>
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
            {submitting ? "Appointing…" : "Appoint"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
