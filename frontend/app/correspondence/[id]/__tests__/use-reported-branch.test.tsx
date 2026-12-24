import { describe, expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";
import type { ParallelBranch } from "@/lib/npa-structure";
import { useReportedBranch } from "../use-reported-branch";

const branch = {
  minuteId: "minute-1",
  groupId: "group-1",
  targetKind: "office",
  targetId: "office-a",
  targetLabel: "Special Duties Division Office",
  status: "pending",
  expectedOutcome: "respond",
  completedOutcome: null,
  completedAction: null,
  deadline: null,
  branchOriginatorId: "user-1",
  canManage: false,
} satisfies ParallelBranch;

describe("useReportedBranch", () => {
  it("holds the branch reported for the current record", () => {
    const { result } = renderHook(() => useReportedBranch("record-a"));

    act(() => result.current.report(branch));

    expect(result.current.branch).toEqual(branch);
  });

  it("drops the branch when the record changes", () => {
    const { result, rerender } = renderHook(
      ({ id }: { id: string }) => useReportedBranch(id),
      { initialProps: { id: "record-a" } },
    );

    act(() => result.current.report(branch));
    rerender({ id: "record-b" });

    expect(result.current.branch).toBeNull();
  });

  it("does not resurrect the old branch when navigating back", () => {
    const { result, rerender } = renderHook(
      ({ id }: { id: string }) => useReportedBranch(id),
      { initialProps: { id: "record-a" } },
    );

    act(() => result.current.report(branch));
    rerender({ id: "record-b" });
    rerender({ id: "record-a" });

    expect(result.current.branch).toBeNull();
  });

  it("clears when a refresh reports no assignment", () => {
    const { result } = renderHook(() => useReportedBranch("record-a"));

    act(() => result.current.report(branch));
    act(() => result.current.report(null));

    expect(result.current.branch).toBeNull();
  });
});
