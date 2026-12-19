import { expect, test } from '@playwright/test';

test('research validation presents a clear evidence hierarchy', async ({ page }) => {
  await page.goto('/validation');

  await expect(
    page.getByRole('heading', { level: 1, name: /research validation/i }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: /does the model add information/i }),
  ).toBeVisible();
  await expect(page.getByText('Weighted error reduction')).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'Calibration', exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: /can new research publish/i }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: /how the result is earned/i }),
  ).toBeVisible();

  const horizonDetails = page.locator('details').filter({
    has: page.getByText('Performance by horizon', { exact: true }),
  });
  await expect(horizonDetails).not.toHaveAttribute('open', '');

  await expect(
    page.getByRole('heading', { name: 'Published forecast evidence' }),
  ).toHaveCount(0);
  await expect(
    page.getByRole('heading', { name: 'Validation protocol' }),
  ).toHaveCount(0);
});

test('each narrow horizon row keeps its cohort, improvement and range together', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto('/validation');
  const panel = page.locator('details').filter({
    has: page.getByText('Performance by horizon', { exact: true }),
  });
  await panel.locator('> summary').click();
  const table = panel.getByRole('table');
  const headers = await table.getByRole('columnheader').allTextContents();
  const rows = await table.locator('tbody tr').evaluateAll((rows) =>
    rows.map((row) => Array.from(row.querySelectorAll('td'), (cell) => cell.innerText)),
  );
  expect(rows.length).toBeGreaterThan(0);

  await page.setViewportSize({ width: 320, height: 820 });
  await expect(table).toBeHidden();
  const entries = panel.locator('details');
  await expect(entries).toHaveCount(rows.length);
  for (const index of [0, Math.min(1, rows.length - 1), rows.length - 1]) {
    const entry = entries.nth(index);
    const summary = entry.locator('summary');
    for (const label of ['Horizon', 'Cohort', 'Improvement', 'ML range']) {
      const column = headers.indexOf(label);
      if (column >= 0) await expect(summary).toContainText(rows[index][column]);
    }
    await summary.focus();
    await page.keyboard.press('Enter');
    await expect(entry.getByText('Model MAE', { exact: true })).toBeVisible();
    await expect(entry).toContainText(rows[index][headers.indexOf('Model MAE')]);
    expect(await entry.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    await summary.click();
    await expect(entry).not.toHaveAttribute('open', '');
  }
});

test('validation is a first-class primary navigation route', async ({ page }) => {
  await page.goto('/');

  const validationLink = page.getByRole('link', { name: 'Validation' }).first();
  await expect(validationLink).toBeVisible();
  await validationLink.click();

  await expect(page).toHaveURL(/\/validation$/);
  await expect(
    page.getByRole('heading', { level: 1, name: /research validation/i }),
  ).toBeVisible();
});
