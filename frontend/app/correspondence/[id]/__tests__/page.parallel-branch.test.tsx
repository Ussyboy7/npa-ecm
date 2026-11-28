import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "corr-1" }),
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/correspondence/corr-1",
}));

vi.mock("@/lib/api-client", () => ({
  apiFetch: api.apiFetch,
  hasTokens: () => true,
  isAbortError: () => false,
}));

vi.mock("@/hooks/use-api-retry", () => ({
  useApiRetry: () => ({ fetchWithRetry: (fn: () => Promise<unknown>) => fn() }),
}));

vi.mock("@/hooks/use-current-user", () => ({
  useCurrentUser: () => ({
    currentUser: {
      id: "user-1332",
      name: "Terfa Richard Unde",
      gradeLevel: "MSS1",
      systemRole: "General Manager",
      permissions: { can_minute_correspondence: true, can_treat_correspondence: true },
    },
    hydrated: true,
  }),
}));

vi.mock("@/hooks/use-organization-catalogs", () => ({
  useOrganizationCatalogs: () => ({
    offices: [],
    officeMemberships: [],
    assistantAssignments: [],
    refreshOrganizationData: vi.fn(),
  }),
}));

// The page falls back to the cached list record when hydration cannot supply a
// detail record; this is the state that used to lock the Action tab.
const cachedRecord = {
  id: "corr-1",
  referenceNumber: "HQ/AGM/VERIFY/PAR/001",
  subject: "Verification",
  status: "in-progress",
  priority: "high",
  direction: "downward",
  owningOfficeId: "office-audit",
  owningOfficeName: "Audit Division Office",
  currentOfficeId: "office-audit",
  currentOfficeName: "Audit Division Office",
  currentApproverId: "user-super",
  distribution: [],
  activeParallelBranches: 1,
  createdAt: "2026-11-25T18:03:00Z",
};

vi.mock("@/contexts/CorrespondenceContext", () => ({
  CorrespondenceProvider: ({ children }: { children: React.ReactNode }) => children,
  useCorrespondence: () => ({
    getCorrespondenceById: () => cachedRecord,
    refreshData: vi.fn(),
    syncFromApi: vi.fn().mockResolvedValue(undefined),
    mergeMinutes: vi.fn(),
  }),
}));

vi.mock("../components/CorrespondenceHeader", () => ({
  CorrespondenceHeader: () => null,
}));

vi.mock("../components/CorrespondenceWorkspace", async () => {
  const { RoutingPanel } = await import("../components/RoutingPanel");
  type Props = React.ComponentProps<typeof RoutingPanel>;
  return {
    CorrespondenceMobileTabBar: () => null,
    CorrespondenceWorkspace: ({ routingPanelProps }: { routingPanelProps: Props | null }) =>
      routingPanelProps ? <RoutingPanel {...routingPanelProps} /> : null,
  };
});

vi.mock("../components/CorrespondenceDetailModals", () => ({
  CorrespondenceDetailModals: () => null,
}));

import { CorrespondenceDetailContent } from "../page";

const branch = {
  minute_id: "minute-1",
  group_id: "group-1",
  target_kind: "office",
  target_id: "office-special",
  target_label: "Special Duties Division Office",
  status: "pending",
  expected_outcome: "respond",
  completed_outcome: null,
  completed_action: null,
  deadline: "2026-11-28T18:03:52Z",
  branch_originator_id: "user-super",
  can_manage: false,
};

const mockApi = (branchResponse: unknown[]) => {
  api.apiFetch.mockImplementation((path: string) => {
    if (path.includes("/parallel-branches/")) return Promise.resolve(branchResponse);
    if (path.includes("/minutes/")) return Promise.resolve([]);
    if (path.includes("/correspondence-delegations/")) return Promise.resolve([]);
    if (path.includes("/organization/office-memberships/")) return Promise.resolve({ results: [] });
    if (/\/correspondence\/items\/[^/]+\/$/.test(path)) {
      return Promise.reject(new Error("detail unavailable"));
    }
    return Promise.resolve({});
  });
};

beforeEach(() => {
  api.apiFetch.mockReset();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("correspondence page with a cached list record", () => {
  it("unlocks the Action tab from the open branch even without my_parallel_branch", async () => {
    mockApi([branch]);
    const user = userEvent.setup();

    render(<CorrespondenceDetailContent />);
    await user.click(await screen.findByRole("tab", { name: "Action" }));

    expect(await screen.findByText("Your office's assignment")).toBeDefined();
    expect(screen.getByText(/main record stays with Audit Division Office/i)).toBeDefined();
    expect(screen.queryByText(/actions unlock when it reaches you/i)).toBeNull();
    const minuteButtons = screen.getAllByRole("button", { name: /Minute & Route/i });
    expect(minuteButtons.length).toBeGreaterThan(0);
    for (const button of minuteButtons) {
      expect((button as HTMLButtonElement).disabled).toBe(false);
    }
  });

  it("keeps the Action tab locked when no branch is addressed to the viewer", async () => {
    mockApi([]);
    const user = userEvent.setup();

    render(<CorrespondenceDetailContent />);
    await user.click(await screen.findByRole("tab", { name: "Action" }));

    expect(
      await screen.findByText(/With Audit Division Office — actions unlock when it reaches you/i),
    ).toBeDefined();
    expect(screen.queryByText("Your office's assignment")).toBeNull();
    const minuteButtons = screen.getAllByRole("button", { name: /Minute & Route/i });
    for (const button of minuteButtons) {
      expect((button as HTMLButtonElement).disabled).toBe(true);
    }
  });
});
