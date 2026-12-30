'use client';

import { useState } from 'react';
import { MetricHelp } from '@/components/MetricExplainer';
import { finiteDisplayForecast } from '@/lib/displayForecast';
import type { Straddle } from './symbolPageTypes';
import { axisDate, dollars, parseLocalDate } from './symbolPageUtils';
import styles from './TickerPage.module.css';

/** One expiration from `data.straddle_features`. */
export type TermRow = {
  expiration: string;
  dte: number;
  iv: number;        // ATM IV (decimal)
  emPct: number | null;
  straddle: number;  // $
  strike: number;    // $
  delta: number | null;
  gamma: number | null;
  vega: number | null;
  theta: number | null;
  isEarnings: boolean;
};

export function buildTermRows(
  expiries: Straddle[],
  earningsExpiration: string | null,
): TermRow[] {
  return expiries
    .map((e) => ({
      expiration: e.expiration,
      dte: e.dte,
      iv: e.atm_iv as number,
      emPct: finiteDisplayForecast(e.em_straddle_pct),
      straddle: finiteDisplayForecast(e.straddle_mid) ?? 0,
      strike: e.atm_strike,
      delta: e.call_delta,
      gamma: e.call_gamma,
      vega: e.call_vega,
      theta: e.call_theta,
      isEarnings: earningsExpiration != null && e.expiration === earningsExpiration,
    }))
    .filter((r) => Number.isFinite(r.iv) && (r.emPct != null || r.straddle > 0))
    .sort(
      (a, b) =>
        parseLocalDate(a.expiration).getTime() -
        parseLocalDate(b.expiration).getTime(),
    );
}

const GREEKS = [
  ['Delta', 'delta', 3],
  ['Gamma', 'gamma', 4],
  ['Vega', 'vega', 2],
  ['Theta', 'theta', 2],
] as const;

export function ExpirationTable({ rows, spot }: { rows: TermRow[]; spot: number | null }) {
  const [showGreeks, setShowGreeks] = useState(false);
  if (rows.length === 0) return null;
  const earnings = rows.find((row) => row.isEarnings);
  const hasGreeks = rows.some((row) => GREEKS.some(([, key]) => row[key] != null));

  return (
    <section aria-labelledby="expirations-title">
      <div className={styles.sectionHead}>
        <h2 id="expirations-title">
          Implied move by expiration <MetricHelp metric="termStructure" align="left" />
        </h2>
        {hasGreeks && (
          <button type="button" className={styles.textButton} aria-pressed={showGreeks} onClick={() => setShowGreeks(!showGreeks)}>
            {showGreeks ? 'Hide Greeks' : 'Show Greeks'}
          </button>
        )}
      </div>
      <p className={styles.sub}>
        {earnings ? `The ${axisDate(earnings.expiration)} expiration covers this report.` : 'From end-of-day option quotes.'}
        {showGreeks && ' Greeks are for the at-the-money call.'}
      </p>
      <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Implied move by expiration">
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">Expires</th>
              <th scope="col">Days</th>
              <th scope="col">IV</th>
              {showGreeks
                ? GREEKS.map(([label]) => <th scope="col" key={label}>{label}</th>)
                : (
                  <>
                    <th scope="col">Move</th>
                    <th scope="col">Range</th>
                    <th scope="col">Straddle</th>
                  </>
                )}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.expiration} className={row.isEarnings ? styles.current : undefined}>
                <th scope="row">{axisDate(row.expiration)}</th>
                <td>{row.dte}</td>
                <td>{(row.iv * 100).toFixed(1)}%</td>
                {showGreeks
                  ? GREEKS.map(([label, key, digits]) => <td key={label}>{row[key]?.toFixed(digits) ?? '\u2013'}</td>)
                  : (
                    <>
                      <td>{row.emPct != null ? `\u00b1${(row.emPct * 100).toFixed(1)}%` : '\u2013'}</td>
                      <td>{row.emPct != null && spot != null
                        ? `${dollars(spot * (1 - row.emPct), spot)} to ${dollars(spot * (1 + row.emPct), spot)}`
                        : '\u2013'}</td>
                      <td>{row.straddle > 0 ? `$${row.straddle.toFixed(2)}` : '\u2013'}</td>
                    </>
                  )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
