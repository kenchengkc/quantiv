import { expect, it, vi } from 'vitest';
import { legacyFiscalPeriod } from './legacyFiscalPeriod.server';

it.each([
  ['AAPL', '2026-07-30', 2026, 'Q2', 2026, 'Q3'],
  ['MSFT', '2026-10-28', null, null, 2027, 'Q1'],
  ['DG', '2026-03-12', null, null, 2025, 'Q4'],
  ['TEST', '2026-01-15', 2026, 'Q1', 2025, 'Q4'],
  ['NKE', '2026-12-17', 2027, 'Q2', 2027, 'Q2'],
] as const)('resolves legacy %s reports on %s', (ticker, date, fiscal_year, fiscal_q, year, quarter) => {
  expect(legacyFiscalPeriod({ ticker, date, fiscal_year, fiscal_q }))
    .toEqual({ fiscal_year: year, fiscal_q: quarter });
});

it.each(['source-level-v1', 'source-level-v2'])('aligns retained symbol history with %s', async (version) => {
  vi.resetModules();
  const event = { ticker: 'AAPL', date: '2026-07-30', fiscal_year: 2026,
    fiscal_q: version === 'source-level-v1' ? 'Q2' : 'Q3' };
  vi.doMock('./researchSnapshot.server', () => ({
    readPublicJson: (path: string) => path === 'symbols'
      ? { earnings_history: [{ date: event.date, q: 'Q2 26' }] }
      : { source: { transformation_version: version }, events: [event] },
  }));
  const { readSymbolResearch } = await import('./legacyFiscalPeriod.server');
  expect(readSymbolResearch('AAPL')?.earnings_history).toEqual([
    { date: event.date, q: 'Q3 26', fiscal_year: 2026, fiscal_q: 'Q3' },
  ]);
  vi.doUnmock('./researchSnapshot.server');
});
