'use client';

import { finiteDisplayForecast } from '@/lib/displayForecast';
import type { ExpectedMove } from './symbolPageTypes';
import { dollars, frozenForecastSpot } from './symbolPageUtils';
import styles from './TickerPage.module.css';

export function scenarioInputs(em: ExpectedMove, currentSpot: number | null) {
  if (!em.expiration || (em.earnings_date && em.expiration < em.earnings_date)) return null;
  const spot = em.forecast_frozen ? frozenForecastSpot(em, em.as_of_date) : finiteDisplayForecast(currentSpot);
  const strike = finiteDisplayForecast(em.atm_strike);
  const premium = finiteDisplayForecast(em.straddle_abs);
  const expectedMovePct = finiteDisplayForecast(em.straddle_pct);
  if (!spot || !strike || !premium || !expectedMovePct) return null;
  return { spot, strike, premium, expectedMovePct };
}

/** Profit or loss per share at expiration for one long call and one long put at
 * the same strike. Leaves out fees, early exercise and any sale before expiry. */
export function straddlePayoff(price: number, strike: number, premium: number): number {
  return Math.abs(price - strike) - premium;
}

const WIDTH = 560;
const HEIGHT = 232;
const EDGE = 24;

export default function StraddlePayoff({
  spot,
  strike,
  premium,
  expiration,
}: {
  spot: number;
  strike: number;
  premium: number;
  expiration: string;
}) {
  const reach = premium * 2.1;
  const low = strike - premium;
  const high = strike + premium;
  const x = (price: number) => EDGE + ((price - strike + reach) / (2 * reach)) * (WIDTH - 2 * EDGE);
  const y = (profit: number) => 104 - (profit / premium) * 72;
  const at = (price: number) => `${x(price).toFixed(1)},${y(straddlePayoff(price, strike, premium)).toFixed(1)}`;
  const zero = y(0);
  const loss = `M${at(low)}L${at(strike)}L${at(high)}`;
  const gains = [`M${at(strike - reach)}L${at(low)}`, `M${at(high)}L${at(strike + reach)}`];
  const fromSpot = (price: number) => `${price < spot ? '\u2212' : '+'}${(Math.abs(price / spot - 1) * 100).toFixed(1)}%`;
  const spotInView = Math.abs(spot - strike) < premium * 0.9;

  return (
    <section aria-labelledby="payoff-title">
      <div className={styles.sectionHead}><h2 id="payoff-title">If you bought the straddle</h2></div>
      <p className={styles.sub}>
        Profit or loss per share at the {expiration} expiration, for a {`$${strike.toFixed(2)}`} strike that cost {`$${premium.toFixed(2)}`}.
      </p>
      <svg
        className={styles.payoff}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`The straddle breaks even at ${dollars(low, spot)} and ${dollars(high, spot)}. The most it can lose is $${premium.toFixed(2)} per share, at ${dollars(strike, spot)}.`}
      >
        <path d={`${loss}Z`} fill="var(--down)" opacity="0.14" />
        {gains.map((path, i) => (
          <path key={path} d={`${path}L${x(i ? strike + reach : low)},${zero}L${x(i ? high : strike - reach)},${zero}Z`} fill="var(--up)" opacity="0.14" />
        ))}
        <line x1={EDGE} x2={WIDTH - EDGE} y1={zero} y2={zero} stroke="var(--line-2)" />
        <path d={loss} fill="none" stroke="var(--down)" strokeWidth="2.5" />
        {gains.map((path) => <path key={path} d={path} fill="none" stroke="var(--up)" strokeWidth="2.5" />)}
        {spotInView && (
          <g>
            <line x1={x(spot)} x2={x(spot)} y1={28} y2={zero} stroke="var(--ink-3)" strokeDasharray="3 4" />
            <text x={x(spot)} y={20} textAnchor="middle" className={styles.payoffMuted}>Price {dollars(spot, spot)}</text>
          </g>
        )}
        {[low, high].map((price) => (
          <g key={price}>
            <circle cx={x(price)} cy={zero} r="4.5" fill="var(--ink)" />
            <text x={x(price)} y={zero - 12} textAnchor="middle" className={styles.payoffLabel}>{dollars(price, spot)}</text>
          </g>
        ))}
        <text x={x(strike)} y={y(-premium) + 24} textAnchor="middle" className={styles.payoffLoss}>
          Loses ${premium.toFixed(2)} at {dollars(strike, spot)}
        </text>
      </svg>
      <p className={styles.sub}>
        It pays off below {dollars(low, spot)} ({fromSpot(low)}) or above {dollars(high, spot)} ({fromSpot(high)}), before fees.
      </p>
    </section>
  );
}
