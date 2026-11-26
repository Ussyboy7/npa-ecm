import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActingAppointment, ActingCandidate, ActingRequest } from "@/lib/api/acting-appointments";
import type { Office, OfficeMembership } from "@/lib/organization-types";
import type { User } from "@/lib/npa-structure";

const api = vi.hoisted(() => ({
  appointActing: vi.fn(async (): Promise<ActingAppointment> => ({}) as ActingAppointment),
  getEligibleActingCandidates: vi.fn(async (): Promise<ActingCandidate[]> => []),
  listOfficeMembershipsForOffice: vi.fn(async (_officeId: string): Promise<OfficeMembership[]> => []),
}));

vi.mock("@/lib/api/acting-appointments", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/acting-appointments")>()),
  appointActing: api.appointActing,
  getEligibleActingCandidates: api.getEligibleActingCandidates,
}));

vi.mock("@/lib/office-memberships-client", () => ({
  listOfficeMembershipsForOffice: api.listOfficeMembershipsForOffice,
}));

vi.mock("@/components/ui/sonner", () => ({ toast: vi.fn() }));

import { ActingAppointmentDialog } from "../ActingAppointmentDialog";

// cmdk (used by the office picker) measures its list with ResizeObserver.
if (!("ResizeObserver" in globalThis)) {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
}

const admin = { id: "admin-9", name: "Admin Nine" } as User;
const principalUser = { id: "user-1", name: "User One" } as User;
const offices = [
  { id: "office-1", name: "ICT Office", isActive: true },
  { id: "office-2", name: "Finance Office", isActive: true },
  { id: "office-3", name: "Inactive Office", isActive: false },
] as Office[];

const principalMembership = {
  id: "membership-1",
  officeId: "office-1",
  officeName: "ICT Office",
  userId: "user-1",
  userName: "User One",
  userUsername: "user.one",
  assignmentRole: "principal",
  isActive: true,
} as OfficeMembership;

const candidate = {
  id: "candidate-1",
  username: "candidate",
  name: "Candidate One",
  email: "",
  gradeLevel: "",
  officeName: "ICT Office",
} as ActingCandidate;

const pendingRequest = {
  id: "request-1",
  office: "office-1",
  officeName: "ICT Office",
  principal: "user-1",
  principalName: "User One",
  suggestedActingUser: "candidate-1",
  reason: "Annual leave",
} as ActingRequest;

const baseProps = {
  open: true,
  onOpenChange: vi.fn(),
  offices,
  principalOffices: [principalMembership],
  onCompleted: vi.fn(),
};

beforeEach(() => {
  api.appointActing.mockReset().mockResolvedValue({} as ActingAppointment);
  api.getEligibleActingCandidates.mockReset().mockResolvedValue([candidate]);
  api.listOfficeMembershipsForOffice.mockReset().mockResolvedValue([principalMembership]);
  baseProps.onOpenChange.mockClear();
  baseProps.onCompleted.mockClear();
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  window.HTMLElement.prototype.hasPointerCapture = vi.fn();
  window.HTMLElement.prototype.setPointerCapture = vi.fn();
  window.HTMLElement.prototype.releasePointerCapture = vi.fn();
});

afterEach(() => cleanup());

describe("ActingAppointmentDialog admin mode", () => {
  it("offers only active offices for a new appointment", async () => {
    const user = userEvent.setup();
    render(<ActingAppointmentDialog {...baseProps} mode="admin" currentUser={admin} />);

    await user.click(screen.getByRole("combobox", { name: "Office" }));

    expect(await screen.findByRole("option", { name: "ICT Office" })).toBeTruthy();
    expect(screen.queryByRole("option", { name: "Inactive Office" })).toBeNull();
  });

  it("keeps an inactive office visible when resuming its existing request", async () => {
    const user = userEvent.setup();
    render(
      <ActingAppointmentDialog
        {...baseProps}
        mode="admin"
        currentUser={admin}
        initialRequest={{ ...pendingRequest, office: "office-3", officeName: "Inactive Office" }}
      />,
    );

    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "Office" }).textContent).toContain("Inactive Office");
    });
    await user.click(screen.getByRole("combobox", { name: "Office" }));

    expect(await screen.findByRole("option", { name: "Inactive Office" })).toBeTruthy();
  });

  it("appoints for the selected request principal instead of the signed-in admin", async () => {
    const user = userEvent.setup();
    render(
      <ActingAppointmentDialog
        {...baseProps}
        mode="admin"
        currentUser={admin}
        initialRequest={pendingRequest}
      />,
    );

    await waitFor(() => {
      expect(api.listOfficeMembershipsForOffice).toHaveBeenCalledWith("office-1");
      expect((screen.getByRole("button", { name: "Appoint" }) as HTMLButtonElement).disabled).toBe(false);
    });
    await user.click(screen.getByRole("button", { name: "Appoint" }));

    expect(api.appointActing).toHaveBeenCalledWith({
      office: "office-1",
      principal: "user-1",
      actingUser: "candidate-1",
      startsAt: undefined,
      endsAt: undefined,
      reason: "Annual leave",
    });
    expect(baseProps.onCompleted).toHaveBeenCalledTimes(1);
  });

  it("resets the absent principal when the admin changes office", async () => {
    const user = userEvent.setup();
    api.listOfficeMembershipsForOffice.mockImplementation(async (officeId: string) =>
      officeId === "office-1"
        ? [principalMembership]
        : [
            {
              ...principalMembership,
              id: "membership-9",
              officeId: "office-2",
              officeName: "Finance Office",
              userId: "user-2",
              userName: "User Two",
              userUsername: "user.two",
            },
          ],
    );

    render(<ActingAppointmentDialog {...baseProps} mode="admin" currentUser={admin} />);

    await user.click(screen.getByRole("combobox", { name: "Office" }));
    await user.click(await screen.findByRole("option", { name: "ICT Office" }));
    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "Seat" }).textContent).toContain("User One");
    });

    await user.click(screen.getByRole("combobox", { name: "Office" }));
    await user.click(await screen.findByRole("option", { name: "Finance Office" }));

    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "Seat" }).textContent).toContain("User Two");
    });
  });

  it("offers the vacancy when the office has no seated principal", async () => {
    const user = userEvent.setup();
    api.listOfficeMembershipsForOffice.mockResolvedValue([
      {
        ...principalMembership,
        id: "membership-2",
        userId: "staff-2",
        userName: "Staff Two",
        userUsername: "staff.two",
        assignmentRole: "staff",
      },
    ]);

    render(<ActingAppointmentDialog {...baseProps} mode="admin" currentUser={admin} />);

    await user.click(screen.getByRole("combobox", { name: "Office" }));
    await user.click(await screen.findByRole("option", { name: "ICT Office" }));

    expect(await screen.findByText("Office vacant")).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "Seat" })).toBeNull();

    await user.click(await screen.findByRole("combobox", { name: "Acting officer" }));
    await user.click(await screen.findByRole("option", { name: /Candidate One/ }));
    await user.type(screen.getByLabelText(/Reason/), "Seat vacant");
    await user.click(screen.getByRole("button", { name: "Appoint" }));

    expect(api.appointActing).toHaveBeenCalledWith({
      office: "office-1",
      principal: undefined,
      vacant: true,
      actingUser: "candidate-1",
      startsAt: undefined,
      endsAt: undefined,
      reason: "Seat vacant",
    });
  });

  it("offers only members of the selected office as the absent principal", async () => {
    const user = userEvent.setup();
    api.listOfficeMembershipsForOffice.mockResolvedValue([
      principalMembership,
      {
        id: "membership-2",
        officeId: "office-1",
        officeName: "ICT Office",
        userId: "staff-2",
        userName: "Staff Two",
        userUsername: "staff.two",
        assignmentRole: "staff",
        isActive: true,
      } as OfficeMembership,
    ]);

    render(<ActingAppointmentDialog {...baseProps} mode="admin" currentUser={admin} />);

    await user.click(screen.getByRole("combobox", { name: "Office" }));
    await user.click(await screen.findByRole("option", { name: "ICT Office" }));

    await waitFor(() => {
      expect(api.listOfficeMembershipsForOffice).toHaveBeenCalledWith("office-1");
    });
    await user.click(await screen.findByRole("combobox", { name: "Seat" }));

    expect(await screen.findByRole("option", { name: "User One" })).toBeTruthy();
    expect(screen.queryByRole("option", { name: "Staff Two" })).toBeNull();
  });

  it("searches the seat list and keeps the chosen principal on the trigger", async () => {
    const user = userEvent.setup();
    api.listOfficeMembershipsForOffice.mockResolvedValue([
      principalMembership,
      {
        ...principalMembership,
        id: "membership-3",
        userId: "user-2",
        userName: "User Two",
        userUsername: "user.two",
      },
    ]);

    render(<ActingAppointmentDialog {...baseProps} mode="admin" currentUser={admin} />);

    await user.click(screen.getByRole("combobox", { name: "Office" }));
    await user.click(await screen.findByRole("option", { name: "ICT Office" }));

    await user.click(await screen.findByRole("combobox", { name: "Seat" }));
    await user.type(screen.getByPlaceholderText("Search principals..."), "Two");

    expect(screen.queryByRole("option", { name: /User One/ })).toBeNull();
    await user.click(await screen.findByRole("option", { name: /User Two/ }));

    expect(screen.getByRole("combobox", { name: "Seat" }).textContent).toContain("User Two");
  });

  it("reports a failed officer load instead of an empty hierarchy and keeps Appoint disabled", async () => {
    const user = userEvent.setup();
    api.getEligibleActingCandidates.mockRejectedValue(new Error("network down"));
    render(<ActingAppointmentDialog {...baseProps} mode="admin" currentUser={admin} />);

    await user.click(screen.getByRole("combobox", { name: "Office" }));
    await user.click(await screen.findByRole("option", { name: "ICT Office" }));

    expect(await screen.findByText(/Couldn't load eligible officers/)).toBeTruthy();
    expect(screen.queryByText("No eligible officers found in this office hierarchy.")).toBeNull();
    expect((screen.getByRole("combobox", { name: "Acting officer" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Appoint" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("keeps Appoint disabled and validates fields inline until the appointment is complete", async () => {
    const user = userEvent.setup();
    render(<ActingAppointmentDialog {...baseProps} mode="admin" currentUser={admin} />);

    const appointButton = () => screen.getByRole("button", { name: "Appoint" }) as HTMLButtonElement;
    expect(appointButton().disabled).toBe(true);

    await user.click(screen.getByRole("combobox", { name: "Office" }));
    await user.click(await screen.findByRole("option", { name: "ICT Office" }));
    await screen.findByRole("combobox", { name: "Seat" });
    expect(appointButton().disabled).toBe(true);
    await waitFor(() => {
      expect((screen.getByRole("combobox", { name: "Acting officer" }) as HTMLButtonElement).disabled).toBe(false);
    });

    await user.click(screen.getByRole("combobox", { name: "Acting officer" }));
    await user.click(await screen.findByRole("option", { name: /Candidate One/ }));
    await user.type(screen.getByLabelText(/Reason/), "Covering leave");
    expect(appointButton().disabled).toBe(false);

    await user.clear(screen.getByLabelText(/Reason/));
    await user.tab();
    expect(screen.getByText("Add a reason for the appointment.")).toBeTruthy();
    expect(appointButton().disabled).toBe(true);
  });
});

describe("ActingAppointmentDialog self-service mode", () => {
  it("offers only active offices where the signed-in user is principal", async () => {
    const user = userEvent.setup();
    render(
      <ActingAppointmentDialog
        {...baseProps}
        mode="self-service"
        currentUser={principalUser}
        principalOffices={[
          principalMembership,
          { ...principalMembership, id: "membership-inactive", officeId: "office-3", officeName: "Inactive Office" },
        ]}
      />,
    );

    await user.click(screen.getByRole("combobox", { name: "Your office" }));

    expect(await screen.findByRole("option", { name: "ICT Office" })).toBeTruthy();
    expect(screen.queryByRole("option", { name: "Finance Office" })).toBeNull();
    expect(screen.queryByRole("option", { name: "Inactive Office" })).toBeNull();
    expect(screen.queryByRole("combobox", { name: "Principal (absent)" })).toBeNull();
  });

  it("clears the form when the dialog is cancelled", async () => {
    const user = userEvent.setup();
    render(
      <ActingAppointmentDialog
        {...baseProps}
        mode="self-service"
        currentUser={principalUser}
      />,
    );

    await user.type(screen.getByLabelText(/Reason/), "Temporary coverage");
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect((screen.getByLabelText(/Reason/) as HTMLTextAreaElement).value).toBe("");
  });

  it("submits the acting appointment for the signed-in principal with a trimmed reason", async () => {
    const user = userEvent.setup();
    render(
      <ActingAppointmentDialog
        {...baseProps}
        mode="self-service"
        currentUser={principalUser}
      />,
    );

    await user.click(screen.getByRole("combobox", { name: "Your office" }));
    await user.click(await screen.findByRole("option", { name: "ICT Office" }));

    await user.click(await screen.findByRole("combobox", { name: "Acting officer" }));
    await user.click(await screen.findByRole("option", { name: /Candidate One/ }));

    await user.type(screen.getByLabelText(/Reason/), "  On leave  ");
    await user.click(screen.getByRole("button", { name: "Appoint" }));

    expect(api.appointActing).toHaveBeenCalledWith({
      office: "office-1",
      principal: "user-1",
      actingUser: "candidate-1",
      startsAt: undefined,
      endsAt: undefined,
      reason: "On leave",
    });
  });
});
