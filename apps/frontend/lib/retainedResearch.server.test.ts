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

it('never borrows a later closing price for an earlier option observation', () => {
  const earlier = { ...aaon, implied_as_of: '2026-11-06' };
  expect(researchReports([earlier], 'source-level-v2')).toEqual([]);
  expect(researchReports([earlier], 'source-level-v3')).toEqual([earlier]);
});

it('recovers a retained ticker price using the same-day raw close, even without history', async () => {
  vi.resetModules();
  const detail = { symbol: 'AAON', as_of_date: '2026-11-10', spot_price: 70, straddle_features: [{ atm_strike: 70 }] };
  vi.doMock('./researchSnapshot.server', () => ({
    readPublicJson: (name: string) => name === 'symbols' ? { ...detail } : { source, events: [aaon] },
  }));
  const { readSymbolResearch } = await import('./retainedResearch.server');
  expect(readSymbolResearch('AAON')?.spot_price).toBe(75.01);
  detail.as_of_date = '2026-11-12';
  expect(readSymbolResearch('AAON')?.spot_price).toBeNull();
  vi.doUnmock('./researchSnapshot.server');
});
