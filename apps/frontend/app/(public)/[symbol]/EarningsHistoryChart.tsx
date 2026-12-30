'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Download } from 'lucide-react';
import { MetricHelp } from '@/components/MetricExplainer';
import { historyRowsToCsv, percent, type HistoryPoint } from './earningsHistory';
import { parseLocalDate, shortDate } from './symbolPageUtils';
import styles from './EarningsHistoryChart.module.css';
import page from './TickerPage.module.css';

const AXIS = 48;
const MIN_COLUMN = 46;
const HEIGHT = 340;
const LABELS = 44;
const STEPS = [0.01, 0.02, 0.04, 0.05, 0.1, 0.2, 0.5, 1];

type NextReport = { date: string; move: number };

const signed = (value: number, digits = 1) =>
  `${value < 0 ? '\u2212' : '+'}${(Math.abs(value) * 100).toFixed(digits)}%`;

const isOutside = (point: HistoryPoint) => point.implied != null && Math.abs(point.actual) > point.implied;

function ReportDetails({ point }: { point: HistoryPoint }) {
  return (
    <div className={styles.details} role="status" aria-label="Selected report">
      <div>
        <strong>{point.q}, {shortDate(point.date)} {parseLocalDate(point.date).getFullYear()}</strong>
        <span>Moved {signed(point.actual)}{point.implied != null && (isOutside(point) ? ', outside the implied range' : ', inside the implied range')}</span>
      </div>
      {point.implied != null && (
        <div>
          <strong>Options implied {'\u00b1'}{percent(point.implied)}</strong>
          <span>Quoted {point.impliedAsOf ?? 'before the report'}{point.impliedExpiration && `, expiring ${point.impliedExpiration}`}</span>
        </div>
      )}
      {point.model != null && (
        <div>
          <strong>Model forecast {'\u00b1'}{percent(point.model)}</strong>
          <span>Saved {point.modelAsOf ?? 'before the report'}</span>
        </div>
      )}
      {point.epsSurprise != null && (
        <div>
          <strong>EPS {point.epsActual?.toFixed(2) ?? '\u2013'} against {point.epsEstimate?.toFixed(2) ?? '\u2013'} expected</strong>
          <span>{signed(point.epsSurprise)} surprise</span>
        </div>
      )}
    </div>
  );
}

export default function EarningsHistoryChart({
  history,
  next,
  symbol,
  name,
  relatedResearch,
}: {
  history: HistoryPoint[];
  next: NextReport | null;
  symbol: string;
  name: string;
  relatedResearch?: ReactNode;
}) {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number | null>(null);
  useEffect(() => {
    const element = viewport.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const selected = history.find((point) => point.date === selectedDate) ?? history[history.length - 1];
  const hasImplied = history.some((point) => point.implied != null);
  const hasModel = history.some((point) => point.model != null);
  const hasOutside = history.some(isOutside);
  const columns = history.length + (next ? 1 : 0);
  const W = Math.max(width ?? 800, AXIS + MIN_COLUMN * columns);
  const column = (W - AXIS) / columns;
  const band = Math.min(20, column * 0.32);
  const center = (index: number) => AXIS + column * (index + 0.5);

  const limit = Math.max(
    0.01,
    next?.move ?? 0,
    ...history.flatMap((point) => [point.implied ?? 0, point.model ?? 0, Math.abs(point.actual)]),
  ) * 1.12;
  const middle = (HEIGHT - LABELS) / 2;
  const y = (value: number) => middle - (value / limit) * (middle - 14);
  const step = STEPS.find((size) => limit / size <= 3) ?? 1;
  const ticks = Array.from({ length: 7 }, (_, i) => (i - 3) * step).filter((tick) => Math.abs(tick) <= limit);

  const dateLabel = (iso: string, index: number, className: string) => {
    const date = parseLocalDate(iso);
    return (
      <text x={center(index)} y={HEIGHT - LABELS + 20} textAnchor="middle" className={className}>
        <tspan x={center(index)}>{date.toLocaleDateString('en-US', { month: 'short' })}</tspan>
        <tspan x={center(index)} dy="16">{date.getFullYear()}</tspan>
      </text>
    );
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([historyRowsToCsv(symbol, history)], { type: 'text/csv;charset=utf-8' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `${symbol.toUpperCase()}-earnings-event-study.csv`;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  return (
    <section aria-labelledby="history-title">
      <div className={page.sectionHead}>
        <h2 id="history-title">
          {hasImplied ? `What options implied, and what ${name} did` : `How far ${name} moved after past reports`}{' '}
          <MetricHelp metric="history" align="left" />
        </h2>
        <button type="button" className={page.textButton} onClick={download} aria-label={`Export ${symbol} event study as CSV`}>
          <Download aria-hidden="true" size={14} /> CSV
        </button>
      </div>
      <div className={styles.key}>
        {hasImplied && <span><i className={styles.keyBand} />Implied range</span>}
        {hasModel && <span><i className={styles.keyModel} />Model forecast</span>}
        <span><i className={styles.keyInside} />{hasImplied ? 'Actual, inside' : 'Actual move'}</span>
        {hasOutside && <span><i className={styles.keyOutside} />Actual, outside</span>}
      </div>

      <div ref={viewport} className={styles.viewport}>
        <div className={styles.plot} style={{ width: W }} role="group" aria-label="Earnings reports">
          <svg aria-hidden="true" viewBox={`0 0 ${W} ${HEIGHT}`} width={W} height={HEIGHT}>
            {ticks.map((tick) => (
              <g key={tick}>
                <line x1={AXIS} x2={W} y1={y(tick)} y2={y(tick)} stroke={tick === 0 ? 'var(--ink-3)' : 'var(--line)'} />
                <text x={AXIS - 8} y={y(tick) + 4} textAnchor="end" className={styles.axis}>{tick === 0 ? '0%' : signed(tick, 0)}</text>
              </g>
            ))}
            {history.map((point, index) => {
              const x = center(index);
              const outside = isOutside(point);
              const color = outside ? 'var(--flag)' : 'var(--ink)';
              return (
                <g key={point.date}>
                  {point.implied != null && (
                    <rect x={x - band} width={band * 2} y={y(point.implied)} height={Math.max(1, y(-point.implied) - y(point.implied))}
                      className={point === selected ? styles.bandSelected : styles.band} />
                  )}
                  {point.model != null && [point.model, -point.model].map((value) => (
                    <line key={value} x1={x - band - 5} x2={x + band + 5} y1={y(value)} y2={y(value)} className={styles.model} />
                  ))}
                  <line x1={x} x2={x} y1={y(0)} y2={y(point.actual)} stroke={color} strokeWidth="2" />
                  <circle cx={x} cy={y(point.actual)} r="5.5" fill={color} />
                  {outside && (
                    <text x={x} y={y(point.actual) + (point.actual < 0 ? 21 : -12)} textAnchor="middle" className={styles.outside}>
                      {signed(point.actual)}
                    </text>
                  )}
                  {dateLabel(point.date, index, point === selected ? styles.dateSelected : styles.date)}
                </g>
              );
            })}
            {next && (
              <g>
                <rect x={center(history.length) - band} width={band * 2} y={y(next.move)} height={y(-next.move) - y(next.move)} className={styles.next} />
                <text x={center(history.length)} y={y(next.move) - 8} textAnchor="middle" className={styles.nextLabel}>{'\u00b1'}{percent(next.move)}</text>
                {dateLabel(next.date, history.length, styles.nextLabel)}
              </g>
            )}
          </svg>
          <div className={styles.controls} style={{ left: AXIS, width: column * history.length }}>
            {history.map((point) => (
              <button
                key={point.date}
                type="button"
                aria-label={`${point.q} \u00b7 ${point.date}`}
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
      {relatedResearch && <div className={styles.related}>{relatedResearch}</div>}
    </section>
  );
}
