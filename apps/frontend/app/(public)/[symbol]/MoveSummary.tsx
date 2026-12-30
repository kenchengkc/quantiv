import type { DisplayForecastMethod } from '@/lib/displayForecast';
import { eventStudyEvidenceCounts, median, percent, type HistoryPoint } from './earningsHistory';
import { axisDate, dollars, shortDate } from './symbolPageUtils';
import styles from './TickerPage.module.css';

const HEADINGS: Partial<Record<DisplayForecastMethod, string>> = {
  ml: 'The model expects a move of',
  straddle_implied: 'Options imply a move of',
  options_math: 'Implied volatility points to a move of',
  options_indicative: 'Implied volatility points to a move of',
  historical: 'Past reports point to a move of',
  historical_prior: 'Other companies\u2019 past reports point to a move of',
};

export default function MoveSummary({
  name,
  method,
  movePct,
  spot,
  expiration,
  frozenOn,
  history,
}: {
  name: string;
  method: DisplayForecastMethod | null;
  movePct: number | null;
  spot: number | null;
  expiration: string | null;
  /** Set once the event has reported. Null when the saved date is unknown. */
  frozenOn: string | null | undefined;
  history: HistoryPoint[];
}) {
  const move = movePct != null && Number.isFinite(movePct) && movePct > 0 ? movePct : null;
  const fromOptions = method === 'straddle_implied' || method === 'options_math' || method === 'options_indicative';
  const { impliedObservations: withOptions, impliedExceedances: outside } = eventStudyEvidenceCounts(history);
  const medianMove = median(history.map((point) => Math.abs(point.actual)));
  const medianImplied = median(history.flatMap((point) => point.implied ?? []));
  const largest = history.reduce<HistoryPoint | null>(
    (top, point) => (!top || Math.abs(point.actual) > Math.abs(top.actual) ? point : top), null,
  );
  const when = fromOptions && expiration ? ` by the ${axisDate(expiration)} expiration` : ' after the report';

  return (
    <section className={styles.summary} aria-label="Expected move">
      <h2>{(move != null && method && HEADINGS[method]) || 'Expected move'}</h2>
      <div className="tnum qv-detail-em" data-unavailable={move == null || undefined}>
        {move == null ? 'Unavailable' : `\u00b1${percent(move)}`}
      </div>
      {move != null && spot != null && (
        <p>That is {dollars(spot * (1 - move), spot)} to {dollars(spot * (1 + move), spot)}{when}.</p>
      )}
      {frozenOn !== undefined && move != null && (
        <p>{frozenOn ? `Saved on ${shortDate(frozenOn)}, before the report.` : 'Saved before the report.'}</p>
      )}
      {withOptions >= 3 && (
        <p>
          {name} stayed inside the implied range after{' '}
          <strong>{withOptions - outside} of {withOptions === history.length ? 'its last ' : ''}{withOptions}</strong>
          {withOptions === history.length ? ' reports.' : ' reports with options data.'}
        </p>
      )}
      {history.length >= 2 && medianMove != null && largest && (
        <dl>
          <div><dt>Median actual move, last {history.length}</dt><dd>{percent(medianMove)}</dd></div>
          {medianImplied != null && <div><dt>Median implied move</dt><dd>{percent(medianImplied)}</dd></div>}
          <div><dt>Largest move</dt><dd>{largest.actual < 0 ? '\u2212' : '+'}{percent(Math.abs(largest.actual))}</dd></div>
        </dl>
      )}
    </section>
  );
}
