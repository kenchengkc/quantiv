import { describe, expect, it } from 'vitest';
import { buildScenarioRows, scenarioInputs } from './ScenarioRiskPanel';

describe('scenarioInputs', () => {
  const frozen = {
    forecast_frozen: true, earnings_date: '2026-12-17', as_of_date: '2026-12-16',
    expiration: '2026-12-31', spot_price: 222.5, atm_strike: 222.5,
    straddle_abs: 23.65, straddle_pct: 0.106292,
  };

  it('prices the reported event entirely from its saved snapshot', () => {
    const inputs = scenarioInputs(frozen, 240);
    expect(inputs).toEqual({ spot: 222.5, strike: 222.5, premium: 23.65, expectedMovePct: 0.106292 });
    const rows = buildScenarioRows(inputs!.spot, inputs!.strike, inputs!.premium, inputs!.expectedMovePct);
    expect(Math.abs(rows[3].pnlPerContract)).toBeLessThan(0.01);
  });

  it('does not substitute current prices for incomplete or late evidence', () => {
    expect(scenarioInputs({ ...frozen, spot_price: null }, 240)).toBeNull();
    expect(scenarioInputs({ ...frozen, straddle_abs: null }, 240)).toBeNull();
    expect(scenarioInputs({ ...frozen, as_of_date: frozen.earnings_date }, 240)).toBeNull();
    expect(scenarioInputs({ ...frozen, expiration: null }, 240)).toBeNull();
  });

  it('still uses current spot for a pending event', () => {
    expect(scenarioInputs({ ...frozen, forecast_frozen: false }, 240)?.spot).toBe(240);
    expect(scenarioInputs({ ...frozen, forecast_frozen: false }, null)).toBeNull();
  });
});

describe('buildScenarioRows', () => {
  it('calculates contract P&L from intrinsic value less premium', () => {
    const rows = buildScenarioRows(100, 100, 5, 0.1);

    expect(rows).toHaveLength(5);
    expect(rows[2].pnlPerShare).toBe(-5);
    expect(rows[4].pnlPerContract).toBeCloseTo(1000, 8);
    expect(rows[0].pnlPerContract).toBeCloseTo(1000, 8);
  });

  it('rejects incomplete or non-positive scenario inputs', () => {
    expect(buildScenarioRows(100, 100, 5, 0)).toEqual([]);
    expect(buildScenarioRows(0, 100, 5, 0.1)).toEqual([]);
  });
});
