import { test, expect, type Route } from '@playwright/test';
import { installCalendarReference } from './helpers/calendar-fixture';

/**
 * Earnings calendar (/) is public — no Clerk sign-in required.
 *
 * The first two tests verify the REALIZED-vs-LIVE *rendering logic* against
 * self-contained fixtures (inline week JSON + a pinned clock), so they are
 * deterministic regardless of when CI runs or how the committed data churns.
 * The last is a loose smoke test against the real build to catch data-shape /
 * render regressions without asserting on any specific dated reporter.
 */

// Pinned into the 2026-05-25 trading week. The calendar derives its default
// week from the real clock (mondayOf(new Date())); pinning makes "This week"
// deterministically 2026-05-25 so the fixtures below load by default.
const PINNED = new Date('2026-05-29T20:30:00Z'); // Fri 16:30 ET — IEX after-hours still live
const WEEK_START = '2026-05-25';
const WEEK_END = '2026-05-29';

type FixtureEvent = {
  ticker: string;
  earnings_date: string;
  timing: string;
  em_straddle_pct?: number | null;
  em_iv_pct?: number | null;
  em_ml_pct?: number | null;
  p25?: number | null;
  p75?: number | null;
  realized_move_pct?: number | null;
};

function weekPayload(events: FixtureEvent[]) {
  return {
    metadata: { as_of_date: WEEK_END, method: 'fixture' },
    window: { start: WEEK_START, end: WEEK_END },
    events,
  };
}

/** Serve the inline week fixture for every weeks/weekly request; keep a valid
 *  (empty) manifest so anything that reads it doesn't choke. */
async function routeWeeks(route: Route, events: FixtureEvent[]) {
  const url = route.request().url();
  if (url.includes('manifest')) {
    await route.fulfill({
      json: { current_week: WEEK_START, as_of_date: WEEK_END, weeks: [] },
    });
    return;
  }
  await route.fulfill({ json: weekPayload(events) });
}

async function installWeekFixture(
  page: import('@playwright/test').Page,
  events: FixtureEvent[],
) {
  await page.clock.setFixedTime(PINNED);
  await page.route('**/weeks/*.json', (route) => routeWeeks(route, events));
  await page.route('**/weekly.json', (route) => routeWeeks(route, events));
  await installCalendarReference(page, weekPayload(events));
}

test.describe('earnings calendar reaction labels', () => {
  test('renders REALIZED with the close-to-close move for a past reporter', async ({
    page,
  }) => {
    // AZO reported 05-27 AMC → realization window completes 05-28 close, which
    // is before the pinned 05-29, so the row must read REALIZED (-8.99%).
    await installWeekFixture(page, [
      {
        ticker: 'AZO',
        earnings_date: '2026-05-27',
        timing: 'after_market_close',
        em_straddle_pct: 0.05,
        realized_move_pct: -0.0899,
      },
    ]);

    await page.goto('/');
    await expect(page.locator('.qv-calendar-shell')).toBeVisible({ timeout: 60_000 });
    await page.getByRole('button', { name: 'All' }).click();
    await page.waitForTimeout(1_000);

    await expect(page.getByText(/^REALIZED$/).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/^LIVE$/)).toHaveCount(0);
    await expect(page.getByRole('link', { name: /AZO/i }).first()).toContainText('8.99%');
  });

  test('renders LIVE from a live quote for a not-yet-realized reporter', async ({
    page,
  }) => {
    // ZZZ reports 05-29 AMC → window completes on the next trading day (06-01),
    // after the pinned 05-29, so it is still live and should read LIVE.
    await installWeekFixture(page, [
      {
        ticker: 'ZZZ',
        earnings_date: '2026-05-29',
        timing: 'after_market_close',
        em_straddle_pct: 0.05,
        realized_move_pct: null,
      },
    ]);
    await page.route('**/api/stocks/batch-price*', async (route) => {
      const symbols = (new URL(route.request().url()).searchParams.get('symbols') ?? '')
        .split(',')
        .filter(Boolean);
      await route.fulfill({
        json: {
          updated: PINNED.toISOString(),
          source: 'finnhub',
          session: 'afterhours',
          marketOpen: false,
          quoteRefreshActive: true,
          pending: 0,
          data: symbols.map((symbol) => ({
            symbol,
            price: 110,
            previousClose: 100,
            change: 10,
            changePct: 0.1,
            session: 'afterhours',
            quoteUpdatedAt: PINNED.getTime(),
          })),
        },
      });
    });

    await page.goto('/');
    await expect(page.locator('.qv-calendar-shell')).toBeVisible({ timeout: 60_000 });
    await page.getByRole('button', { name: 'All' }).click();
    await page.waitForTimeout(2_000);

    await expect(page.getByText(/^LIVE$/).first()).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/^REALIZED$/)).toHaveCount(0);
    await expect(page.getByRole('link', { name: /ZZZ/i }).first()).toBeVisible();
  });

  test('keeps BMO and AMC closing moves after midnight until newer data arrives', async ({ page }) => {
    await installWeekFixture(page, [
      { ticker: 'CTAS', earnings_date: '2026-05-28', timing: 'before_market_open', em_ml_pct: 0.044 },
      { ticker: 'KBH', earnings_date: '2026-05-27', timing: 'after_market_close', em_ml_pct: 0.045 },
      { ticker: 'GIS', earnings_date: '2026-05-28', timing: 'before_market_open', em_ml_pct: 0.04 },
    ]);
    await page.clock.setFixedTime(new Date('2026-05-29T04:47:00Z'));
    let nextSession = false;
    await page.route('**/api/stocks/batch-price*', (route) => route.fulfill({
      json: {
        // A batch timestamp cannot establish which session each quote belongs to.
        updated: '2026-05-29T04:40:00Z', marketOpen: false, quoteRefreshActive: false, pending: 0,
        data: [
          { symbol: 'CTAS', price: 192.03, change: -6.77, changePct: nextSession ? 0.02 : -0.0340543,
            quoteCloseDate: nextSession ? null : '2026-05-28' },
          { symbol: 'KBH', price: 110, change: 10, changePct: 0.1, quoteCloseDate: '2026-05-28',
            realizedMovePct: nextSession ? 0.09 : null, realizedDate: nextSession ? '2026-05-27' : null },
          { symbol: 'GIS', price: 35.82, change: 0.37, changePct: 0.0104 },
        ],
      },
    }));
    await page.goto('/');
    await expect(page.locator('.qv-calendar-shell')).toBeVisible({ timeout: 60_000 });
    await page.getByRole('button', { name: 'All', exact: true }).click();
    const bmo = page.getByRole('link', { name: /CTAS/i }).first();
    const amc = page.getByRole('link', { name: /KBH/i }).first();
    await expect(bmo).toContainText('3.41%CLOSE');
    await expect(amc).toContainText('10.00%CLOSE');
    await expect(page.getByRole('link', { name: /GIS/i }).first()).not.toContainText('CLOSE');

    // A subsequent refresh must replace provenance along with the percentage;
    // otherwise a new daily move could inherit yesterday's closing-session tag.
    nextSession = true;
    await page.clock.setFixedTime(new Date('2026-05-29T14:00:00Z'));
    const refreshed = page.waitForResponse('**/api/stocks/batch-price*');
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await refreshed;
    await expect(bmo).not.toContainText('CLOSE');
    await expect(bmo).not.toContainText('2.00%');
    await expect(amc).toContainText('9.00%REALIZED');
  });

  test('headline prefers the ML forecast over options when both exist', async ({
    page,
  }) => {
    // CALB has both a strict options-implied move (±13%) and an ML move (±7%).
    // Product display policy is ML first, so the calendar headline must
    // show the ML number. The options-implied estimate remains available as secondary
    // evidence in the hover breakdown.
    await installWeekFixture(page, [
      {
        ticker: 'CALB',
        earnings_date: '2026-05-28',
        timing: 'before_market_open',
        em_straddle_pct: 0.13,
        em_ml_pct: 0.07,
        p25: 0.04,
        p75: 0.11,
        realized_move_pct: null,
      },
    ]);

    await page.goto('/');
    await expect(page.locator('.qv-calendar-shell')).toBeVisible({ timeout: 60_000 });
    await page.getByRole('button', { name: 'All' }).click();
    await page.waitForTimeout(1_000);

    const row = page.getByRole('link', { name: /CALB/i }).first();
    await expect(row).toContainText('7.0%');
    await expect(row).toContainText('4.0–11.0%'); // ML p25–p75 band follows the ML headline
    await expect(row).not.toContainText('IV forecast');
    await expect(row).not.toContainText('ML forecast'); // method labels stay in hover only

    const move = row.locator('[data-calendar-move]');
    await move.hover();
    const tooltip = page.getByRole('tooltip', { name: 'Expected move breakdown' });
    await expect(tooltip).toContainText('Straddle implied');
    await expect(tooltip).toContainText('13.0%');
    await expect(tooltip).toContainText('ML forecast');
    await expect(tooltip).toContainText('7.0%');
    await expect(tooltip).not.toContainText('Historical median');
  });

  test('smoke: real calendar renders the shell and week navigation', async ({ page }) => {
    // No mocks: exercises the real build output. Intentionally asserts nothing
    // about specific tickers, dates, values, or reaction labels (those depend
    // on the live clock + data churn and are covered deterministically above),
    // so it only fails on a genuinely broken build or render.
    await page.goto('/');
    await expect(page.locator('.qv-calendar-shell')).toBeVisible({ timeout: 60_000 });
    await expect(page.getByRole('button', { name: 'This week' })).toBeVisible();
    await page.getByRole('button', { name: 'All' }).click();
    await page.waitForTimeout(2_000);
    await page.screenshot({
      path: 'test-results/earnings-reaction/calendar-smoke.png',
      fullPage: true,
    });
  });
});
