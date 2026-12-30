import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import type { SymbolDetail } from "../app/(public)/[symbol]/symbolPageTypes";
import type { CalendarReference } from "../lib/calendarReference";

function forecastFixtureSymbol(): string | null {
  const symbolsDir = path.resolve(__dirname, "..", "public", "symbols");
  const fixture = fs.readdirSync(symbolsDir).find((filename) => {
    if (!filename.endsWith(".json")) return false;
    const payload = JSON.parse(
      fs.readFileSync(path.join(symbolsDir, filename), "utf8"),
    ) as Partial<SymbolDetail>;
    const forecast = payload.expected_move;
    // Stored quantiles can outlive publication eligibility. This dashboard
    // case needs an available model and straddle to render exceedance.
    return (
      forecast?.ml_publication_status !== "held" &&
      [
        payload.spot_price,
        forecast?.em_ml_pct,
        forecast?.p10,
        forecast?.p50,
        forecast?.p90,
        forecast?.straddle_pct,
      ].every((value) => typeof value === "number" && Number.isFinite(value) && value > 0) &&
      (payload.straddle_features?.length ?? 0) > 0 &&
      (payload.earnings_history?.length ?? 0) >= 2
    );
  });
  return fixture?.replace(/\.json$/, "") ?? null;
}

test("adding a saved ticker and retrying a lost response never remove it", async ({ page }) => {
  const symbol = forecastFixtureSymbol();
  if (!symbol) throw new Error("Missing ticker fixture");
  const writes: string[] = [];
  await page.route("**/api/watchlist**", (route) => {
    const method = route.request().method();
    if (method !== "GET") writes.push(method);
    if (method === "POST" && writes.length === 1) return route.abort();
    return route.fulfill({ json: { symbols: method === "DELETE" ? [] : [symbol] } });
  });

  await page.goto(`/${symbol}`);
  const add = page.getByTitle("Add to watchlist");
  await add.click();
  await expect(page.getByText("Watchlist update failed. Try again.")).toBeVisible();
  await add.click();
  const remove = page.getByTitle("Remove from watchlist");
  await expect(remove).toBeVisible();
  expect(writes).toEqual(["POST", "POST"]);
  await remove.click();
  await expect(add).toBeVisible();
  expect(writes).toEqual(["POST", "POST", "DELETE"]);
});

test("a cached price keeps its date on narrow screens until its own quote refreshes", async ({ page }) => {
  const symbol = forecastFixtureSymbol();
  if (!symbol) throw new Error("Missing ticker fixture");
  await page.setViewportSize({ width: 320, height: 800 });
  const now = new Date("2026-12-22T15:30:00Z");
  await page.clock.setFixedTime(now);
  let fresh = false;
  await page.route("**/api/stocks/batch-price?*", (route) => route.fulfill({ json: {
    updated: now.toISOString(), marketOpen: true, quoteRefreshActive: true, pending: fresh ? 0 : 1,
    data: [{
      symbol, price: 44, previousClose: 40, change: 4, changePct: 0.1,
      source: "finnhub", session: "regular",
      quoteCloseDate: fresh ? null : "2026-12-18",
      quoteUpdatedAt: fresh ? now.getTime() : Date.parse("2026-12-18T20:57:00Z"),
    }],
  } }));
  await page.goto(`/${symbol}`);
  const quote = page.locator(".qv-detail-quote");
  await expect(quote).toContainText("Close · 2026-12-18");
  expect(await quote.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  fresh = true;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(quote).toContainText("Live ·");
});

function unseededSymbol() {
  // A known ticker without seeded research loads its payload in the browser,
  // so the fixture exercises the real page without changing the release on disk.
  const publicDir = path.resolve(__dirname, "..", "public");
  const names = JSON.parse(fs.readFileSync(path.join(publicDir, "ticker-names.json"), "utf8"));
  const calendar: CalendarReference = JSON.parse(fs.readFileSync(path.join(publicDir, "calendar-reference.json"), "utf8"));
  const seededTickers = new Set(calendar.events.map((event) => event.ticker));
  const symbol = Object.keys(names).find((ticker) =>
    /^[A-Z]{1,5}$/.test(ticker) && !seededTickers.has(ticker) &&
    !fs.existsSync(path.join(publicDir, "symbols", `${ticker}.json`)),
  );
  if (!symbol) throw new Error("The ticker fixture needs a listed symbol without seeded research or calendar data");
  return symbol;
}

test("a quote refresh moves the price but keeps the original forecast bounds", async ({ page }) => {
  const symbol = unseededSymbol();
  await page.clock.setFixedTime(new Date("2026-12-22T15:30:00Z"));
  await page.route(`**/symbols/${symbol}.json`, (route) => route.fulfill({ json: {
    symbol, as_of_date: "2026-12-18", spot_price: 122, straddle_features: [],
    expected_move: {
      earnings_date: "2026-12-14", timing: "amc", forecast_frozen: true,
      em_ml_pct: 0.201323, ml_snapshot_date: "2026-12-11", straddle_pct: 0.16,
      as_of_date: "2026-12-11", spot_price: 99, spot_price_as_of: "2026-12-11", spot_price_source: "eod_close",
    },
  } satisfies SymbolDetail }));
  let price = 122;
  await page.route("**/api/stocks/batch-price?*", (route) => route.fulfill({ json: {
    data: [{ symbol, price, previousClose: 122 }], pending: 0, marketOpen: false,
  } }));
  await page.goto(`/${symbol}`);
  const quote = page.locator(".qv-detail-quote");
  const range = page.getByText("That is $79.07 to $118.93 after the report.");
  await expect(quote).toContainText("$122.00");
  await expect(range).toBeVisible();
  await expect(page.getByText("Saved on Fri, Dec 11, before the report.")).toBeVisible();
  price = 130;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(quote).toContainText("$130.00");
  await expect(range).toBeVisible();
  await expect(page.getByText(/around \$99\.00 spot/)).toBeVisible();
});

test("a same-date change from before open to after close retires the ticker forecast and live requests", async ({
  page, baseURL,
}) => {
  const symbol = unseededSymbol();
  const today = "2026-05-26";
  const earningsDate = "2026-05-27";
  await page.clock.setFixedTime(new Date(`${today}T16:00:00Z`));
  await page.addInitScript(() => sessionStorage.setItem("quantiv:splash:played", "1"));
  const origin = new URL(baseURL!).origin;
  await page.route((url) => url.origin !== origin, (route) => route.abort());
  await page.route(`**/symbols/${symbol}.json`, (route) => route.fulfill({ json: {
    symbol, as_of_date: today, spot_price: 100, straddle_features: [],
    next_earnings: earningsDate, next_earnings_timing: "before_market_open",
    expected_move: {
      earnings_date: earningsDate, timing: "bmo", em_ml_pct: 0.123, model_horizon: 1,
      ml_publication_status: "eligible", p10: 0.02, p50: 0.10, p90: 0.20,
    },
  } satisfies SymbolDetail }));
  await page.route("**/api/stocks/intraday?*", (route) => route.fulfill({ json: { bars: [] } }));
  await page.route("**/api/stocks/batch-price?*", (route) => route.fulfill({ json: {
    data: [], pending: 0, marketOpen: false, quoteRefreshActive: false,
  } }));
  let predictions = 0;
  await page.route("**/api/ml/predict", (route) => {
    predictions += 1;
    return route.fulfill({ status: 404, json: {} });
  });

  // Deliver the corrected calendar while the user has spot-updated mode active.
  let publishCorrection!: () => void;
  const correction = new Promise<void>((resolve) => { publishCorrection = resolve; });
  await page.route("**/calendar-reference.json", async (route) => {
    await correction;
    await route.fulfill({ json: {
      schema: "quantiv.calendar-reference.v1", release_id: "corrected",
      window: { start: today, end: earningsDate },
      events: [{ ticker: symbol, earnings_date: earningsDate, timing: "after_market_close" }],
    } satisfies CalendarReference });
  });

  try {
    await page.goto(`/${symbol}`, { waitUntil: "domcontentloaded" });
    await expect(page.getByText(/before the open$/)).toBeVisible();
    await expect(page.locator(".qv-detail-em")).toHaveText("±12.3%");
    await Promise.all([
      page.waitForResponse("**/api/ml/predict"),
      page.getByRole("tab", { name: "Spot-updated" }).click(),
    ]);
    expect(predictions).toBe(1);
  } finally {
    publishCorrection();
  }

  await expect(page.getByText(/after the close$/)).toBeVisible();
  await expect(page.locator(".qv-detail-em")).toHaveText("Unavailable");
  await expect(page.getByRole("tablist", { name: "Forecast input mode" })).toHaveCount(0);

  // Refocusing normally rescores after 30 seconds. Stock quotes can still refresh.
  await page.clock.setFixedTime(new Date(`${today}T16:01:00Z`));
  await Promise.all([
    page.waitForResponse("**/api/stocks/batch-price?*"),
    page.evaluate(() => { window.dispatchEvent(new Event("focus")); }),
  ]);
  expect(predictions).toBe(1);
});

test("ticker dashboard leads with past reports, then the model comparison and option detail", async ({
  page,
}) => {
  const symbol = forecastFixtureSymbol();
  test.skip(
    symbol == null,
    "No committed ticker fixture includes an available model and straddle comparison",
  );

  await page.goto(`/${symbol}`, { waitUntil: "domcontentloaded" });

  const comparison = page.getByRole("heading", {
    name: "Market, model and history",
  });
  const termTitle = /^Implied move by expiration/;
  const termStructure = page.getByRole("heading", { name: termTitle });
  const historyTitle = /^(What options implied, and what|How far) /;
  const history = page.getByRole("heading", { name: historyTitle });

  await expect(comparison).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/Chance of beating the straddle [≈≥≤]\d+%/)).toBeVisible();
  await expect(termStructure).toBeVisible();
  await expect(history).toBeVisible();

  const headingOrder = await page.locator("h2, h3").allTextContents();
  const comparisonIndex = headingOrder.indexOf("Market, model and history");
  const termStructureIndex = headingOrder.findIndex((heading) => termTitle.test(heading));
  const historyIndex = headingOrder.findIndex((heading) => historyTitle.test(heading));

  expect(historyIndex).toBeGreaterThanOrEqual(0);
  expect(comparisonIndex).toBeGreaterThan(historyIndex);
  expect(termStructureIndex).toBeGreaterThan(comparisonIndex);
  await expect(
    page.getByRole("region", {
      name: "Research snapshot and forecast validation",
    }),
  ).toBeVisible();
  await expect(page.getByText("Probability density around spot")).toHaveCount(0);
  await expect(page.getByText("Expected move comparison")).toHaveCount(0);
  await expect(page.getByText("Event lens")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Export .* event study as CSV/ })).toBeVisible();

  await expect(page.locator(".qv-evidence-strip")).toHaveCount(0);
  await expect(page.getByText("Decision evidence")).toHaveCount(0);
});

test("the summary counts reports inside the implied range from the published history", async ({ page }) => {
  const symbols = path.resolve(__dirname, "..", "public", "symbols");
  const aapl: SymbolDetail = JSON.parse(fs.readFileSync(path.join(symbols, "AAPL.json"), "utf8"));
  const reports = (aapl.earnings_history ?? []).filter((row) => row.actual != null).slice(0, 12);
  const priced = reports.filter((row) => row.implied != null);
  const inside = priced.filter((row) => Math.abs(row.actual!) <= Math.abs(row.implied!)).length;

  await page.goto("/AAPL");
  const summary = page.getByRole("region", { name: "Expected move" });
  await expect(summary).toContainText(`${inside} of ${priced.length === reports.length ? "its last " : ""}${priced.length}`);
  await expect(page.getByRole("group", { name: "Earnings reports" }).getByRole("button")).toHaveCount(reports.length);

  // Greeks share the expiration table instead of repeating it.
  const table = page.getByRole("region", { name: "Implied move by expiration" });
  await expect(table.getByRole("columnheader", { name: "Range" })).toBeVisible();
  await page.getByRole("button", { name: "Show Greeks" }).click();
  await expect(table.getByRole("columnheader", { name: "Theta" })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "Range" })).toHaveCount(0);
});

for (const width of [1440, 768, 390, 320]) {
  test(`the ticker page has no sideways scroll at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/AAPL");
    await expect(page.getByRole("heading", { name: /What options implied/ })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}

test.describe("Event study selection", () => {
  test.use({ hasTouch: true });

  test("tap and keyboard focus reveal the selected report below the plot", async ({ page }) => {
    const symbol = forecastFixtureSymbol();
    test.skip(!symbol, "Needs an event study fixture");
    await page.setViewportSize({ width: 320, height: 820 });
    await page.goto(`/${symbol}`, { waitUntil: "domcontentloaded" });
    const plot = page.getByRole("group", { name: "Earnings reports" });
    const reports = plot.getByRole("button");
    const detail = page.getByRole("status", { name: "Selected report" });
    await expect(plot).toBeVisible();
    await reports.first().tap();
    const label = await reports.first().getAttribute("aria-label");
    const [year, month, day] = label!.slice(-10).split("-").map(Number);
    const date = new Date(year, month - 1, day).toLocaleDateString("en-US", { month: "short", day: "numeric" });
    await expect(detail).toContainText(`${date} ${year}`);
    await expect(reports.first()).toHaveAttribute("aria-pressed", "true");
    expect(await detail.evaluate((el) => el.getBoundingClientRect().right <= innerWidth)).toBe(true);
    expect((await detail.boundingBox())!.y).toBeGreaterThanOrEqual(
      await plot.evaluate((el) => el.getBoundingClientRect().bottom),
    );
    await reports.first().focus();
    await page.keyboard.press("Tab");
    await expect(reports.nth(1)).toBeFocused();
    await expect(reports.nth(1)).toHaveAttribute("aria-pressed", "true");
    await expect(detail).not.toContainText(`${date} ${year}`);
  });
});

test("About documents the platform-wide publication controls", async ({
  page,
}) => {
  // The page is ready for assertions at DOMContentLoaded. Waiting for the
  // browser's full `load` event also waits on non-critical third-party assets
  // and can exhaust Playwright's 30-second test budget on a cold CI runner.
  await page.goto("/about", { waitUntil: "domcontentloaded" });

  await expect(
    page.getByRole("heading", { name: "Validation before publication" }),
  ).toBeVisible({ timeout: 60_000 });
  await expect(
    page.getByRole("region", {
      name: "Publication controls walkthrough",
    }),
  ).toBeVisible();
  await expect(page.getByText("Observe", { exact: true })).toBeVisible();
  await expect(page.getByText("Reconcile", { exact: true })).toBeVisible();
  await expect(page.getByText("Verify", { exact: true })).toBeVisible();
  await expect(page.getByText("Publish", { exact: true })).toBeVisible();
  await expect(page.getByText("Fail closed.", { exact: true })).toBeVisible();
});
