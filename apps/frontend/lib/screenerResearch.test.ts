import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  applyScreenerResearchQuery,
  canonicalScreenerQuery,
  parseScreenerResearchQuery,
  type ResearchScreenerEvent,
} from './screenerResearch';

const rows: ResearchScreenerEvent[] = [
  {
    ticker: 'AAPL',
    earnings_date: '2026-10-29',
    timing: 'after_market_close',
    spot_price: 200,
    em_method: 'ml_lightgbm',
    ml_publication_status: 'eligible',
    em_straddle_pct: 0.08,
    em_ml_pct: 0.06,
    display_forecast_pct: 0.06,
    display_forecast_method: 'ml',
    hist_move_avg_4q: 0.05,
    iv_rank: 0.8,
    p10: 0.02,
    p90: 0.09,
  },
  {
    ticker: 'MSFT',
    earnings_date: '2026-10-28',
    timing: 'before_market_open',
    spot_price: 300,
    em_method: 'ml_lightgbm',
    ml_publication_status: 'eligible',
    em_straddle_pct: 0.11,
    em_ml_pct: 0.09,
    display_forecast_pct: 0.09,
    display_forecast_method: 'ml',
    hist_move_avg_4q: 0.10,
    iv_rank: 0.2,
    p10: 0.02,
    p90: 0.12,
  },
  {
    ticker: 'LOWP',
    earnings_date: '2026-10-30',
    timing: 'after_market_close',
    spot_price: 8,
    em_method: 'options_math',
    em_straddle_pct: 0.15,
    display_forecast_pct: 0.15,
    display_forecast_method: 'options_math',
    hist_move_avg_4q: 0.05,
    iv_rank: 0.5,
  },
];

describe('screener research query', () => {
  beforeEach(() => { vi.useFakeTimers({ now: new Date('2026-10-29T01:00:00Z') }); });
  afterEach(() => { vi.useRealTimers(); });

  it('counts from the New York market date and keeps snapshot lead times intact', () => {
    const query = parseScreenerResearchQuery(new URLSearchParams('sort=dte&dir=asc'));
    const result = applyScreenerResearchQuery([
      { ...rows[0], lead_time_days: 1 },
      { ...rows[1], lead_time_days: 7 },
      { ...rows[0], earnings_date: '2026-10-27' },
      { ...rows[1], ticker: 'REPORTED', eps_actual: 0 },
    ], query);
    expect(result.map(row => [row.ticker, row.days_to_earnings, row.lead_time_days]))
      .toEqual([['MSFT', 0, 7], ['AAPL', 1, 1]]);
  });

  it('includes past dates and same-day results in history, including a flat reaction', () => {
    const query = parseScreenerResearchQuery(new URLSearchParams('view=past&sort=realized'));
    const result = applyScreenerResearchQuery([
      ...rows,
      { ...rows[0], earnings_date: '2026-10-27' },
      { ...rows[1], ticker: 'FLAT', realized_move_pct: 0 },
    ], query);
    expect(result.map(row => [row.ticker, row.days_to_earnings])).toEqual([['FLAT', null], ['AAPL', null]]);
  });

  it('normalizes URL state into one canonical contract', () => {
    const params = new URLSearchParams(
      'q=aap&sp500=1&minSpot=25&timing=amc&ml=1&preset=rich_vol&sort=edge&dir=asc',
    );
    const query = parseScreenerResearchQuery(params);

    expect(query).toEqual({
      view: 'upcoming',
      q: 'AAP',
      sp500: true,
      minSpot: 25,
      timing: 'amc',
      mlOnly: true,
      preset: 'rich_vol',
      sort: 'edge',
      dir: 'asc',
    });
    expect(canonicalScreenerQuery(query)).toEqual({
      view: 'upcoming',
      q: 'AAP',
      sp500: true,
      min_spot: 25,
      timing: 'amc',
      ml_only: true,
      preset: 'rich_vol',
      sort: 'edge',
      direction: 'asc',
    });
  });

  it('matches the screener rich-vol and ML filter semantics', () => {
    const query = parseScreenerResearchQuery(
      new URLSearchParams('ml=1&preset=rich_vol&sort=hist_edge&dir=desc'),
    );
    const result = applyScreenerResearchQuery(rows, query);

    expect(result.map((row) => row.ticker)).toEqual(['AAPL']);
  });

  it('applies the same default min-spot floor as the product', () => {
    const query = parseScreenerResearchQuery(new URLSearchParams('sort=date&dir=asc'));
    const result = applyScreenerResearchQuery(rows, query);

    expect(result.map((row) => row.ticker)).toEqual(['MSFT', 'AAPL']);
  });

  it('includes large historical fallbacks while excluding subthreshold ML', () => {
    const displayDriven: ResearchScreenerEvent[] = [
      {
        ...rows[0],
        ticker: 'HIST',
        em_method: null,
        em_ml_pct: null,
        em_straddle_pct: null,
        display_forecast_pct: 0.12,
        display_forecast_method: 'historical',
      },
      {
        ...rows[1],
        ticker: 'STRICT',
        em_straddle_pct: 0.14,
        display_forecast_pct: 0.07,
        display_forecast_method: 'ml',
      },
    ];
    const query = parseScreenerResearchQuery(
      new URLSearchParams('preset=big_movers&sort=straddle&dir=desc'),
    );

    expect(applyScreenerResearchQuery(displayDriven, query).map((row) => row.ticker)).toEqual(['HIST']);
  });

  it('admits eligible ML and large option fallbacks into big movers', () => {
    const legacyRows: ResearchScreenerEvent[] = [
      {
        ...rows[0],
        ticker: 'LEGACYML',
        display_forecast_pct: undefined,
        display_forecast_method: undefined,
        em_ml_pct: 0.12,
        em_straddle_pct: 0.14,
      },
      {
        ...rows[1],
        ticker: 'LEGACYOPT',
        display_forecast_pct: undefined,
        display_forecast_method: undefined,
        em_ml_pct: null,
        em_straddle_pct: 0.11,
      },
    ];
    const query = parseScreenerResearchQuery(
      new URLSearchParams('preset=big_movers&sort=straddle&dir=desc'),
    );

    expect(applyScreenerResearchQuery(legacyRows, query).map((row) => row.ticker)).toEqual([
      'LEGACYML', 'LEGACYOPT',
    ]);
  });

  it('uses deterministic ticker tie-breaking', () => {
    const tied = [
      { ...rows[0], ticker: 'ZZZ', em_straddle_pct: 0.08, em_ml_pct: 0.06 },
      { ...rows[0], ticker: 'AAA', em_straddle_pct: 0.08, em_ml_pct: 0.06 },
    ];
    const query = parseScreenerResearchQuery(
      new URLSearchParams('sort=edge&dir=desc'),
    );

    expect(applyScreenerResearchQuery(tied, query).map((row) => row.ticker)).toEqual([
      'AAA',
      'ZZZ',
    ]);
  });
});
