import { expect, it, vi } from 'vitest';
import { researchReports } from './retainedResearch.server';
import type { CohortEvent } from './researchCohort';

const source = { transformation_version: 'source-level-v1' };
const aaon: CohortEvent = {
  timing: 'amc', fiscal_q: 'Q3', actual: 0.193097, edge: 0.007383, ratio: 1.04,
  implied_expiration: '2026-12-18', implied_dte: 39, implied_lead_days: 0, implied_atm_iv: 1.26,
  implied_quality_status: 'decision_eligible_eod', eps_surprise_pct: null, rev_surprise_pct: null,
  ticker: 'AAON', date: '2026-11-09', implied_as_of: '2026-11-09', implied_straddle_abs: 13,
  implied_atm_strike: 70, implied: 0.185714, realized_abs: 0.193097, outside_implied: true,
  realized_window: { pre_date: '2026-11-09', pre_price: 62.87, post_date: '2026-11-10', post_price_raw: 75.01 },
};

it('uses the observation-day close and updates every dependent statistic', () => {
  const [row] = researchReports([aaon], source.transformation_version);
  expect(row).toMatchObject({ implied: 0.206776, outside_implied: false, implied_atm_strike: 70 });
  expect(row.edge).toBeCloseTo(-0.013679);
  expect(row.ratio).toBeCloseTo(0.933844, 4);
  expect(aaon.implied).toBe(0.185714);
});

it.each(['2024-02-19', '2024-02-18'])('rejects closed dates even with a matching price on %s', (day) => {
  const event = { ...aaon, implied_as_of: day, realized_window: { ...aaon.realized_window!, pre_date: day } };
  expect(researchReports([event], 'source-level-v1')).toEqual([]);
  expect(researchReports([event], 'source-level-v3')).toEqual([]);
});

it('never borrows a later closing price for an earlier option observation', () => {
  const earlier = { ...aaon, implied_as_of: '2026-11-06' };
  expect(researchReports([earlier], 'source-level-v2')).toEqual([]);
  expect(researchReports([earlier], 'source-level-v3')).toEqual([earlier]);
});

it('removes holiday option evidence together while preserving independent results', async () => {
  vi.resetModules();
  const row = {
    date: '2024-02-20', actual: 0.032285, implied: 0.045882, implied_as_of: '2024-02-19',
    implied_quality_status: 'decision_eligible_eod', implied_atm_iv: 0.292,
    display_forecast_method: 'options_math', display_forecast_pct: 0.050691,
  };
  vi.doMock('./researchSnapshot.server', () => ({
    readPublicJson: (name: string) => name === 'symbols'
      ? { earnings_history: [row, { ...row, display_forecast_method: 'ml' }] }
      : { source, events: [] },
  }));
  const { readSymbolResearch } = await import('./retainedResearch.server');
  expect(readSymbolResearch('WMT')?.earnings_history).toMatchObject([
    { actual: 0.032285, implied: null, implied_quality_status: null, implied_atm_iv: null, display_forecast_pct: null },
    { display_forecast_method: 'ml', display_forecast_pct: 0.050691 },
  ]);
  vi.doUnmock('./researchSnapshot.server');
});

it('recovers a retained ticker price using the same-day raw close, even without history', async () => {
  vi.resetModules();
  const detail = {
    symbol: 'AAON', as_of_date: '2026-11-10', spot_price: 70, straddle_features: [{ atm_strike: 70 }],
    expected_move: {
      forecast_frozen: true, earnings_date: '2026-11-10', as_of_date: '2026-11-09',
      spot_price: 65, straddle_abs: 13, straddle_pct: 0.2, iv_pct: 0.18,
    },
  };
  vi.doMock('./researchSnapshot.server', () => ({
    readPublicJson: (name: string) => name === 'symbols' ? { ...detail } : { source, events: [aaon] },
  }));
  const { readSymbolResearch } = await import('./retainedResearch.server');
  expect(readSymbolResearch('AAON')?.spot_price).toBe(75.01);
  expect(readSymbolResearch('AAON')?.expected_move).toMatchObject({
    spot_price: 62.87, spot_price_as_of: '2026-11-09', spot_price_source: 'eod_close',
    straddle_pct: 0.206776, iv_pct: 0.18,
  });
  detail.as_of_date = '2026-11-12';
  expect(readSymbolResearch('AAON')?.spot_price).toBeNull();
  vi.doUnmock('./researchSnapshot.server');
});
