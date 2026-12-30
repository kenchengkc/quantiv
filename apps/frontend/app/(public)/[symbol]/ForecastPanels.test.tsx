import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import { expect, it, vi } from 'vitest';
import { buildTermRows, TermFan } from './ForecastPanels';

it('keeps the premium and Greeks when an expiry lacks the stock close', () => {
  const quote = {
    expiration: '2027-01-15', dte: 28, atm_iv: 0.41, atm_strike: 100,
    atm_call_iv: null, atm_put_iv: null, straddle_mid: 12.5,
    em_straddle: 12.5, em_straddle_pct: null, em_iv: null, em_iv_pct: null,
    call_delta: 0.52, call_gamma: null, call_theta: null, call_vega: null,
  };
  const rows = buildTermRows([
    quote,
    { ...quote, expiration: '2027-01-08', dte: 21, straddle_mid: 8, em_straddle_pct: 0.08 },
  ], quote.expiration);
  expect(rows[1]).toMatchObject({ straddle: 12.5, delta: 0.52, isEarnings: true, emPct: null });

  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    flushSync(() => root.render(<TermFan rows={rows} spot={null} />));
    expect(container.textContent).toContain('Straddle premium at each expiry');
    const labels = container.querySelector('#fan-area')?.closest('svg')?.textContent;
    expect(labels).toContain('+$12.50');
    expect(labels).toContain('-$12.50');
    expect(labels).not.toContain('%');
  } finally {
    root.unmount();
    vi.unstubAllGlobals();
  }
});
