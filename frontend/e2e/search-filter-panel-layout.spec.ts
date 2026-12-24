import { expect, test, type Page } from '@playwright/test';

const emptyPage = { count: 0, next: null, previous: null, results: [] };
const pagePermissions = Object.fromEntries(
  [
    'dashboard', 'my_sent', 'my_inbox', 'approvals', 'approvals_executive',
    'approvals_departmental', 'cases', 'cases_my', 'cases_office', 'cases_all',
    'case_templates', 'registered', 'physical_records', 'documents', 'forms',
    'audit', 'templates', 'records', 'records_governance', 'administration',
    'analytics', 'platform', 'office_inbox', 'admin_overview',
  ].map((page) => [page, { allowed: true }]),
);

async function stubReadOnlyApi(page: Page) {
  await page.route('**/*', async (route) => {
    const requestUrl = route.request().url();
    if (!requestUrl.includes('/api/v1/')) {
      await route.continue();
      return;
    }
    const { pathname } = new URL(requestUrl);
    let body: unknown = emptyPage;

    if (pathname.endsWith('/accounts/auth/me/')) {
      body = {
        id: 'search-filter-layout-e2e-user',
        username: 'search-filter-layout-e2e',
        first_name: 'Search',
        last_name: 'Layout Test',
        email: 'search-layout@example.test',
        grade_level: 'MDCS',
        system_role_name: 'Super Admin',
        is_superuser: true,
        is_active: true,
      };
    } else if (pathname.endsWith('/accounts/auth/permissions/pages/')) {
      body = { pages: pagePermissions };
    } else if (pathname.endsWith('/organization/grades/')) {
      body = { grades: [] };
    } else if (pathname.endsWith('/search/operations/scope/')) {
      body = { level: 'all', unit: null, division_ids: null, department_ids: null };
    } else if (pathname.endsWith('/search/saved/') || pathname.endsWith('/search/history/')) {
      body = [];
    } else if (pathname.endsWith('/correspondence/items/sidebar-counts/')) {
      body = { officeInbox: 0, myInbox: 0, delegated: 0, pendingApprovals: 0, pendingSignatures: 0 };
    } else if (pathname.endsWith('/notifications/notifications/unread_count/')) {
      body = { count: 0 };
    }

    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
}

const viewports = [
  // The supplied 1600×900 screenshot includes about 56px of browser chrome.
  { name: 'screenshot-sized desktop', width: 1600, height: 844 },
  { name: 'narrower desktop', width: 1100, height: 700 },
];

for (const viewport of viewports) {
  test(`Search filters stay usable at ${viewport.name}`, async ({ page }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await stubReadOnlyApi(page);
    await page.addInitScript(() => {
      document.cookie = 'npa_ecm_session=1; path=/; samesite=lax';
      document.cookie = 'npa_ecm_access_token=playwright-layout-token; path=/; samesite=lax';
    });

    await page.goto('/search');
    await expect(page.getByRole('heading', { name: 'Search', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Filters' }).click();

    const panel = page.getByRole('dialog');
    await expect(panel).toBeVisible();
    const fields = panel.locator('div.overflow-y-auto').first();
    const semanticRerank = panel.getByText('Semantic re-rank', { exact: true });
    const applyFilters = panel.getByRole('button', { name: 'Apply filters' });

    const panelBounds = await panel.boundingBox();
    expect(panelBounds).not.toBeNull();
    expect(panelBounds!.x).toBeGreaterThanOrEqual(0);
    expect(panelBounds!.x + panelBounds!.width).toBeLessThanOrEqual(viewport.width);
    expect(panelBounds!.y).toBeGreaterThanOrEqual(0);
    expect(panelBounds!.y + panelBounds!.height).toBeLessThanOrEqual(viewport.height);
    await expect(applyFilters).toBeInViewport();

    await semanticRerank.scrollIntoViewIfNeeded();
    await expect(semanticRerank).toBeInViewport();
    await expect(applyFilters).toBeInViewport();

    const [fieldMetrics, fieldsBounds, semanticBounds, applyBounds] = await Promise.all([
      fields.evaluate((element) => ({
        scrollTop: element.scrollTop,
        scrollHeight: element.scrollHeight,
        clientHeight: element.clientHeight,
      })),
      fields.boundingBox(),
      semanticRerank.boundingBox(),
      applyFilters.boundingBox(),
    ]);
    expect(fieldsBounds).not.toBeNull();
    expect(semanticBounds).not.toBeNull();
    expect(applyBounds).not.toBeNull();
    expect(semanticBounds!.y).toBeGreaterThanOrEqual(fieldsBounds!.y);
    expect(semanticBounds!.y + semanticBounds!.height).toBeLessThanOrEqual(
      fieldsBounds!.y + fieldsBounds!.height,
    );
    expect(applyBounds!.y + applyBounds!.height).toBeLessThanOrEqual(viewport.height);
    expect(fieldMetrics.scrollHeight).toBeGreaterThan(fieldMetrics.clientHeight);
    expect(fieldMetrics.scrollTop).toBeGreaterThan(0);
  });
}
