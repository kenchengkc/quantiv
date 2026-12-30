'use client';

import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import styles from './EventStudy.module.css';
import { Download } from 'lucide-react';
import { MetricHelp } from '@/components/MetricExplainer';
import type { SymbolDetail } from './symbolPageTypes';
import type { TermRow } from './ForecastPanels';
import { axisDate, historicalMlForecast } from './symbolPageUtils';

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

function percent(value: number): string {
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
      const d = new Date(h.date);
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

export function medianAbsoluteHistoryMove(history: HistoryPoint[]): number | null {
  if (history.length === 0) return null;
  const moves = history.map((point) => Math.abs(point.actual)).sort((a, b) => a - b);
  const middle = Math.floor(moves.length / 2);
  return moves.length % 2 === 0
    ? (moves[middle - 1] + moves[middle]) / 2
    : moves[middle];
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

function EventStudyMetric({ label, value }: { label: string; value: string }) {
  return (
    <div
      style={{
        padding: '9px 10px',
        border: '1px solid var(--line)',
        borderRadius: 8,
        background: 'color-mix(in oklab, var(--bg-3) 54%, transparent)',
      }}
    >
      <div
        style={{
          color: 'var(--ink-4)',
          fontSize: 8.5,
          letterSpacing: '0.1em',
          textTransform: 'uppercase',
        }}
      >
        {label}
      </div>
      <div
        className="mono tnum"
        style={{
          marginTop: 3,
          color: 'var(--ink-2)',
          fontSize: 13,
          fontWeight: 650,
        }}
      >
        {value}
      </div>
    </div>
  );
}

function ReportDetails({ point }: { point: HistoryPoint }) {
  return (
    <div className={styles.details} role="status" aria-label="Selected report">
      <div>
        <strong>{point.q} · {point.date}</strong>
        <span style={{ color: point.actual >= 0 ? 'var(--up)' : 'var(--down)' }}>
          {point.actual >= 0 ? '+' : ''}{percent(point.actual)} realized
        </span>
      </div>
      {point.implied != null && (
        <div>
          <strong>Options implied ±{percent(point.implied)}</strong>
          <span>Observed {point.impliedAsOf ?? 'pre-event close'}</span>
          {point.impliedExpiration && (
            <span>Expires {point.impliedExpiration} · {point.impliedDte ?? '–'} DTE</span>
          )}
        </div>
      )}
      {point.model != null && (
        <div>
          <strong>ML forecast ±{percent(point.model)}</strong>
          <span>Frozen {point.modelAsOf ?? 'pre-event snapshot'}
            {point.modelHorizon != null && ` · T-${point.modelHorizon}`}
          </span>
        </div>
      )}
      {point.epsSurprise != null && (
        <div>
          <strong>EPS {point.epsActual?.toFixed(2) ?? '–'} vs {point.epsEstimate?.toFixed(2) ?? '–'}</strong>
          <span style={{ color: point.epsSurprise >= 0 ? 'var(--up)' : 'var(--down)' }}>
            {point.epsSurprise >= 0 ? '+' : ''}{percent(point.epsSurprise)} surprise
          </span>
        </div>
      )}
    </div>
  );
}

type DirectionCohort = 'all' | 'up' | 'down';

export function HistoryBlock({
  history: completeHistory,
  symbol,
  relatedResearch,
}: {
  history: HistoryPoint[];
  symbol: string;
  relatedResearch?: ReactNode;
}) {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number | null>(null);
  const [windowSize, setWindowSize] = useState<8 | 'all'>(8);
  const [direction, setDirection] = useState<DirectionCohort>('all');
  useEffect(() => {
    const element = viewport.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  if (completeHistory.length === 0) return null;

  const windowedHistory =
    windowSize === 'all' ? completeHistory : completeHistory.slice(-windowSize);
  const directionCount = {
    up: windowedHistory.filter((point) => point.actual >= 0).length,
    down: windowedHistory.filter((point) => point.actual < 0).length,
  };
  const effectiveDirection =
    direction === 'all' || directionCount[direction] > 0 ? direction : 'all';
  const history =
    effectiveDirection === 'all'
      ? windowedHistory
      : windowedHistory.filter((point) =>
          effectiveDirection === 'up' ? point.actual >= 0 : point.actual < 0,
        );

  const hasImplied = history.some((h) => h.implied != null);
  const hasModel = history.some((h) => h.model != null);
  const hasEps = history.some((h) => h.epsSurprise != null);

  const selected = history.find((point) => point.date === selectedDate) ?? history[history.length - 1];
  const P = 36;
  const right = 4;
  const W = Math.max(width ?? 700, P + right + 25 * history.length);
  const H = Math.round(Math.min(340, Math.max(206, W * 0.34)));
  const colW = (W - P - right) / history.length;
  const halfBand = Math.min(18, colW * 0.29);
  const halfModel = Math.min(25, colW * 0.41);
  const splitLabels = colW < 47;
  const max =
    Math.max(
      ...history.map((h) =>
        Math.max(
          h.implied != null ? h.implied : 0,
          h.model != null ? h.model : 0,
          Math.abs(h.actual),
        ),
      ),
    ) * 1.18 || 0.05;
  const mid = (H - (splitLabels ? 34 : 22)) / 2;
  const y = (v: number) => mid - (v / max) * (mid - 12);

  const epsH = 60;
  const epsCap = 0.20;
  const epsY = (v: number) =>
    epsH / 2 - (Math.max(-epsCap, Math.min(epsCap, v)) / epsCap) * (epsH / 2 - 10);

  const {
    impliedObservations,
    impliedExceedances,
    modelObservations,
    modelExceedances,
    epsObservations,
    epsBeats,
  } = eventStudyEvidenceCounts(history);
  const medianMove = medianAbsoluteHistoryMove(history) ?? 0;
  const meanMove =
    history.reduce((total, point) => total + point.actual, 0) / history.length;
  const largestMove = Math.max(...history.map((point) => Math.abs(point.actual)));

  const downloadHistory = () => {
    const csv = historyRowsToCsv(symbol, history);
    const url = URL.createObjectURL(
      new Blob([csv], { type: 'text/csv;charset=utf-8' }),
    );
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `${symbol.toUpperCase()}-earnings-event-study.csv`;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  return (
    <div className="qv-card">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          marginBottom: 8,
          gap: 16,
          flexWrap: 'wrap',
        }}
      >
        <div style={{ flex: '1 1 360px', minWidth: 0 }}>
          <span
            className="qv-pill"
            style={{
              background: 'color-mix(in oklab, var(--up) 14%, transparent)',
              color: 'var(--up)',
              borderColor: 'color-mix(in oklab, var(--up) 30%, transparent)',
            }}
          >
            Historical
          </span>
          <div className="qv-title-with-help">
            <h3
              className="serif"
              style={{
                margin: '10px 0 0',
                fontSize: 20,
                fontWeight: 700,
                letterSpacing: '-0.01em',
              }}
            >
              Event study · {history.length}{' '}
              {history.length === 1 ? 'event' : 'events'}
            </h3>
            <MetricHelp metric="history" align="left" />
          </div>
          <div style={{ fontSize: 14, color: 'var(--ink-3)', marginTop: 4 }}>
            {hasModel && hasImplied
              ? 'Realized reactions versus each quarter’s frozen pre-event ML forecast and option-implied range.'
              : hasModel
                ? 'Realized reactions versus the final ML forecast frozen before each earnings event.'
                : hasImplied
                  ? 'Realized earnings reactions versus the option-implied range available before each event.'
                  : 'Close-to-close earnings reactions; pre-event forecast history is not available for this cohort.'}
          </div>
        </div>
        <button
          type="button"
          onClick={downloadHistory}
          aria-label={`Export ${symbol} event study as CSV`}
          style={{
            minHeight: 32,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 7,
            padding: '6px 10px',
            border: '1px solid var(--line)',
            borderRadius: 8,
            color: 'var(--ink-3)',
            background: 'var(--bg-2)',
            fontFamily: 'inherit',
            fontSize: 10,
            cursor: 'pointer',
            whiteSpace: 'nowrap',
          }}
        >
          <Download aria-hidden="true" size={13} />
          Export rows
        </button>
      </div>

      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 10,
          flexWrap: 'wrap',
          marginTop: 14,
        }}
      >
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {completeHistory.length > 8
            ? ([8, 'all'] as const).map((item) => {
                const active = windowSize === item;
                return (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={active}
                    onClick={() => {
                      setSelectedDate(null);
                      setWindowSize(item);
                    }}
                    style={{
                      minHeight: 27,
                      padding: '4px 9px',
                      border: '1px solid var(--line)',
                      borderRadius: 999,
                      color: active ? 'var(--ink)' : 'var(--ink-4)',
                      background: active ? 'var(--bg-3)' : 'transparent',
                      fontFamily: 'inherit',
                      fontSize: 10,
                      cursor: 'pointer',
                    }}
                  >
                    {item === 'all' ? `${completeHistory.length}Q` : '8Q'}
                  </button>
                );
              })
            : null}
          {(['all', 'up', 'down'] as DirectionCohort[]).map((item) => {
            const active = effectiveDirection === item;
            const disabled = item !== 'all' && directionCount[item] === 0;
            return (
              <button
                key={item}
                type="button"
                aria-pressed={active}
                disabled={disabled}
                onClick={() => {
                  setSelectedDate(null);
                  setDirection(item);
                }}
                style={{
                  minHeight: 27,
                  padding: '4px 9px',
                  border: '1px solid var(--line)',
                  borderRadius: 999,
                  color: disabled
                    ? 'var(--ink-4)'
                    : active
                      ? item === 'up'
                        ? 'var(--up)'
                        : item === 'down'
                          ? 'var(--down)'
                          : 'var(--ink)'
                      : 'var(--ink-4)',
                  opacity: disabled ? 0.45 : 1,
                  background: active ? 'var(--bg-3)' : 'transparent',
                  fontFamily: 'inherit',
                  fontSize: 10,
                  cursor: disabled ? 'not-allowed' : 'pointer',
                  textTransform: 'capitalize',
                }}
              >
                {item === 'all'
                  ? `All ${windowedHistory.length}`
                  : `${item} ${directionCount[item]}`}
              </button>
            );
          })}
        </div>
        <div
          className="mono tnum"
          style={{ display: 'flex', gap: 9, color: 'var(--ink-4)', fontSize: 9.5 }}
        >
          {hasModel ? <span>Outside ML {modelExceedances}/{modelObservations}</span> : null}
          {hasEps ? <span>EPS beat {epsBeats}/{epsObservations}</span> : null}
        </div>
      </div>

      <div
        className="qv-m-2col"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
          gap: 8,
          marginTop: 10,
        }}
      >
        <EventStudyMetric label="Observations" value={String(history.length)} />
        <EventStudyMetric label="Median |move|" value={percent(medianMove)} />
        {hasImplied ? (
          <EventStudyMetric
            label="Outside implied"
            value={`${impliedExceedances}/${impliedObservations}`}
          />
        ) : (
          <EventStudyMetric
            label="Mean move"
            value={`${meanMove >= 0 ? '+' : ''}${percent(meanMove)}`}
          />
        )}
        <EventStudyMetric label="Largest |move|" value={percent(largestMove)} />
      </div>

      <div ref={viewport} className={styles.viewport}>
        <div className={styles.plot} style={{ width: W }} role="group" aria-label="Earnings reports">
          <svg aria-hidden="true"
            viewBox={`0 0 ${W} ${H}`}
            style={{ width: '100%', height: 'auto' }}
          >
            {/* Alternating column bands give the chart visual rhythm,
                especially important when the implied bands are missing and
                the only marks are realized dots floating on the zero line. */}
            {history.map((_, i) =>
              i % 2 === 1 ? (
                <rect
                  key={`band-${i}`}
                  x={P + colW * i}
                  y={0}
                  width={colW}
                  height={mid * 2}
                  fill="var(--ink)"
                  opacity={0.018}
                />
              ) : null,
            )}

            <line x1={P} x2={W - right} y1={mid} y2={mid} stroke="var(--line)" />
            <line
              x1={P}
              x2={W - right}
              y1={y(max)}
              y2={y(max)}
              stroke="var(--line)"
              strokeDasharray="2 4"
              opacity={0.5}
            />
            <line
              x1={P}
              x2={W - right}
              y1={y(-max)}
              y2={y(-max)}
              stroke="var(--line)"
              strokeDasharray="2 4"
              opacity={0.5}
            />

            {/* Faint trajectory line connecting realized dots — only when
                implied bands are absent, so the chart still feels composed
                in the no-options-history case. */}
            {!hasImplied && !hasModel && history.length > 1 && (
              <path
                d={history
                  .map((h, i) => {
                    const cx = P + colW * i + colW / 2;
                    const cy = y(h.actual);
                    return `${i === 0 ? 'M' : 'L'} ${cx} ${cy}`;
                  })
                  .join(' ')}
                stroke="var(--ink-4)"
                strokeWidth="1"
                strokeDasharray="3 4"
                fill="none"
                opacity={0.6}
              />
            )}
            <text
              x={P - 4}
              y={y(max) + 3}
              textAnchor="end"
              fill="var(--ink-3)"
              fontSize="10.5"
              style={{ fontFamily: 'var(--font-jetbrains-mono), ui-monospace, monospace' }}
            >
              +{(max * 100).toFixed(0)}%
            </text>
            <text
              x={P - 4}
              y={y(-max) + 3}
              textAnchor="end"
              fill="var(--ink-3)"
              fontSize="10.5"
              style={{ fontFamily: 'var(--font-jetbrains-mono), ui-monospace, monospace' }}
            >
              −{(max * 100).toFixed(0)}%
            </text>
            <text
              x={P - 4}
              y={mid + 3}
              textAnchor="end"
              fill="var(--ink-3)"
              fontSize="10.5"
              style={{ fontFamily: 'var(--font-jetbrains-mono), ui-monospace, monospace' }}
            >
              0%
            </text>

            {history.map((h, i) => {
              const cx = P + colW * i + colW / 2;
              const impliedDecimal = h.implied ?? 0;
              const actualDecimal = h.actual;
              const up = actualDecimal >= 0;
              const moveColor = up ? 'var(--up)' : 'var(--down)';
              const beat = h.implied != null && Math.abs(actualDecimal) > impliedDecimal;
              const active = selected === h;
              return (
                <g key={h.date}>
                  {h.implied != null && (
                    <>
                      <rect
                        x={cx - halfBand}
                        y={y(impliedDecimal)}
                        width={halfBand * 2}
                        height={Math.max(1, y(-impliedDecimal) - y(impliedDecimal))}
                        fill={
                          active
                            ? 'color-mix(in oklab, var(--brand-blue-1) 32%, transparent)'
                            : 'color-mix(in oklab, var(--brand-blue-1) 18%, transparent)'
                        }
                        rx="2"
                      />
                      <line
                        x1={cx - halfBand}
                        x2={cx + halfBand}
                        y1={y(impliedDecimal)}
                        y2={y(impliedDecimal)}
                        stroke="var(--brand-blue-1)"
                        strokeWidth="1.2"
                      />
                      <line
                        x1={cx - halfBand}
                        x2={cx + halfBand}
                        y1={y(-impliedDecimal)}
                        y2={y(-impliedDecimal)}
                        stroke="var(--brand-blue-1)"
                        strokeWidth="1.2"
                      />
                    </>
                  )}
                  {h.model != null && (
                    <>
                      <line
                        x1={cx - halfModel}
                        x2={cx + halfModel}
                        y1={y(h.model)}
                        y2={y(h.model)}
                        stroke="var(--accent-hi)"
                        strokeWidth="1.4"
                        strokeDasharray="3 2"
                      />
                      <line
                        x1={cx - halfModel}
                        x2={cx + halfModel}
                        y1={y(-h.model)}
                        y2={y(-h.model)}
                        stroke="var(--accent-hi)"
                        strokeWidth="1.4"
                        strokeDasharray="3 2"
                      />
                    </>
                  )}
                  {beat && (
                    <circle
                      cx={cx}
                      cy={y(actualDecimal)}
                      r="7"
                      fill="none"
                      stroke={moveColor}
                      strokeWidth="1.2"
                      opacity="0.5"
                    />
                  )}
                  <circle
                    cx={cx}
                    cy={y(actualDecimal)}
                    // Larger dots when no implied bands so the realized
                    // marker reads as the chart's primary signal.
                    r={active ? (hasImplied ? 4.6 : 5.4) : hasImplied ? 3.8 : 4.6}
                    fill={moveColor}
                    style={{ transition: 'r 160ms ease' }}
                  />
                  <text
                    x={cx}
                    y={mid * 2 + 13}
                    textAnchor="middle"
                    fill={active ? 'var(--ink)' : 'var(--ink-2)'}
                    fontSize="12"
                    style={{ fontFamily: 'var(--font-jetbrains-mono), ui-monospace, monospace' }}
                    fontWeight={active ? 700 : 500}
                  >
                    {splitLabels ? h.q.split(' ').map((part, index) => (
                      <tspan key={index} x={cx} dy={index ? 14 : 0}>{part}</tspan>
                    )) : h.q}
                  </text>
                </g>
              );
            })}
          </svg>

          {hasEps && (
            <div style={{ marginTop: 14, position: 'relative' }}>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  fontSize: 11,
                  color: 'var(--ink-3)',
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                  marginBottom: 6,
                }}
              >
                <span>EPS surprise</span>
                <span style={{ color: 'var(--ink-4)', letterSpacing: '0.06em', textTransform: 'none' }}>
                  vs sell-side consensus
                </span>
              </div>
              <svg aria-hidden="true"
                viewBox={`0 0 ${W} ${epsH}`}
                style={{ width: '100%', height: 'auto' }}
              >
                <line x1={P} x2={W - right} y1={epsH / 2} y2={epsH / 2} stroke="var(--line)" />
                {history.map((h, i) => {
                  const cx = P + colW * i + colW / 2;
                  const s = h.epsSurprise;
                  if (s == null) {
                    return (
                      <line
                        key={`eps-${h.q}-${h.date}`}
                        x1={cx - 8}
                        x2={cx + 8}
                        y1={epsH / 2}
                        y2={epsH / 2}
                        stroke="var(--ink-4)"
                        strokeWidth="1"
                        opacity="0.45"
                      />
                    );
                  }
                  const beat = s >= 0;
                  const top = beat ? epsY(s) : epsH / 2;
                  const bot = beat ? epsH / 2 : epsY(s);
                  const height = Math.max(2, bot - top);
                  const active = selected === h;
                  return (
                    <rect
                      key={h.date}
                      x={cx - halfBand}
                      y={top}
                      width={halfBand * 2}
                      height={height}
                      fill={beat ? 'var(--up)' : 'var(--down)'}
                      opacity={active ? 1 : 0.65}
                      rx="2"
                    />
                  );
                })}
              </svg>
            </div>
          )}

          <div className={styles.controls} style={{ left: P, right }}>
            {history.map((point) => (
              <button
                key={point.date}
                type="button"
                aria-label={`${point.q} · ${point.date}`}
                aria-pressed={point === selected}
                disabled={width === null}
                onPointerMove={(event) => {
                  if (event.pointerType === 'mouse') setSelectedDate(point.date);
                }}
                onFocus={() => setSelectedDate(point.date)}
                onClick={() => setSelectedDate(point.date)}
              />
            ))}
          </div>
        </div>
      </div>
      <ReportDetails point={selected} />

      <div
        style={{
          marginTop: 14,
          display: 'flex',
          gap: 18,
          fontSize: 13,
          color: 'var(--ink-3)',
          flexWrap: 'wrap',
        }}
      >
        {hasImplied && (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 18,
                height: 8,
                background: 'color-mix(in oklab, var(--brand-blue-1) 22%, transparent)',
                borderTop: '1px solid var(--brand-blue-1)',
                borderBottom: '1px solid var(--brand-blue-1)',
              }}
            />
            Implied range
          </span>
        )}
        {hasModel && (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 18,
                height: 0,
                borderTop: '1.4px dashed var(--accent-hi)',
              }}
            />
            Frozen ML forecast
          </span>
        )}
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <span style={{ width: 8, height: 8, borderRadius: 999, background: 'var(--up)' }} />
          Realized (up)
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <span style={{ width: 8, height: 8, borderRadius: 999, background: 'var(--down)' }} />
          Realized (down)
        </span>
        {hasImplied && (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <span
              style={{
                width: 12,
                height: 12,
                borderRadius: 999,
                border: '1.2px solid var(--ink-3)',
                display: 'inline-block',
              }}
            />
            Outside implied
          </span>
        )}
      </div>
      {relatedResearch && (
        <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--line)' }}>
          {relatedResearch}
        </div>
      )}
    </div>
  );
}

// ---------- Greeks panel ----------
export function GreeksPanel({ rows }: { rows: TermRow[] }) {
  if (rows.length === 0) return null;
  return (
    <div className="qv-card">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          marginBottom: 16,
        }}
      >
        <div>
          <span
            className="qv-pill"
            style={{
              background: 'color-mix(in oklab, var(--accent) 14%, transparent)',
              color: 'var(--accent-hi)',
              borderColor: 'color-mix(in oklab, var(--accent) 30%, transparent)',
            }}
          >
            ATM greeks
          </span>
          <div className="qv-title-with-help">
            <h3
              className="serif"
              style={{
                margin: '10px 0 0',
                fontSize: 20,
                fontWeight: 700,
                letterSpacing: '-0.01em',
              }}
            >
              Greeks by expiry
            </h3>
            <MetricHelp metric="greeks" align="left" />
          </div>
          <div style={{ fontSize: 14, color: 'var(--ink-3)', marginTop: 4 }}>
            ATM call · delta hedge ratios, sensitivity to vol and time.
          </div>
        </div>
      </div>

      <div className="qv-m-table-wrap" style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 640 }}>
          <thead>
            <tr style={{ borderBottom: '1px solid var(--line)' }}>
              {['Expiry', 'DTE', 'ATM IV', 'Δ Delta', 'Γ Gamma', '𝜈 Vega', 'Θ Theta', 'Straddle'].map(
                (h, i) => (
                  <th
                    key={h}
                    className={i === 0 ? 'qv-m-sticky-cell' : undefined}
                    style={{
                      textAlign: i === 0 ? 'left' : 'right',
                      padding: '10px 12px',
                      fontSize: 11.5,
                      letterSpacing: '0.16em',
                      textTransform: 'uppercase',
                      color: 'var(--ink-3)',
                      fontWeight: 500,
                    }}
                  >
                    {h}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const baseBg = r.isEarnings
                ? 'color-mix(in oklab, var(--brand-blue-1) 5%, transparent)'
                : 'transparent';
              return (
                <tr
                  key={r.expiration}
                  style={{
                    borderBottom: '1px solid var(--line)',
                    background: baseBg,
                    transition: 'background 140ms ease',
                  }}
                  onMouseEnter={(e) => {
                    e.currentTarget.style.background = 'var(--bg-3)';
                  }}
                  onMouseLeave={(e) => {
                    e.currentTarget.style.background = baseBg;
                  }}
                >
                  <td className="qv-m-sticky-cell" style={{ padding: '12px 12px' }}>
                    <div
                      className="serif"
                      style={{
                        fontSize: 14,
                        fontWeight: 600,
                        color: 'var(--ink)',
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                      }}
                    >
                      {axisDate(r.expiration)}
                      {r.isEarnings && (
                        <span
                          className="qv-pill warm"
                          style={{ fontSize: 8.5, padding: '2px 6px' }}
                        >
                          Earnings
                        </span>
                      )}
                    </div>
                    <div
                      className="mono"
                      style={{
                        fontSize: 12,
                        color: 'var(--ink-4)',
                        marginTop: 2,
                        letterSpacing: '0.08em',
                        textTransform: 'uppercase',
                      }}
                    >
                      K ${r.strike.toFixed(0)}
                    </div>
                  </td>
                  <td
                    className="mono tnum"
                    style={{ textAlign: 'right', padding: '12px 12px', color: 'var(--ink-2)' }}
                  >
                    {r.dte}d
                  </td>
                  <td
                    className="mono tnum"
                    style={{ textAlign: 'right', padding: '12px 12px', color: 'var(--ink)' }}
                  >
                    {(r.iv * 100).toFixed(2)}%
                  </td>
                  <td
                    className="mono tnum"
                    style={{ textAlign: 'right', padding: '12px 12px', color: 'var(--ink-2)' }}
                  >
                    {r.delta != null ? r.delta.toFixed(3) : '–'}
                  </td>
                  <td
                    className="mono tnum"
                    style={{ textAlign: 'right', padding: '12px 12px', color: 'var(--ink-2)' }}
                  >
                    {r.gamma != null ? r.gamma.toFixed(4) : '–'}
                  </td>
                  <td
                    className="mono tnum"
                    style={{ textAlign: 'right', padding: '12px 12px', color: 'var(--ink-2)' }}
                  >
                    {r.vega != null ? r.vega.toFixed(2) : '–'}
                  </td>
                  <td
                    className="mono tnum"
                    style={{ textAlign: 'right', padding: '12px 12px', color: 'var(--down)' }}
                  >
                    {r.theta != null ? r.theta.toFixed(2) : '–'}
                  </td>
                  <td
                    className="mono tnum"
                    style={{
                      textAlign: 'right',
                      padding: '12px 12px',
                      color: 'var(--ink)',
                      fontWeight: 600,
                    }}
                  >
                    {r.straddle > 0 ? `$${r.straddle.toFixed(2)}` : '–'}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}


// ---------- Small bits ----------


/** Lightweight section wrapper. Detail pages used to mount sections hidden
 *  and reveal them after IntersectionObserver ran, which caused a visible
 *  one-frame "hero only" flash on ticker-page loads. Keep the same callsite
 *  shape, but render visible from the first paint. */
