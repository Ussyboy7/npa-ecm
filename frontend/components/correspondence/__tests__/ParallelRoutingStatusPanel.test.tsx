import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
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
    api.fetchParallelBranches.mockResolvedValue([makeBranch()]);

    render(<ParallelRoutingSummary correspondenceId="corr-1" />);

    expect(await screen.findByText("Routed to your office")).toBeTruthy();
    expect(screen.getByText(/Expects: Respond/)).toBeTruthy();
    expect(screen.getByText(/Due/)).toBeTruthy();
    expect(screen.queryByText("Your assignment")).toBeNull();
    expect(screen.queryByText(/assignments handled/)).toBeNull();
    expect(screen.queryByRole("button", { name: "View" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Remind/ })).toBeNull();
  });

  it("summarises every branch for a supervisor and links to the tracker", async () => {
    const user = userEvent.setup();
    const onViewAssignments = vi.fn();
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
      <ParallelRoutingSummary correspondenceId="corr-1" onViewAssignments={onViewAssignments} />,
    );

    expect(await screen.findByText("Assigned separately")).toBeTruthy();
    expect(screen.getByText(/0 of 2 handled/)).toBeTruthy();
    expect(screen.getByText(/1 overdue/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Remind/ })).toBeNull();

    await user.click(screen.getByRole("button", { name: "View" }));
    expect(onViewAssignments).toHaveBeenCalledTimes(1);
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

    expect(await screen.findByText("Assigned separately")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Remind Special Duties Division Office" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Force complete Monitoring Division Office" })).toBeTruthy();
  });

  it("never offers remind or force on a branch the viewer does not manage", async () => {
    api.fetchParallelBranches.mockResolvedValue([makeBranch()]);

    render(<ParallelRoutingStatusPanel correspondenceId="corr-1" />);

    expect(await screen.findByText("Your assignment")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Remind/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Force complete/ })).toBeNull();
  });
});
