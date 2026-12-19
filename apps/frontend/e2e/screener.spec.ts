import { test, expect, type Page } from '@playwright/test';

/**
 * Screener virtualization + sticky-column smoke tests.
 *
 * These tests do NOT require Clerk auth — the screener is a public page.
 * They verify the behaviors that the recent `react-virtuoso` refactor was
 * meant to deliver:
 *
 *  1. Page loads + the data table appears (not stuck in skeleton).
 *  2. Virtualization is real: the DOM holds far fewer <tr>s than the
 *     total row count would suggest.
 *  3. AMC filter no longer shifts column positions (the bug that
 *     triggered the table-layout: fixed + colgroup refactor).
 *  4. The Name column has `position: sticky` so it stays visible during
 *     horizontal scroll.
 *  5. Clicking a sortable column header changes the top row's ticker
 *     (proves sort still wires up under TableVirtuoso).
 */

async function gotoScreener(page: Page) {
  let lastError: unknown = null;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      await page.goto('/screener', {
        waitUntil: 'domcontentloaded',
        timeout: 15_000,
      });
      return;
    } catch (err) {
      lastError = err;
      await page.waitForTimeout(400);
    }
  }
  throw lastError;
}

test('Rich vs hist shows the straddle used for the edge separately from the model', async ({ page }) => {
  await page.route('**/screener.json', route => route.fulfill({ json: { events: [{
    ticker: 'NKE', earnings_date: '2025-12-17', timing: 'amc', spot_price: 34,
    em_ml_pct: 0.056984, ml_publication_status: 'eligible', hist_move_avg_4q: 0.065608,
    em_straddle_pct: 0.096176, em_straddle_abs: 3.27,
  }] } }));
  await page.route('**/api/stocks/batch-price?*', route => route.fulfill({ json: { data: [] } }));
  await page.goto('/screener?view=past&preset=rich_vol');
  const cells = page.locator('tbody tr').first().getByRole('cell');
  await expect(cells.nth(4)).toContainText('5.7%');
  await expect(cells.nth(5)).toContainText('9.6%');
  await expect(cells.nth(5)).toContainText('$3.27');
  await expect(cells.nth(6)).toHaveText('6.6%');
  await expect(cells.nth(7)).toHaveText('+47%');

  await page.setViewportSize({ width: 320, height: 820 });
  const row = page.locator('.qv-screen-row');
  await row.getByRole('button').click();
  await expect(row.locator('dd').nth(0)).toHaveText('9.6%');
  await expect(row.locator('dd').nth(1)).toHaveText('6.6%');
  await expect(row.locator('dd').nth(2)).toHaveText('+46.6%');
  expect(await row.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
});

test('mobile rows show the comparison and expand without horizontal scrolling', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.route('**/screener.json', route => route.fulfill({ json: { events: [{
    ticker: 'AMD', earnings_date: '2099-01-08', timing: 'bmo', spot_price: 120,
    em_ml_pct: 0.08, ml_publication_status: 'eligible', hist_move_avg_4q: 0.06,
  }] } }));
  await page.route('**/api/stocks/batch-price?*', route => route.fulfill({ json: { data: [] } }));
  await gotoScreener(page);
  const row = page.locator('.qv-screen-row');
  await expect(row.getByRole('link', { name: 'AMD' })).toHaveAttribute('href', '/AMD');
  await expect(row.getByText('±8.0%')).toBeInViewport();
  await expect(row.getByText('6.0%')).toBeInViewport();
  await row.getByRole('button').click();
  await expect(row.getByText('Option DTE')).toBeVisible();
  await page.setViewportSize({ width: 320, height: 740 });
  await page.getByRole('button', { name: 'Filters', exact: true }).click();
  await expect(page.getByRole('button', { name: 'BMO', exact: true })).toBeVisible();
  await page.getByLabel('Sort by').selectOption('date');
  await expect(page).toHaveURL(/sort=date/);
  for (const selector of ['html', 'body', '.qv-screen-row']) {
    const widths = await page.locator(selector).evaluate(el => ({
      content: el.scrollWidth,
      available: el.clientWidth,
    }));
    expect(widths.content, selector).toBeLessThanOrEqual(widths.available);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(page.locator('table tbody a[href="/AMD"]')).toBeVisible();
  await expect(row).toHaveCount(0);
});

async function serveSnapshot(page: Page) {
  await page.route('**/screener.json', route => route.fulfill({ json: { events: [
    { ticker: 'AMD', earnings_date: '2099-01-08', timing: 'bmo', spot_price: 120 },
  ] } }));
}

test('a hidden price minimum can be lowered without losing the searched ticker or filters', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.route('**/screener.json', route => route.fulfill({ json: { events: [
    { ticker: 'ACI', earnings_date: '2099-01-08', timing: 'bmo', spot_price: 11 },
    { ticker: 'ACIC', earnings_date: '2099-01-08', timing: 'amc', spot_price: 8 },
  ] } }));
  await page.route('**/api/stocks/batch-price?*', route => route.fulfill({ json: { data: [] } }));
  await page.goto('/screener?q=ACI&timing=bmo&sort=date&dir=asc');
  const show = page.getByRole('button', { name: 'Show ACI below $15' });
  await expect(show).toBeVisible();
  await expect(page.getByRole('button', { name: 'Filters', exact: true })).toHaveAttribute('aria-expanded', 'false');
  await show.click();
  await expect(page.getByRole('link', { name: 'ACI', exact: true })).toBeVisible();
  await expect(page.getByLabel('Filter by ticker')).toHaveValue('ACI');
  expect(Object.fromEntries(new URL(page.url()).searchParams)).toEqual({
    q: 'ACI', timing: 'bmo', sort: 'date', dir: 'asc', minSpot: '1',
  });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await page.goto('/screener?q=ACI&ml=1');
  await expect(page.getByText(/No rows match/)).toBeVisible();
  await expect(show).toHaveCount(0);
});

test('direct links with empty results finish loading and let the user clear filters', async ({ page }) => {
  await serveSnapshot(page);
  let requests = 0;
  await page.route('**/api/stocks/batch-price?*', route => {
    requests++;
    return route.fulfill({ json: { data: [] } });
  });
  await page.goto('/screener?q=ZZZNOMATCH');
  await expect(page.getByText(/No rows match/)).toBeVisible();
  await expect(page.getByLabel('Loading screener')).toHaveCount(0);
  await expect(page.locator('.qv-screener-insight-skeleton')).toHaveCount(0);
  expect(requests).toBe(0);
  await page.getByRole('button', { name: 'Clear filters' }).click();
  await expect(page.getByText('$120.00')).toBeVisible();
});

test('snapshot prices survive a rate limit and yield to a later quote', async ({ page }) => {
  await serveSnapshot(page);
  let limited = true;
  await page.route('**/api/stocks/batch-price?*', route => limited
    ? route.fulfill({ status: 429, json: { error: 'Too many requests' } })
    : route.fulfill({ json: { data: [{ symbol: 'AMD', price: 125, changePct: .04 }] } }));
  await gotoScreener(page);
  await expect(page.getByText('$120.00')).toBeVisible();
  await expect(page.getByText('Snapshot', { exact: true })).toBeVisible();
  limited = false;
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByText('$125.00')).toBeVisible();
  await expect(page.getByText('Snapshot', { exact: true })).toHaveCount(0);
});

test.describe('screener · virtualization', () => {
  test.describe.configure({ timeout: 60_000 });

  test.beforeEach(async ({ page }) => {
    await gotoScreener(page);
    // Wait until the bundled screener data is loaded (count leaves the initial
    // zero state and the loading skeleton clears). The committed screener.json
    // is ~45 rows with default filters — well below the old >50 gate that
    // caused permanent timeouts when the dataset shrank.
    await expect(
      page.locator('[role="status"][aria-label="Loading screener"]'),
    ).toHaveCount(0, { timeout: 60_000 });
    await expect(page.getByTestId('screener-filtered-count')).not.toHaveText('0');
    // Give virtuoso one more frame to settle after contentReady flips.
    await page.waitForTimeout(300);
  });

  test('renders the SCREENER header', async ({ page }) => {
    await expect(page.getByRole('heading', { name: /screener/i })).toBeVisible();
  });

  test('mounts only a virtualized window of rows', async ({ page }) => {
    // Total result set is in the stacked header callout.
    const text = (await page.getByTestId('screener-filtered-count').textContent()) ?? '';
    const total = Number(text.trim());
    expect(total).toBeGreaterThan(10); // bundled screener.json population

    // Scroll the page so the table is squarely in view. We use a fixed
    // pixel scroll instead of `locator.scrollIntoViewIfNeeded()` on a
    // <tr> — virtuoso unmounts/remounts rows on scroll so the captured
    // locator goes stale mid-action.
    await page.evaluate(() => window.scrollBy(0, 600));
    await page.waitForTimeout(400);

    // Count rows that virtuoso has actually mounted.
    const renderedRows = await page.locator('table tbody tr').count();
    // The point of virtualization: DOM row count must be far below the
    // total. We give plenty of headroom (50) for overscan; a busted
    // virtualizer would render hundreds.
    expect(renderedRows).toBeLessThanOrEqual(50);
    // And it must actually be mounting *something* — not zero.
    expect(renderedRows).toBeGreaterThanOrEqual(1);
    // The critical assertion: rendered rows << total rows.
    expect(renderedRows).toBeLessThan(total);
  });

  test('Name column is position: sticky', async ({ page }) => {
    await page.evaluate(() => window.scrollBy(0, 600));
    await page.waitForSelector('table tbody tr td', { state: 'attached' });

    const nameCell = page.locator('table tbody tr td').first();
    const position = await nameCell.evaluate(
      (el) => getComputedStyle(el).position,
    );
    expect(position).toBe('sticky');

    const left = await nameCell.evaluate((el) => getComputedStyle(el).left);
    expect(left).toBe('0px');
  });

  test('AMC filter does not shift column positions', async ({ page }) => {
    // Capture the left edge of one of the trailing columns (Spot, near the
    // end of the table) before and after toggling AMC. With the
    // table-layout: fixed + colgroup refactor, the position should be
    // identical regardless of which subset is visible.
    //
    // We measure the screen-x of the cell text rather than a header to
    // avoid the sticky-thead's z-index masking the row beneath.

    // Pick a column that's always within the default 1280px viewport before
    // scrolling. "Hist 4Q avg" sits around x=516..604 — comfortably inside the
    // viewport, and its position should be byte-for-byte identical regardless
    // of which filter is active because the colgroup widths are fixed.
    //
    // IMPORTANT: scope to the REAL table shell, not the loading skeleton. Both
    // render this same header via renderHeaderCells(), but the skeleton's
    // container carries role="status". Toggling a filter re-triggers logo
    // preload for the newly-visible subset, which briefly flips the screener
    // back to its skeleton — and the skeleton renders "Hist 4Q avg" at a
    // different x. An unscoped `.first()` would then measure the skeleton's
    // header mid-reflow and report a large, bogus shift (the original flake).
    const headerCell = page
      .locator('.qv-screener-table-shell:not([role="status"]) thead th')
      .filter({ hasText: /Hist 4Q avg/i })
      .first();
    const filteredCount = page.locator('[data-testid="screener-filtered-count"]');

    await expect(headerCell).toBeVisible();
    const beforeX = await headerCell.evaluate((el) => el.getBoundingClientRect().x);
    const initialCount = (await filteredCount.textContent())?.trim() ?? '';

    // Click AMC in the All/BMO/AMC segmented pill group.
    await page.getByRole('button', { name: /^AMC$/, exact: true }).first().click();

    // Deterministic settle (replaces a fixed 300ms wait): AMC is a strict subset
    // of All, so the filtered count changes; and any transient loading skeleton
    // must clear before we measure the real, settled table.
    await expect(filteredCount).not.toHaveText(initialCount);
    await expect(
      page.locator('[role="status"][aria-label="Loading screener"]'),
    ).toHaveCount(0);
    await expect(headerCell).toBeVisible();

    const afterX = await headerCell.evaluate((el) => el.getBoundingClientRect().x);
    // Allow 1px of jitter for sub-pixel rounding; nothing more.
    expect(Math.abs(afterX - beforeX)).toBeLessThanOrEqual(1);
  });

  test('sorting wires up to URL params', async ({ page }) => {
    // The screener stores sort state in `?sort=` / `?dir=` query params.
    // Asserting against the URL is more reliable than comparing visible
    // top-row tickers: GTLS happens to top both the default `hist_edge
    // desc` order AND the date ASC order, so a row-content diff
    // produced false negatives.

    // Default: hist_edge desc (no `?sort=` until user clicks).
    await page.getByRole('button', { name: /^Date/i }).first().click();
    await expect(page).toHaveURL(/sort=date/);
    await expect(page).toHaveURL(/dir=asc/);

    // Second click on the same column flips direction.
    await page.getByRole('button', { name: /^Date/i }).first().click();
    await expect(page).toHaveURL(/sort=date/);
    await expect(page).toHaveURL(/dir=desc/);
  });
});
