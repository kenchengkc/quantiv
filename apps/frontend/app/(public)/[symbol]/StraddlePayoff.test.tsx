import { describe, expect, it } from 'vitest';
import { scenarioInputs, straddlePayoff } from './StraddlePayoff';
import { frozenForecastSpot } from './symbolPageUtils';

describe('scenarioInputs', () => {
  const frozen = {
    forecast_frozen: true, earnings_date: '2026-12-17', as_of_date: '2026-12-16',
    expiration: '2026-12-31', spot_price: 222.5, atm_strike: 222.5,
    spot_price_source: 'eod_close', spot_price_as_of: '2026-12-16',
    straddle_abs: 23.65, straddle_pct: 0.106292,
  };

  it('prices the reported event entirely from its saved snapshot', () => {
    const inputs = scenarioInputs(frozen, 240);
    expect(inputs).toEqual({ spot: 222.5, strike: 222.5, premium: 23.65, expectedMovePct: 0.106292 });
    const { spot, strike, premium, expectedMovePct } = inputs!;
    expect(straddlePayoff(spot * (1 + expectedMovePct), strike, premium)).toBeCloseTo(0, 3);
  });

  it('does not substitute current prices for incomplete or late evidence', () => {
    expect(scenarioInputs({ ...frozen, spot_price_source: null }, 240)).toBeNull();
    expect(scenarioInputs({ ...frozen, spot_price: null }, 240)).toBeNull();
    expect(scenarioInputs({ ...frozen, straddle_abs: null }, 240)).toBeNull();
    expect(scenarioInputs({ ...frozen, as_of_date: frozen.earnings_date }, 240)).toBeNull();
    expect(scenarioInputs({ ...frozen, expiration: null }, 240)).toBeNull();
  });

  it('only scales a frozen forecast with the close from that forecast session', () => {
    expect(frozenForecastSpot(frozen, frozen.as_of_date)).toBe(222.5);
    expect(frozenForecastSpot(frozen, '2026-12-15')).toBeNull();
    expect(frozenForecastSpot({ ...frozen, spot_price_source: null }, frozen.as_of_date)).toBeNull();
    expect(frozenForecastSpot({ ...frozen, spot_price_as_of: '2026-11-26' }, '2026-11-26')).toBeNull();
    expect(frozenForecastSpot({ ...frozen, spot_price: 0 }, frozen.as_of_date)).toBeNull();
  });

  it('still uses current spot for a pending event', () => {
    expect(scenarioInputs({ ...frozen, forecast_frozen: false }, 240)?.spot).toBe(240);
    expect(scenarioInputs({ ...frozen, forecast_frozen: false }, null)).toBeNull();
  });
});

describe('straddlePayoff', () => {
  it('loses the premium at the strike and breaks even one premium away', () => {
    expect(straddlePayoff(100, 100, 5)).toBe(-5);
    expect(straddlePayoff(95, 100, 5)).toBe(0);
    expect(straddlePayoff(105, 100, 5)).toBe(0);
    expect(straddlePayoff(115, 100, 5)).toBe(10);
  });
});
