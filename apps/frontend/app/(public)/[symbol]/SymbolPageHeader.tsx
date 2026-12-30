'use client';

import { useEffect, useMemo, useState } from 'react';
import type { CSSProperties } from 'react';
import { ChevronLeft } from 'lucide-react';
import type { MetricKey } from '@/lib/metricGlossary';
import { MetricHelp } from '@/components/MetricExplainer';
import { TickerLogo } from '@/components/TickerLogo';
import type { ProviderEnrichment } from './symbolPageTypes';
import styles from './TickerPage.module.css';

export function SkeletonBlock({
  width = '100%',
  height,
  radius = 6,
}: {
  width?: string | number;
  height: number;
  radius?: number;
}) {
  return (
    <div
      aria-hidden="true"
      style={{
        width,
        height,
        borderRadius: radius,
        background: 'var(--bg-3)',
        animation: 'earnings-grid-pulse 1.2s ease-in-out infinite',
      }}
    />
  );
}

function WatchlistButton({
  ticker,
  onToast,
}: {
  ticker: string;
  onToast: (msg: string) => void;
}) {
  const [added, setAdded] = useState<boolean>();
  const [busy, setBusy] = useState(false);
  const [animating, setAnimating] = useState(false);
  const [hovered, setHovered] = useState(false);

  const toggle = async () => {
    if (busy || animating) return;
    setBusy(true);

    try {
      const result = added
        ? await fetch(`/api/watchlist/${encodeURIComponent(ticker)}`, { method: 'DELETE' })
        : await fetch('/api/watchlist', {
            method: 'POST',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ symbol: ticker }),
          });
      if (result.status === 401) {
        window.location.assign(
          `/sign-in?redirect_url=${encodeURIComponent(window.location.pathname)}`,
        );
        return;
      }
      if (!result.ok)
        throw new Error(`watchlist update failed (${result.status})`);

      const { symbols } = (await result.json()) as { symbols: string[] };
      const saved = symbols.includes(ticker);
      setAdded(saved);
      if (!saved) {
        onToast(`${ticker} removed from watchlist`);
      } else {
        setAnimating(true);
        onToast(`${ticker} added to watchlist`);
        setTimeout(() => setAnimating(false), 700);
      }
    } catch {
      onToast('Watchlist update failed. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const size = 30;
  const dots = Array.from({ length: 6 }, (_, i) => {
    const angle = (i / 6) * Math.PI * 2;
    return {
      dx: `${Math.cos(angle) * 22}px`,
      dy: `${Math.sin(angle) * 22}px`,
      delay: i * 10,
    };
  });

  return (
    <button
      onClick={toggle}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      title={added ? 'Remove from watchlist' : 'Add to watchlist'}
      aria-label={busy ? 'Updating watchlist' : undefined}
      aria-pressed={added}
      disabled={busy || animating}
      style={{
        position: 'relative',
        width: size,
        height: size,
        display: 'grid',
        placeItems: 'center',
        borderRadius: '50%',
        background: 'transparent',
        padding: 0,
        border: 'none',
        cursor: 'pointer',
      }}
    >
      {!added && (
        <svg
          width={size}
          height={size}
          viewBox="0 0 24 24"
          fill="none"
          style={{
            position: 'absolute',
            inset: 0,
            color: hovered ? 'var(--ink)' : 'var(--ink-3)',
            transition: 'color 160ms ease',
          }}
        >
          <circle
            cx="12"
            cy="12"
            r="10"
            stroke="currentColor"
            strokeWidth="1.6"
          />
          <path
            d="M12 8v8M8 12h8"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      )}
      {animating &&
        dots.map((d, i) => (
          <span
            key={i}
            style={
              {
                position: 'absolute',
                width: 5,
                height: 5,
                borderRadius: 999,
                background: 'var(--up)',
                top: '50%',
                left: '50%',
                marginTop: -2.5,
                marginLeft: -2.5,
                '--dx': d.dx,
                '--dy': d.dy,
                animation: `splash-dot 550ms cubic-bezier(.2,.6,.3,1) ${d.delay}ms forwards`,
              } as CSSProperties
            }
          />
        ))}
      {animating && (
        <span
          style={{
            position: 'absolute',
            inset: 0,
            borderRadius: '50%',
            border: '2px solid var(--up)',
            animation: 'splash-ring 550ms cubic-bezier(.2,.6,.3,1) forwards',
          }}
        />
      )}
      {added && (
        <span
          style={{
            position: 'absolute',
            inset: 0,
            background: 'var(--up)',
            borderRadius: '50%',
            display: 'grid',
            placeItems: 'center',
            animation: animating
              ? 'pop-in 450ms cubic-bezier(.2,.8,.3,1.2) 180ms both'
              : 'none',
          }}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
            <path
              d="M5 12l5 5 9-11"
              stroke="#0b0e14"
              strokeWidth="2.6"
              strokeLinecap="round"
              strokeLinejoin="round"
              style={{
                strokeDasharray: 22,
                animation: animating
                  ? 'check-draw 320ms ease-out 280ms both'
                  : 'none',
              }}
            />
          </svg>
        </span>
      )}
    </button>
  );
}

export function Toast({
  message,
  onDone,
}: {
  message: string;
  onDone: () => void;
}) {
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    const t1 = setTimeout(() => setLeaving(true), 2000);
    const t2 = setTimeout(onDone, 2280);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
    };
  }, [onDone]);
  return (
    <div
      style={{
        position: 'fixed',
        top: 72,
        left: '50%',
        transform: 'translateX(-50%)',
        zIndex: 200,
        background: 'var(--bg-3)',
        border: '1px solid var(--line-2)',
        borderRadius: 8,
        padding: '10px 16px 10px 12px',
        display: 'flex',
        alignItems: 'center',
        gap: 10,
        fontSize: 12.5,
        color: 'var(--ink-2)',
        boxShadow: '0 16px 48px rgba(0,0,0,.5)',
        animation: leaving
          ? 'toast-out 280ms ease forwards'
          : 'toast-in 260ms cubic-bezier(.2,.8,.3,1) both',
      }}
    >
      <span
        style={{
          width: 18,
          height: 18,
          borderRadius: 999,
          background: 'var(--up)',
          display: 'grid',
          placeItems: 'center',
          flexShrink: 0,
        }}
      >
        <svg width="10" height="10" viewBox="0 0 24 24" fill="none">
          <path
            d="M5 12l5 5 9-11"
            stroke="#0b0e14"
            strokeWidth="3"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      {message}
    </div>
  );
}

function compactNumber(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '–';
  return new Intl.NumberFormat('en-US', {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value);
}

function ratioValue(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value) || value <= 0) return '–';
  return `${value.toFixed(2)}x`;
}

function ProviderSignalMetric({
  label,
  value,
  sub,
  tone,
  metric,
  helpAlign = 'right',
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: string;
  metric: MetricKey;
  helpAlign?: 'left' | 'right';
}) {
  return (
    <div
      style={{
        padding: '12px 14px',
        borderRadius: 8,
        border: '1px solid var(--line)',
        background: 'color-mix(in oklab, var(--bg-2) 72%, transparent)',
        minWidth: 0,
      }}
    >
      <div
        className="qv-metric-label-row"
        style={{
          fontSize: 9.5,
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
          color: 'var(--ink-4)',
        }}
      >
        <span>{label}</span>
        <MetricHelp metric={metric} align={helpAlign} />
      </div>
      <div
        className="serif tnum"
        style={{
          marginTop: 7,
          fontSize: 24,
          fontWeight: 700,
          lineHeight: 1,
          color: tone || 'var(--ink)',
        }}
      >
        {value}
      </div>
      {sub && (
        <div
          className="mono tnum"
          style={{
            marginTop: 8,
            fontSize: 11,
            color: 'var(--ink-4)',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
          }}
          title={sub}
        >
          {sub}
        </div>
      )}
    </div>
  );
}

export function ProviderSignalsPanel({
  enrichment,
}: {
  enrichment?: ProviderEnrichment | null;
}) {
  if (!enrichment) return null;
  const short = enrichment.short_interest;
  const flow = enrichment.options_flow;
  const actions = enrichment.corporate_actions;
  const hasSignals = short || flow || actions;
  if (!hasSignals) return null;

  const daysToCover = short?.days_to_cover ?? null;
  const pcVolume = flow?.put_call_volume_ratio ?? null;
  const pcOi = flow?.put_call_open_interest_ratio ?? null;
  const shortTone =
    daysToCover != null && daysToCover >= 5
      ? 'var(--flag)'
      : daysToCover != null && daysToCover >= 3
        ? 'var(--accent-hi)'
        : undefined;
  const flowTone =
    pcVolume != null && pcVolume >= 1.25
      ? 'var(--down)'
      : pcVolume != null && pcVolume <= 0.75
        ? 'var(--up)'
        : undefined;
  const sourceText = [
    ...(enrichment.sources ?? []),
    short?.settlement_date ? `short ${short.settlement_date}` : null,
    flow?.iv_coverage_pct != null
      ? `IV coverage ${flow.iv_coverage_pct.toFixed(0)}%`
      : null,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <section className={styles.section}>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          gap: 16,
          marginBottom: 16,
        }}
      >
        <div>
          <h3
            className="serif"
            style={{
              margin: '10px 0 0',
              fontSize: 20,
              fontWeight: 700,
              letterSpacing: '-0.01em',
            }}
          >
            Short interest, options flow, and corporate actions
          </h3>
        </div>
        {enrichment.signal_score != null && (
          <div
            className="mono tnum qv-signal-score"
            style={{ fontSize: 11, color: 'var(--ink-4)', textAlign: 'right' }}
          >
            <span>
              Positioning score {(enrichment.signal_score * 100).toFixed(0)}/100
            </span>
            <MetricHelp metric="providerSignalScore" />
          </div>
        )}
      </div>
      <div
        className="qv-m-2col"
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
          gap: 12,
        }}
      >
        <ProviderSignalMetric
          label="Days to cover"
          value={daysToCover == null ? '–' : daysToCover.toFixed(1)}
          sub={
            short?.shares != null
              ? `${compactNumber(short.shares)} shares short`
              : undefined
          }
          tone={shortTone}
          metric="daysToCover"
          helpAlign="left"
        />
        <ProviderSignalMetric
          label="P/C volume"
          value={ratioValue(pcVolume)}
          sub={
            flow?.total_put_volume != null || flow?.total_call_volume != null
              ? `${compactNumber(flow?.total_put_volume)} puts / ${compactNumber(flow?.total_call_volume)} calls`
              : undefined
          }
          tone={flowTone}
          metric="putCallVolume"
          helpAlign="left"
        />
        <ProviderSignalMetric
          label="P/C OI"
          value={ratioValue(pcOi)}
          sub={
            flow?.total_put_open_interest != null ||
            flow?.total_call_open_interest != null
              ? `${compactNumber(flow?.total_put_open_interest)} puts / ${compactNumber(flow?.total_call_open_interest)} calls`
              : undefined
          }
          metric="putCallOpenInterest"
        />
        <ProviderSignalMetric
          label="Dividends / splits"
          value={`${actions?.dividend_events ?? 0}/${actions?.split_events ?? 0}`}
          sub="recent provider events"
          metric="corporateActions"
        />
      </div>
      {sourceText && (
        <div
          className="mono"
          style={{ marginTop: 14, fontSize: 11, color: 'var(--ink-4)' }}
        >
          {sourceText}
        </div>
      )}
    </section>
  );
}

type SparkBar = { t: string; c: number };

function percentile(sorted: number[], q: number): number {
  if (sorted.length === 0) return 0;
  const pos = (sorted.length - 1) * q;
  const base = Math.floor(pos);
  const rest = pos - base;
  const next = sorted[base + 1];
  if (next == null) return sorted[base];
  return sorted[base] + rest * (next - sorted[base]);
}

function HeroSpark({ ticker, up, bars }: { ticker: string; up: boolean | null; bars: SparkBar[] }) {
  const points = useMemo(() => {
    const closes = bars.map((bar) => bar.c);
    const sorted = [...closes].sort((a, b) => a - b);
    const mid = closes.reduce((sum, value) => sum + value, 0) / closes.length;
    let lo = sorted[0];
    let hi = sorted[sorted.length - 1];
    if (sorted.length >= 8) {
      // A single stray print should not flatten the rest of the session.
      const q10 = percentile(sorted, 0.1);
      const q90 = percentile(sorted, 0.9);
      if (q90 > q10) {
        lo = q10 - (q90 - q10) * 0.32;
        hi = q90 + (q90 - q10) * 0.32;
      }
    }
    const missing = Math.max(Math.abs(mid) * 0.0015, 0.01) - (hi - lo);
    if (missing > 0) {
      lo -= missing / 2;
      hi += missing / 2;
    }
    return closes
      .map((close, i) => `${(i / (closes.length - 1)) * 100},${Math.max(0.04, Math.min(0.96, 1 - (close - lo) / (hi - lo))) * 36}`)
      .join(' ');
  }, [bars]);

  return (
    <svg viewBox="0 0 100 36" preserveAspectRatio="none" width="100%" height="36" role="img" aria-label={`${ticker} price during the latest session`}>
      <polyline points={points} fill="none" stroke={up == null ? 'var(--ink-3)' : up ? 'var(--up)' : 'var(--down)'} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function usePrevAppLocation(): { label: string; path: string } {
  const [loc, setLoc] = useState<{ label: string; path: string }>({
    label: 'Earnings Calendar',
    path: '/',
  });
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const prev = window.sessionStorage.getItem('quantiv:prevRoute');
    if (prev === '/screener') setLoc({ label: 'Screener', path: '/screener' });
    else if (prev === '/watchlist')
      setLoc({ label: 'Watchlist', path: '/watchlist' });
    else setLoc({ label: 'Earnings Calendar', path: '/' });
  }, []);
  return loc;
}

export function TickerHeader({
  name,
  symbol,
  spot,
  change,
  changePct,
  quotePending,
  quoteLabel,
  report,
  intradayBars,
  onBack,
  backLabel,
  onToast,
}: {
  name: string;
  symbol: string;
  spot: number | null;
  change: number | null;
  changePct: number | null;
  quotePending: boolean;
  quoteLabel: string;
  /** When the company reports, such as "Reports in 37 days, Thursday, February 4". */
  report: string;
  intradayBars: SparkBar[] | null;
  onBack: () => void;
  backLabel: string;
  onToast: (msg: string) => void;
}) {
  const hasChange = change != null && changePct != null;
  const flat = hasChange &&
    Math.round(change * 100) / 100 === 0 &&
    Math.round(changePct * 10000) / 10000 === 0;
  const up = hasChange && !flat ? change > 0 : null;
  const tone = up == null ? 'var(--ink-3)' : up ? 'var(--up)' : 'var(--down)';

  return (
    <header className={styles.header}>
      <div>
        <button type="button" className={styles.back} onClick={onBack}>
          <ChevronLeft aria-hidden="true" size={16} /> {backLabel}
        </button>
        <div className={styles.identity}>
          <TickerLogo
            ticker={symbol}
            size={48}
            radius={8}
            loading="eager"
            fallbackStyle={{ fontSize: 16, fontWeight: 600, letterSpacing: 0 }}
          />
          <h1>
            <span className="qv-detail-symbol">{symbol}</span>
            <WatchlistButton key={symbol} ticker={symbol} onToast={onToast} />
            {name !== symbol && <span className={styles.company}>{name}</span>}
          </h1>
        </div>
        <p className={styles.report}>{report}</p>
      </div>

      <div
        className={`${styles.quote} qv-detail-quote`}
        aria-busy={quotePending}
        aria-label={quotePending ? 'Loading live quote' : undefined}
      >
        {quotePending ? (
          <>
            <SkeletonBlock width={128} height={34} />
            <SkeletonBlock width={110} height={16} />
            <div className={styles.source}><SkeletonBlock width={156} height={14} /></div>
          </>
        ) : (
          <>
            <span className={`${styles.price} tnum`}>{spot == null ? 'No price' : `$${spot.toFixed(2)}`}</span>
            <span className={`${styles.change} tnum`} style={{ color: tone }}>
              {hasChange && `${up == null ? '' : up ? '+' : '\u2212'}${Math.abs(change).toFixed(2)} (${(Math.abs(changePct) * 100).toFixed(2)}%)`}
            </span>
            <span className={styles.source}>{quoteLabel}</span>
            {intradayBars && (
              <div className={styles.spark}><HeroSpark ticker={symbol} up={up} bars={intradayBars} /></div>
            )}
          </>
        )}
      </div>
    </header>
  );
}
