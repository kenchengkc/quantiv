import { fye_month } from '../../../config/fiscal_year_end.json';
import { offsets } from '../../../config/fiscal_year_naming.json';
import { snapshotSpot, type SnapshotPrice } from './snapshotSpot';
import { isTradingDate } from './marketHours';
import type { CohortEvent } from './researchCohort';
import type { ExpectedMove } from '@/app/(public)/[symbol]/symbolPageTypes';
import { readPublicJson } from './researchSnapshot.server';

const ends: Record<string, number> = fye_month;
const naming: Record<string, number> = offsets;

// Only source-level-v1 retained raw vendor periods. New releases resolve them
// in frontend_data.history.historical_period before publication.
export function legacyFiscalPeriod(event: Pick<CohortEvent, 'ticker' | 'date' | 'fiscal_year' | 'fiscal_q'>) {
  const { ticker, date, fiscal_year, fiscal_q } = event;
  const [year, month] = date.split('-').map(Number);
  const supplied = fiscal_q?.trim().toUpperCase();
  const placeholder = fiscal_year === year && supplied === `Q${Math.ceil(month / 3)}`;
  if (!ends[ticker] && fiscal_year && supplied && /^Q[1-4]$/.test(supplied) && !placeholder) {
    return { fiscal_year, fiscal_q: supplied };
  }

  // Count completed quarters before the announcement month.
  const end = ends[ticker] ?? 12;
  const months = (month - 1 - end + 12) % 12;
  const quarter = Math.floor(months / 3) || 4;
  const endYear = year + Number(month > end) - Number(quarter === 4);
  return { fiscal_year: endYear + (naming[ticker] ?? 0), fiscal_q: `Q${quarter}` };
}

type Period = ReturnType<typeof legacyFiscalPeriod>;
type Universe = { source?: { transformation_version?: string }; events?: CohortEvent[] };
type SymbolResearch = Record<string, unknown> & SnapshotPrice & {
  symbol: string;
  expected_move?: ExpectedMove | null;
  as_of_date?: string | null;
  straddle_features?: Array<{
    atm_strike: number;
    straddle_mid?: number | null;
    em_straddle_pct?: number | null;
    em_iv_pct?: number | null;
    em_iv?: number | null;
  }>;
  earnings_history?: Array<Record<string, unknown> & {
    date: string;
    implied?: number | null;
    implied_as_of?: string | null;
    implied_straddle_abs?: number | null;
  }>;
};

// The retained release contains raw stock closes only on reaction-window dates.
function stockCloses(events: CohortEvent[]) {
  const closes = new Map<string, number>();
  for (const { ticker, realized_window: window } of events) {
    if (!window) continue;
    closes.set(`${ticker}:${window.pre_date}`, window.pre_price);
    closes.set(`${ticker}:${window.post_date}`, window.post_price_raw);
  }
  return closes;
}

function impliedMove(premium: number | null | undefined, spot: number | undefined) {
  if (!premium || !spot || premium <= 0 || spot <= 0) return null;
  const move = Number((premium / spot).toFixed(6));
  return Number.isFinite(move) && move > 0 ? move : null;
}

export function researchReports(events: CohortEvent[], version?: string): CohortEvent[] {
  if (version !== 'source-level-v1' && version !== 'source-level-v2') {
    return events.filter((event) => isTradingDate(event.implied_as_of));
  }
  const closes = stockCloses(events);
  const reports: CohortEvent[] = [];
  for (const event of events) {
    if (!isTradingDate(event.implied_as_of)) continue;
    const spot = closes.get(`${event.ticker}:${event.implied_as_of}`);
    const implied = impliedMove(event.implied_straddle_abs, spot);
    if (implied == null) continue;
    reports.push({
      ...event,
      ...(version === 'source-level-v1' ? legacyFiscalPeriod(event) : {}),
      implied,
      edge: event.realized_abs - implied,
      ratio: event.realized_abs / implied,
      outside_implied: event.realized_abs > implied,
    });
  }
  return reports;
}

function indexHistory() {
  const universe = readPublicJson<Universe>('research-history.json');
  if (!universe?.events) return null;
  const version = universe.source?.transformation_version;
  const periods = new Map<string, Period>();
  for (const event of universe.events) {
    const key = `${event.ticker}:${event.date}`;
    if (version === 'source-level-v1') {
      periods.set(key, legacyFiscalPeriod(event));
    } else if (event.fiscal_year && event.fiscal_q) {
      periods.set(key, { fiscal_year: event.fiscal_year, fiscal_q: event.fiscal_q });
    }
  }
  return { periods, closes: stockCloses(universe.events) };
}

// Ticker files may predate the aggregate release. Cache only the dated lookups.
let history: ReturnType<typeof indexHistory>;

export function readSymbolResearch(symbol: string): SymbolResearch | null {
  const detail = readPublicJson<SymbolResearch>('symbols', `${symbol}.json`);
  if (!detail) return null;
  history ??= indexHistory();
  const legacy = !('spot_price_source' in detail);
  const move = detail.expected_move;
  if (move?.forecast_frozen && !('spot_price_source' in move) && move.as_of_date) {
    const close = history?.closes.get(`${symbol}:${move.as_of_date}`);
    if (close && move.earnings_date && move.as_of_date < move.earnings_date && isTradingDate(move.as_of_date)) {
      detail.expected_move = {
        ...move, spot_price: close, spot_price_source: 'eod_close', spot_price_as_of: move.as_of_date,
        straddle_pct: impliedMove(move.straddle_abs, close),
      };
    }
  }
  if (legacy && detail.straddle_features?.length) {
    const close = history?.closes.get(`${symbol}:${detail.as_of_date}`) ?? snapshotSpot(detail);
    detail.spot_price = close;
    if (close) {
      detail.spot_price_source = 'eod_close';
      detail.spot_price_as_of = detail.as_of_date;
    }
    for (const term of detail.straddle_features) {
      term.em_straddle_pct = impliedMove(term.straddle_mid, close ?? undefined);
      term.em_iv = close && term.em_iv_pct ? close * term.em_iv_pct : null;
    }
  }
  for (const report of detail.earnings_history ?? []) {
    const period = history?.periods.get(`${symbol}:${report.date}`);
    if (period) {
      const q = `${period.fiscal_q} ${String(period.fiscal_year).slice(-2)}`;
      Object.assign(report, period, { q });
    }
    if (report.implied_as_of && !isTradingDate(report.implied_as_of)) {
      for (const key of Object.keys(report)) {
        if (key === 'implied' || key.startsWith('implied_')) report[key] = null;
      }
      report.options_status = 'unavailable';
      if (['options_math', 'options_indicative', 'straddle_implied'].includes(String(report.display_forecast_method))) {
        report.display_forecast_pct = null;
        report.display_forecast_method = null;
        report.display_forecast_as_of = null;
      }
    } else if (legacy && report.implied_as_of && report.implied_straddle_abs) {
      const close = history?.closes.get(`${symbol}:${report.implied_as_of}`);
      report.implied = impliedMove(report.implied_straddle_abs, close);
    }
  }
  return detail;
}
