import { flushSync } from 'react-dom';
import { createRoot } from 'react-dom/client';
import { expect, it } from 'vitest';
import { buildTermRows, ExpirationTable } from './ExpirationTable';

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

  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    flushSync(() => root.render(<ExpirationTable rows={rows} spot={null} />));
    const cells = () => [...container.querySelectorAll('tbody tr')].map((row) => [...row.children].map((cell) => cell.textContent));
    expect(cells()[0]).toEqual(['Jan 8', '21', '41.0%', '\u00b18.0%', '\u2013', '$8.00']);
    expect(cells()[1]).toEqual(['Jan 15', '28', '41.0%', '\u2013', '\u2013', '$12.50']);
    flushSync(() => container.querySelector('button')!.click());
    expect(cells()[1]).toEqual(['Jan 15', '28', '41.0%', '0.520', '\u2013', '\u2013', '\u2013']);
  } finally {
    root.unmount();
  }
});
