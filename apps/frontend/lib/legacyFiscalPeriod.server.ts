import { fye_month } from '../../../config/fiscal_year_end.json';
import { offsets } from '../../../config/fiscal_year_naming.json';
import type { CohortEvent } from './researchCohort';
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
type SymbolResearch = Record<string, unknown> & {
  symbol: string;
  as_of_date?: string | null;
  earnings_history?: Array<{ date: string }>;
};

// A new research release can retain older ticker files. Index just the
// canonical reporting periods so the chart and symbol exports stay aligned.
let periods: Map<string, Period> | undefined;

export function readSymbolResearch(symbol: string): SymbolResearch | null {
  const detail = readPublicJson<SymbolResearch>('symbols', `${symbol}.json`);
  if (!detail?.earnings_history?.length) return detail;

  if (!periods) {
    const universe = readPublicJson<Universe>('research-history.json');
    if (!universe) return detail;
    const version = universe.source?.transformation_version;
    periods = new Map();
    for (const event of universe.events ?? []) {
      const key = `${event.ticker}:${event.date}`;
      if (version === 'source-level-v1') {
        periods.set(key, legacyFiscalPeriod(event));
      } else if (version === 'source-level-v2' && event.fiscal_year && event.fiscal_q) {
        periods.set(key, { fiscal_year: event.fiscal_year, fiscal_q: event.fiscal_q });
      }
    }
  }
  for (const report of detail.earnings_history) {
    const period = periods.get(`${symbol}:${report.date}`);
    if (period) {
      const q = `${period.fiscal_q} ${String(period.fiscal_year).slice(-2)}`;
      Object.assign(report, period, { q });
    }
  }
  return detail;
}
