import { expect, test } from '@playwright/test';
import { installCalendarReference } from './helpers/calendar-fixture';

const week = {
  metadata: { as_of_date: '2026-12-28', method: 'fixture' },
  window: { start: '2026-12-28', end: '2027-01-01' },
  events: ['BAH', 'WHR'].map((ticker) => ({
    ticker, earnings_date: '2026-12-31', timing: 'before_market_open',
    display_forecast_pct: 0.078, display_forecast_method: 'options_math',
    ml_publication_status: 'held',
  })),
};

// 08:00 on December 30 in Taipei is still the evening of December 29 in New York.
test.use({ timezoneId: 'Asia/Taipei' });

test('a week without popular names opens on every report, using New York dates', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-30T00:00:00Z'));
  await page.addInitScript(() => sessionStorage.setItem('quantiv:splash:played', '1'));
  await page.route('**/weeks/*.json', (route) => route.fulfill({ json: week }));
  await page.route('**/weekly.json', (route) => route.fulfill({ json: week }));
  await page.route('**/api/stocks/batch-price*', (route) => route.fulfill({
    json: { marketOpen: false, quoteRefreshActive: false, pending: 0, data: [] },
  }));
  await installCalendarReference(page, week);

  await page.goto('/');
  const calendar = page.locator('.qv-calendar-shell');
  await expect(calendar.locator('a[href="/WHR"]')).toBeVisible();
  await expect(calendar.getByText('Tuesday \u00b7 Today')).toBeVisible();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('December 28, 2026 \u2013 January 1, 2027');
  await expect(page.getByText('19:00 EST').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'All', exact: true })).toHaveAttribute('aria-pressed', 'true');

  await page.getByRole('button', { name: 'Popular', exact: true }).click();
  await expect(page.getByText('No reports in this group this week.')).toBeVisible();
  await page.getByRole('button', { name: 'Show all 2 reports' }).click();
  await expect(calendar.locator('a[href="/BAH"]')).toBeVisible();
  await expect(page).toHaveURL(/filter=all/);
});
