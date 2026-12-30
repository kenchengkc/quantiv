import { finiteDisplayForecast } from '@/lib/displayForecast';
import { isTradingDate } from '@/lib/marketHours';
import type { ExpectedMove, SymbolDetail } from './symbolPageTypes';

export function frozenForecastSpot(move: ExpectedMove | undefined | null, asOf?: string | null) {
  if (!asOf || !move?.earnings_date || asOf >= move.earnings_date || !isTradingDate(asOf)) return null;
  if (move.spot_price_source !== 'eod_close' || move.spot_price_as_of !== asOf) return null;
  return finiteDisplayForecast(move.spot_price);
}

export function optionObservationDate(
  move: ExpectedMove,
  data: SymbolDetail,
  report?: NonNullable<SymbolDetail['earnings_history']>[number],
): string | null {
  if (!finiteDisplayForecast(move.straddle_pct)) return null;
  if (move.as_of_date) return move.as_of_date;

  // Older releases omitted the date on the headline. Only use a matching observation.
  if (!move.expiration) return null;
  if (move.forecast_frozen) {
    return report?.implied_expiration === move.expiration &&
      (report.implied === move.straddle_pct ||
        (move.straddle_abs != null && report.implied_straddle_abs === move.straddle_abs && report.implied_atm_strike === move.atm_strike))
      ? report.implied_as_of ?? null
      : null;
  }
  const matchesChain = data.straddle_features.some((row) =>
    row.expiration === move.expiration && row.dte === move.dte &&
    row.atm_strike === move.atm_strike && (row.em_straddle_pct === move.straddle_pct ||
      (move.straddle_abs != null && row.straddle_mid === move.straddle_abs)),
  );
  return matchesChain ? data.as_of_date : null;
}

/** A retained forecast ID can outlive the decision to publish that event's ML. */
export function historicalMlForecast(row: NonNullable<SymbolDetail['earnings_history']>[number]): number | null {
  const snapshot = row.ml_snapshot_date?.slice(0, 10);
  if (row.forecast_frozen_eligible !== true || row.ml_publication_status === 'held' ||
      row.display_forecast_method === 'ml_unavailable' || !snapshot || snapshot >= row.date.slice(0, 10)) {
    return null;
  }
  return finiteDisplayForecast(row.em_ml_pct);
}

export function parseLocalDate(iso: string): Date {
  const [year, month, day] = iso.slice(0, 10).split('-').map(Number);
  return new Date(year, (month ?? 1) - 1, day ?? 1);
}

export function shortDate(iso: string | undefined | null) {
  if (!iso) return '—';
  return parseLocalDate(iso).toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  });
}

export function axisDate(iso: string | undefined | null) {
  if (!iso) return '—';
  return parseLocalDate(iso).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
  });
}

/** Whole dollars read best on a chart. Stocks under $100 keep the cents. */
export function dollars(price: number, reference: number): string {
  return `$${price.toFixed(reference < 100 ? 2 : 0)}`;
}
