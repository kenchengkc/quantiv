import type { SymbolDetail } from './symbolPageTypes';
import { historicalMlForecast, parseLocalDate } from './symbolPageUtils';

export type HistoryPoint = {
  q: string;
  date: string;
  timing: string;
  /** Point-in-time, pre-event implied move (always ≥ 0). */
  implied: number | null;
  impliedAsOf: string | null;
  impliedExpiration: string | null;
  impliedDte: number | null;
  impliedLeadDays: number | null;
  impliedAtmStrike: number | null;
  impliedStraddleAbs: number | null;
  impliedAtmIv: number | null;
  /** Final pre-event ML expected move, frozen once the event reports. */
  model: number | null;
  modelAsOf: string | null;
  modelHorizon: number | null;
  modelP10: number | null;
  modelP25: number | null;
  modelP50: number | null;
  modelP75: number | null;
  modelP90: number | null;
  /** Signed realized move (e.g. -0.034 = -3.4%). */
  actual: number;
  /** Non-GAAP EPS fundamentals from Finnhub. */
  epsActual: number | null;
  epsEstimate: number | null;
  /** Signed EPS surprise (e.g. 0.061 = beat by 6.1%). */
  epsSurprise: number | null;
  revActual: number | null;
  revEstimate: number | null;
  revSurprise: number | null;
};

function pickNum(v: number | null | undefined): number | null {
  return v != null && Number.isFinite(v) ? v : null;
}

export function percent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

/** Build the chart series from earnings_history rows that carry an
 *  `actual` close-to-close move. `implied` is optional — when present
 *  the chart draws an implied band around zero; when absent the chart
 *  shows just the realized dot. EPS / revenue surprise come from the
 *  Finnhub overlay and may be null for older rows that predate the
 *  overlay's coverage window. Returns rows in chronological order
 *  (oldest → newest) and keeps up to three years for the local event study. */
export function buildHistorySeries(
  raw: SymbolDetail['earnings_history'] | undefined,
): HistoryPoint[] {
  if (!raw || raw.length === 0) return [];
  const usable = raw
    .filter(
      (h): h is typeof h & { actual: number } =>
        h.actual != null && Number.isFinite(h.actual),
    )
    .map((h) => {
      const d = parseLocalDate(h.date);
      const yy = String(d.getFullYear() % 100).padStart(2, '0');
      const fiscalYear =
        h.fiscal_year != null && Number.isFinite(Number(h.fiscal_year))
          ? String(Number(h.fiscal_year) % 100).padStart(2, '0')
          : null;
      const fiscalQuarter =
        typeof h.fiscal_q === 'string' && /^Q[1-4]$/i.test(h.fiscal_q.trim())
          ? h.fiscal_q.trim().toUpperCase()
          : null;
      const q =
        h.q ??
        (fiscalQuarter && fiscalYear
          ? `${fiscalQuarter} ${fiscalYear}`
          : `Q${Math.floor(d.getMonth() / 3) + 1} ${yy}`);
      const implied =
        h.implied != null && Number.isFinite(h.implied)
          ? Math.abs(h.implied)
          : null;
      const model = historicalMlForecast(h);
      return {
        q,
        date: h.date,
        timing: h.timing,
        implied,
        impliedAsOf: h.implied_as_of ?? null,
        impliedExpiration: h.implied_expiration ?? null,
        impliedDte: pickNum(h.implied_dte),
        impliedLeadDays: pickNum(h.implied_lead_days),
        impliedAtmStrike: pickNum(h.implied_atm_strike),
        impliedStraddleAbs: pickNum(h.implied_straddle_abs),
        impliedAtmIv: pickNum(h.implied_atm_iv),
        model,
        modelAsOf: h.ml_snapshot_date ?? null,
        modelHorizon: pickNum(h.model_horizon),
        modelP10: model == null ? null : pickNum(h.p10),
        modelP25: model == null ? null : pickNum(h.p25),
        modelP50: model == null ? null : pickNum(h.p50),
        modelP75: model == null ? null : pickNum(h.p75),
        modelP90: model == null ? null : pickNum(h.p90),
        actual: h.actual,
        epsActual: pickNum(h.eps_actual),
        epsEstimate: pickNum(h.eps_estimate),
        epsSurprise: pickNum(h.eps_surprise_pct),
        revActual: pickNum(h.revenue_actual),
        revEstimate: pickNum(h.revenue_estimate),
        revSurprise: pickNum(h.rev_surprise_pct),
      };
    })
    .sort((a, b) => a.date.localeCompare(b.date));
  return usable.slice(-12);
}

export function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0 ? (sorted[middle - 1] + sorted[middle]) / 2 : sorted[middle];
}

export function medianAbsoluteHistoryMove(history: HistoryPoint[]): number | null {
  return median(history.map((point) => Math.abs(point.actual)));
}

/** Canonical historical forecast cohort: up to four realized earnings strictly
 * before the target event. This mirrors the backend display-forecast contract
 * and prevents a reported event from leaking its own realized move into the
 * historical fallback or comparison benchmark. */
export function priorHistoricalForecastWindow(
  history: HistoryPoint[],
  targetDate: string | null | undefined,
  limit = 4,
): HistoryPoint[] {
  const beforeTarget = targetDate
    ? history.filter((point) => point.date < targetDate.slice(0, 10))
    : history;
  return beforeTarget.slice(-Math.max(0, limit));
}

export function eventStudyEvidenceCounts(history: HistoryPoint[]) {
  const impliedObservations = history.filter(
    (point) => point.implied != null,
  ).length;
  const impliedExceedances = history.filter(
    (point) =>
      point.implied != null && Math.abs(point.actual) > point.implied,
  ).length;
  const modelObservations = history.filter(
    (point) => point.model != null,
  ).length;
  const modelExceedances = history.filter(
    (point) =>
      point.model != null && Math.abs(point.actual) > point.model,
  ).length;
  const epsObservations = history.filter(
    (point) => point.epsSurprise != null,
  ).length;
  const epsBeats = history.filter(
    (point) => point.epsSurprise != null && point.epsSurprise >= 0,
  ).length;
  return {
    impliedObservations,
    impliedExceedances,
    modelObservations,
    modelExceedances,
    epsObservations,
    epsBeats,
  };
}

function csvCell(value: string | number | boolean | null): string {
  if (value == null) return '';
  const text = String(value);
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function historyRowsToCsv(
  symbol: string,
  history: HistoryPoint[],
): string {
  const header = [
    'symbol',
    'quarter',
    'earnings_date',
    'timing',
    'realized_move_pct',
    'absolute_move_pct',
    'direction',
    'implied_move_pct',
    'implied_observation_date',
    'implied_expiration',
    'implied_dte',
    'implied_lead_days',
    'implied_atm_strike',
    'implied_straddle_abs',
    'implied_atm_iv_pct',
    'exceeded_implied',
    'ml_forecast_pct',
    'ml_snapshot_date',
    'ml_model_horizon',
    'ml_p10_pct',
    'ml_p25_pct',
    'ml_p50_pct',
    'ml_p75_pct',
    'ml_p90_pct',
    'exceeded_ml_forecast',
    'eps_actual',
    'eps_estimate',
    'eps_surprise_pct',
    'revenue_actual',
    'revenue_estimate',
    'revenue_surprise_pct',
  ];
  const rows = history.map((point) => [
    symbol,
    point.q,
    point.date,
    point.timing,
    (point.actual * 100).toFixed(6),
    (Math.abs(point.actual) * 100).toFixed(6),
    point.actual >= 0 ? 'up' : 'down',
    point.implied == null ? null : (point.implied * 100).toFixed(6),
    point.impliedAsOf,
    point.impliedExpiration,
    point.impliedDte,
    point.impliedLeadDays,
    point.impliedAtmStrike,
    point.impliedStraddleAbs,
    point.impliedAtmIv == null ? null : (point.impliedAtmIv * 100).toFixed(6),
    point.implied == null ? null : Math.abs(point.actual) > point.implied,
    point.model == null ? null : (point.model * 100).toFixed(6),
    point.modelAsOf,
    point.modelHorizon,
    point.modelP10 == null ? null : (point.modelP10 * 100).toFixed(6),
    point.modelP25 == null ? null : (point.modelP25 * 100).toFixed(6),
    point.modelP50 == null ? null : (point.modelP50 * 100).toFixed(6),
    point.modelP75 == null ? null : (point.modelP75 * 100).toFixed(6),
    point.modelP90 == null ? null : (point.modelP90 * 100).toFixed(6),
    point.model == null ? null : Math.abs(point.actual) > point.model,
    point.epsActual,
    point.epsEstimate,
    point.epsSurprise == null ? null : (point.epsSurprise * 100).toFixed(6),
    point.revActual,
    point.revEstimate,
    point.revSurprise == null ? null : (point.revSurprise * 100).toFixed(6),
  ]);
  return [header, ...rows]
    .map((row) => row.map((value) => csvCell(value)).join(','))
    .join('\n');
}
