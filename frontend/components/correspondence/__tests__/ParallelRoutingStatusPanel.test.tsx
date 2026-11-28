import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ParallelBranch } from "@/lib/npa-structure";

const api = vi.hoisted(() => ({
  fetchParallelBranches: vi.fn(),
  remindParallelBranch: vi.fn(),
  forceCompleteParallelBranch: vi.fn(),
}));

vi.mock("@/lib/correspondence-parallel", () => api);

import {
  ParallelRoutingStatusPanel,
  ParallelRoutingSummary,
} from "../ParallelRoutingStatusPanel";

const makeBranch = (overrides: Partial<ParallelBranch> = {}): ParallelBranch => ({
  minuteId: "minute-1",
  groupId: "group-1",
  targetKind: "office",
  targetId: "office-a",
  targetLabel: "Special Duties Division Office",
  status: "pending",
  expectedOutcome: "respond",
  completedOutcome: null,
  completedAction: null,
  deadline: new Date("2026-11-28T19:03:00Z").toISOString(),
  branchOriginatorId: "user-1",
  canManage: false,
  ...overrides,
});

beforeEach(() => {
  api.fetchParallelBranches.mockReset();
  api.remindParallelBranch.mockReset();
  api.forceCompleteParallelBranch.mockReset();
});

afterEach(() => cleanup());

describe("ParallelRoutingSummary (Action tab strip)", () => {
  it("states a branch recipient's own assignment in one muted strip", async () => {
    const onAssignmentChange = vi.fn();
    api.fetchParallelBranches.mockResolvedValue([makeBranch()]);

    render(
      <ParallelRoutingSummary
        correspondenceId="corr-1"
        onAssignmentChange={onAssignmentChange}
      />,
    );

    expect(await screen.findByText("Routed to your office")).toBeTruthy();
    expect(screen.getByText(/Expects: Respond/)).toBeTruthy();
    expect(screen.getByText(/Due/)).toBeTruthy();
    expect(screen.queryByText("Your assignment")).toBeNull();
    expect(screen.queryByText(/assignments handled/)).toBeNull();
    expect(screen.queryByRole("button", { name: "View" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Remind/ })).toBeNull();
    await waitFor(() =>
      expect(onAssignmentChange).toHaveBeenCalledWith(expect.objectContaining({ targetLabel: "Special Duties Division Office" })),
    );
  });

  it("clears the assignment once the branch is no longer open", async () => {
    const onAssignmentChange = vi.fn();
    api.fetchParallelBranches.mockResolvedValue([
      makeBranch({ status: "completed", completedAction: "minute" }),
    ]);

    render(
      <ParallelRoutingSummary
        correspondenceId="corr-1"
        onAssignmentChange={onAssignmentChange}
      />,
    );

    await waitFor(() => expect(onAssignmentChange).toHaveBeenCalledWith(null));
    expect(screen.queryByText("Routed to your office")).toBeNull();
  });

  it("summarises every branch for a supervisor and links to the tracker", async () => {
    const user = userEvent.setup();
    const onViewAssignments = vi.fn();
    const onAssignmentChange = vi.fn();
    api.fetchParallelBranches.mockResolvedValue([
      makeBranch({ canManage: true }),
      makeBranch({
        minuteId: "minute-2",
        targetId: "office-b",
        targetLabel: "Monitoring Division Office",
        status: "overdue",
        canManage: true,
      }),
    ]);

    render(
      <ParallelRoutingSummary
        correspondenceId="corr-1"
        onViewAssignments={onViewAssignments}
        onAssignmentChange={onAssignmentChange}
      />,
    );

    expect(await screen.findByText("Assigned separately")).toBeTruthy();
    expect(screen.getByText(/0 of 2 handled/)).toBeTruthy();
    expect(screen.getByText(/1 overdue/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Remind/ })).toBeNull();

    await user.click(screen.getByRole("button", { name: "View" }));
    expect(onViewAssignments).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(onAssignmentChange).toHaveBeenCalledWith(null));
  });
});

describe("ParallelRoutingStatusPanel (full tracker)", () => {
  it("keeps the tracker and its controls for the supervising seat", async () => {
    api.fetchParallelBranches.mockResolvedValue([
      makeBranch({ canManage: true }),
      makeBranch({
        minuteId: "minute-2",
        targetId: "office-b",
        targetLabel: "Monitoring Division Office",
        canManage: true,
      }),
    ]);

    render(<ParallelRoutingStatusPanel correspondenceId="corr-1" />);

    expect(await screen.findByRole("region", { name: "Assigned separately" })).toBeTruthy();
    expect(screen.getByText("Special Duties Division Office")).toBeTruthy();
    expect(screen.getByText("Monitoring Division Office")).toBeTruthy();
    const remind = screen.getByRole("button", { name: "Remind Special Duties Division Office" });
    const force = screen.getByRole("button", { name: "Force complete Monitoring Division Office" });
    expect(remind.className).toContain("h-7");
    expect(remind.className).toContain("w-7");
    expect(force.className).toContain("h-7");
    expect(force.className).toContain("w-7");
    expect(remind.getAttribute("aria-label")).toBe("Remind Special Duties Division Office");
    expect(force.getAttribute("aria-label")).toBe("Force complete Monitoring Division Office");
    expect(screen.queryByText("Remind")).toBeNull();
    expect(screen.queryByText("Force")).toBeNull();
    const section = screen.getByRole("region", { name: "Assigned separately" });
    expect(section.querySelectorAll(".rounded-md.border")).toHaveLength(0);
    expect(section.querySelector("ul.divide-y")).toBeTruthy();
  });

  it("never offers remind or force on a branch the viewer does not manage", async () => {
    api.fetchParallelBranches.mockResolvedValue([makeBranch()]);

    render(<ParallelRoutingStatusPanel correspondenceId="corr-1" />);

    expect(await screen.findByText("Your assignment")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Remind/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Force complete/ })).toBeNull();
  });
});
