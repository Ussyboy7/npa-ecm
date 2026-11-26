"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "@/components/ui/sonner";
import { logError } from "@/lib/client-logger";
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

function toISODateTime(value: string, endOfDay: boolean): string | undefined {
  if (!value) return undefined;
  try {
    return new Date(`${value}${endOfDay ? "T23:59:59" : "T00:00:00"}`).toISOString();
  } catch {
    return undefined;
  }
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
  const [candidatesLoading, setCandidatesLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const reset = () => {
    setOfficeId(""); setPrincipalId(""); setActingUserId("");
    setStartsAt(""); setEndsAt(""); setReason(""); setCandidates([]);
    setSeatOptions([]);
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
      return;
    }
    let ignore = false;
    setSeatOptions([]);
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
      setPrincipalId((current) => current || options[0].id);
    }).catch((error: unknown) => {
      logError("Failed to load office memberships for acting appointment", error);
      if (!ignore) setSeatOptions([]);
    });
    return () => { ignore = true; };
  }, [isAdmin, officeId]);

  useEffect(() => {
    if (!open || !officeId || (isAdmin && !principalId)) {
      setCandidates([]);
      setCandidatesLoading(false);
      return;
    }
    const principal = isAdmin && principalId !== VACANT_PRINCIPAL ? principalId : undefined;
    let ignore = false;
    setCandidatesLoading(true);
    void getEligibleActingCandidates({ office: officeId, principal }).then((eligible) => {
      if (!ignore) setCandidates(eligible);
    }).catch((error: unknown) => {
      logError("Failed to load eligible acting candidates", error);
      if (!ignore) setCandidates([]);
    }).finally(() => {
      if (!ignore) setCandidatesLoading(false);
    });
    return () => { ignore = true; };
  }, [isAdmin, officeId, open, principalId]);

  const submit = async () => {
    if (!officeId || (isAdmin && !principalId) || !actingUserId || !reason.trim()) {
      toast({ title: "Office, seat, acting officer, and reason are required", variant: "destructive" });
      return;
    }
    if (!isAdmin && startsAt && endsAt && startsAt > endsAt) {
      toast({ title: "Start date must be before end date", variant: "destructive" });
      return;
    }
    setSubmitting(true);
    try {
      const vacant = isAdmin && principalId === VACANT_PRINCIPAL;
      await appointActing({
        office: officeId,
        principal: isAdmin ? (vacant ? undefined : principalId || undefined) : currentUser.id,
        ...(vacant ? { vacant: true } : {}),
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
  }).map((office) => ({ id: String(office.id), name: office.name }));

  return (
    <Dialog open={open} onOpenChange={(value) => { if (value) onOpenChange(true); else close(); }}>
      <DialogContent size="md">
        <DialogHeader>
          <DialogTitle>{isAdmin ? "Appoint acting officer" : "Appoint acting for your seat"}</DialogTitle>
          <DialogDescription>{isAdmin ? "Choose an office and its absent principal, or appoint for a vacant office with no seated principal." : "Select your office, dates, and colleague who will hold your seat. Candidates are drawn from the same hierarchy."}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2"><Label>{isAdmin ? "Office" : "Your office"}<Select value={officeId} onValueChange={(value) => { setOfficeId(value); setPrincipalId(""); setActingUserId(""); }}><SelectTrigger><SelectValue placeholder="Select office" /></SelectTrigger><SelectContent>{availableOffices.map((office) => <SelectItem key={office.id} value={office.id}>{office.name}</SelectItem>)}</SelectContent></Select></Label></div>
          {isAdmin ? <div className="space-y-2"><Label>Principal (absent)<Select value={principalId} onValueChange={setPrincipalId} disabled={!officeId}><SelectTrigger><SelectValue placeholder="Select principal" /></SelectTrigger><SelectContent>{seatOptions.map((seat) => <SelectItem key={seat.id} value={seat.id}>{seat.name}</SelectItem>)}</SelectContent></Select></Label></div> : null}
          <div className="space-y-2"><Label>Acting officer<Select value={actingUserId} onValueChange={setActingUserId} disabled={!officeId || candidatesLoading}><SelectTrigger><SelectValue placeholder={candidatesLoading ? "Loading colleagues…" : "Select colleague"} /></SelectTrigger><SelectContent>{candidates.map((candidate) => <SelectItem key={candidate.id} value={candidate.id}>{candidate.name}{candidate.gradeLevel ? ` · ${candidate.gradeLevel}` : ""}{candidate.officeName ? ` — ${candidate.officeName}` : ""}</SelectItem>)}</SelectContent></Select></Label>{officeId && !candidatesLoading && candidates.length === 0 ? <p className="text-xs text-muted-foreground">No eligible officers found in this office hierarchy.</p> : null}</div>
          {!isAdmin ? <div className="grid grid-cols-2 gap-3"><div className="space-y-2"><Label htmlFor="acting-starts">Starts on</Label><Input id="acting-starts" type="date" value={startsAt} min={today} onChange={(event) => setStartsAt(event.target.value)} /><p className="text-[11px] text-muted-foreground">Defaults to now if left empty.</p></div><div className="space-y-2"><Label htmlFor="acting-ends">Ends on</Label><Input id="acting-ends" type="date" value={endsAt} min={startsAt || today} onChange={(event) => setEndsAt(event.target.value)} /><p className="text-[11px] text-muted-foreground">Leave empty for open-ended.</p></div></div> : <div className="space-y-2"><Label htmlFor="acting-admin-ends">Ends on (optional)</Label><Input id="acting-admin-ends" type="date" value={endsAt} onChange={(event) => setEndsAt(event.target.value)} /></div>}
          <div className="space-y-2"><Label htmlFor="acting-reason">Reason</Label><Textarea id="acting-reason" value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Leave, assignment, emergency…" rows={3} /></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={close}>Cancel</Button><Button onClick={() => void submit()} disabled={submitting}>{submitting ? "Appointing…" : "Appoint"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
