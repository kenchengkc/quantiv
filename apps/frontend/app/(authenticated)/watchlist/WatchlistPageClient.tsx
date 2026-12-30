'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { GripVertical, X, Plus, ChevronUp, ChevronDown, Check } from 'lucide-react';
import { companyName } from '@/lib/companyNames';
import { snapshotSpot, type SnapshotPrice } from '@/lib/snapshotSpot';
import {
  displayForecastLabel,
  finiteDisplayForecast,
  resolveDisplayForecastCompat,
  type DisplayForecastFields,
  type DisplayForecastMethod,
} from '@/lib/displayForecast';
import {
  daysUntilEarnings,
  resolveTickerEvent,
  matchedResearchTiming,
  type CalendarReference,
  type CalendarReferenceEvent,
} from '@/lib/calendarReference';
import { etDateIso } from '@/lib/marketHours';
import { useEnsureCompanyNames } from '@/lib/useCompanyNames';
import { useWatchlist } from '@/lib/watchlist';
import { TickerLogo } from '@/components/TickerLogo';

type SymbolSummary = SnapshotPrice & {
  symbol: string;
  expected_move?: DisplayForecastFields & {
    earnings_date?: string;
    straddle_pct?: number | null;
    iv_pct?: number | null;
    em_ml_pct?: number | null;
    em_ml_abs?: number | null;
    model_horizon?: number | null;
    forecast_frozen?: boolean;
    ml_snapshot_date?: string | null;
    p10?: number | null;
    p25?: number | null;
    p50?: number | null;
    p75?: number | null;
    p90?: number | null;
    dte?: number | null;
    timing?: string;
    lead_time_days?: number;
  };
  earnings_history?: Array<{ date: string; timing?: string; actual?: number | null; eps_actual?: number | null; revenue_actual?: number | null }>;
  next_earnings?: string | null;
  next_earnings_timing?: string;
};

type Tick = { price: number | null; change: number | null; changePct: number | null };

type WatchlistMlResponse = {
  symbol: string;
  horizon_days: number;
  em_ml_pct: number;
  em_ml_abs: number | null;
  quantiles: Record<string, number>;
  spot_used: number | null;
  feature_snapshot_date: string | null;
  earnings_date: string | null;
  source: 'computed' | 'cached' | 'nightly_fallback';
  inference_mode?: 'snapshot_rescore' | 'spot_updated_snapshot' | 'nightly_snapshot';
  market_data_mode?: 'end_of_day';
  decision_scope?: 'end_of_day_research';
  live_trading_eligible?: false;
  updated_inputs?: Array<'spot' | 'spot_for_dollar_scaling'>;
  fallback_kind?: 'static_ml' | 'straddle';
  fallback_reason?: string;
  served_at: string;
  snapshot_age_days?: number | null;
};

type WatchlistMlState = {
  key: string;
  status: 'loading' | 'ready' | 'unavailable';
  response: WatchlistMlResponse | null;
  error?: string | null;
};

type WatchlistMlCandidate = {
  key: string;
  symbol: string;
  horizon: number;
  earningsDate: string;
  spot: number;
};

function parseLocalDate(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return new Date(y, (m ?? 1) - 1, d ?? 1);
}
function shortDate(iso?: string | null) {
  if (!iso) return null;
  return parseLocalDate(iso).toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
  });
}
function timingText(t?: string | null) {
  const k = (t || '').toLowerCase();
  if (k === 'bmo' || k === 'before_market_open' || k === 'before_open') return 'Before open';
  if (k === 'amc' || k === 'after_market_close' || k === 'after_close') return 'After close';
  return null;
}

function watchlistForecastLabel(
  useLiveMl: boolean,
  staticMethod: DisplayForecastMethod | null | undefined,
): string {
  if (useLiveMl) return 'Spot-updated ML';
  return staticMethod ? displayForecastLabel(staticMethod) : '';
}

function MarketStatusBadge({ marketOpen }: { marketOpen: boolean | null }) {
  const visible = marketOpen === false;

  return (
    <span
      aria-hidden={!visible}
      title={visible ? 'US equity regular session is 09:30–16:00 ET. After the close, quotes may still update briefly while feeds settle.' : undefined}
      style={{
        visibility: visible ? 'visible' : 'hidden',
        display: 'inline-flex',
        alignItems: 'center',
        gap: 5,
        minHeight: 20,
        padding: '2px 8px',
        borderRadius: 999,
        border: '1px solid var(--line)',
        background: 'var(--bg-2)',
        color: 'var(--ink-3)',
        letterSpacing: '0.08em',
        fontSize: 9.5,
        whiteSpace: 'nowrap',
      }}
    >
      <span style={{
        width: 6, height: 6, borderRadius: 999,
        background: 'var(--ink-4)',
      }} />
      MARKET CLOSED · LAST CLOSE
    </span>
  );
}

function QuoteSkeleton({ width = 72, delayMs = 0 }: { width?: number; delayMs?: number }) {
  return (
    <span
      aria-hidden="true"
      style={{
        display: 'inline-block',
        width,
        height: 10,
        borderRadius: 999,
        background: 'var(--bg-3)',
        animation: 'earnings-grid-pulse 1.1s ease-in-out infinite',
        animationDelay: `${delayMs}ms`,
      }}
    />
  );
}

// Circular icon button used by the row action cluster. Variant determines
// fill/outline style; `enabled` toggles disabled/outline treatment.
function CircleButton({
  children,
  onClick,
  disabled = false,
  variant = 'neutral',
  title,
  ariaLabel,
  ...rest
}: {
  children: React.ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  variant?: 'neutral' | 'danger' | 'confirm';
  title?: string;
  ariaLabel?: string;
} & Omit<
  React.ButtonHTMLAttributes<HTMLButtonElement>,
  'onClick' | 'disabled' | 'title' | 'aria-label' | 'children' | 'style' | 'type'
>) {
  const base = {
    width: 'var(--wl-action, 32px)',
    height: 'var(--wl-action, 32px)',
    display: 'grid',
    placeItems: 'center',
    borderRadius: 999,
    cursor: disabled ? 'default' : 'pointer',
    transition: 'background 140ms ease, border-color 140ms ease, color 140ms ease, transform 120ms ease',
    flexShrink: 0,
  } as const;

  const variants: Record<
    'neutral' | 'danger' | 'confirm',
    { bg: string; border: string; color: string }
  > = {
    neutral: { bg: 'var(--bg-3)', border: 'transparent', color: 'var(--ink-2)' },
    danger: {
      bg: 'color-mix(in srgb, var(--down) 22%, transparent)',
      border: 'transparent',
      color: 'var(--down)',
    },
    confirm: {
      bg: 'color-mix(in srgb, var(--up) 22%, transparent)',
      border: 'transparent',
      color: 'var(--up)',
    },
  };

  const style = disabled
    ? {
        ...base,
        background: 'transparent',
        border: '1px solid var(--line)',
        color: 'var(--ink-4)',
        opacity: 0.55,
      }
    : {
        ...base,
        background: variants[variant].bg,
        border: `1px solid ${variants[variant].border}`,
        color: variants[variant].color,
      };

  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      onDragStart={(e) => e.preventDefault()}
      title={title}
      aria-label={ariaLabel ?? title}
      style={style}
      {...rest}
    >
      {children}
    </button>
  );
}

function RowActions({
  canUp,
  canDown,
  pendingDelete,
  onUp,
  onDown,
  onDeleteClick,
  ticker,
}: {
  canUp: boolean;
  canDown: boolean;
  pendingDelete: boolean;
  onUp: () => void;
  onDown: () => void;
  onDeleteClick: () => void;
  ticker: string;
}) {
  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'flex-end',
        gap: 6,
      }}
      onDragStart={(e) => e.preventDefault()}
    >
      <CircleButton
        onClick={canUp ? onUp : undefined}
        disabled={!canUp}
        title={`Move ${ticker} up`}
      >
        <ChevronUp size={16} />
      </CircleButton>
      <CircleButton
        onClick={canDown ? onDown : undefined}
        disabled={!canDown}
        title={`Move ${ticker} down`}
      >
        <ChevronDown size={16} />
      </CircleButton>
      <CircleButton
        onClick={onDeleteClick}
        variant={pendingDelete ? 'confirm' : 'danger'}
        title={pendingDelete ? `Confirm remove ${ticker}` : `Remove ${ticker}`}
        // Tag the confirm button so the page-level outside-click effect
        // can recognize a click on the check and not cancel the pending
        // delete. The attribute is omitted in danger (X) mode so a click
        // on the X always reaches React's onClick to arm pendingDelete.
        data-watchlist-confirm={pendingDelete ? ticker : undefined}
      >
        {pendingDelete ? <Check size={16} /> : <X size={16} />}
      </CircleButton>
    </div>
  );
}

function WatchlistLoadingRows() {
  const bar = (
    delayMs: number,
    width: number | string,
    height: number,
    borderRadius: number | string = 4,
  ) => ({
    width,
    height,
    borderRadius,
    background: 'var(--bg-3)',
    animation: 'earnings-grid-pulse 1.1s ease-in-out infinite',
    animationDelay: `${delayMs}ms`,
  });

  return (
    <ul aria-label="Loading watchlist" data-wl-grid="true">
      {Array.from({ length: 4 }).map((_, i) => (
        <li key={i}>
          <span className="qv-wl-cell-drag" style={bar(i * 35, 22, 20)} />
          <span style={bar(i * 35 + 15, 40, 40, 8)} />
          <span className="qv-wl-name" style={{ display: 'grid', gap: 7 }}>
            <span style={bar(i * 35 + 25, 74, 18)} />
            <span style={bar(i * 35 + 45, 'min(180px, 80%)', 13)} />
          </span>

          <span className="qv-wl-price" style={{ display: 'grid', gap: 6 }}>
            <span style={bar(i * 35 + 35, 76, 18, 999)} />
            <span style={bar(i * 35 + 55, 112, 12, 999)} />
          </span>

          <span className="qv-wl-cell-reports" style={{ display: 'grid', gap: 5 }}>
            <span style={bar(i * 35 + 45, 62, 13)} />
            <span style={bar(i * 35 + 65, 'min(128px, 100%)', 17)} />
            <span style={bar(i * 35 + 85, 'min(86px, 100%)', 16)} />
          </span>
          <span style={bar(i * 35 + 75, 66, 24)} />
          <span style={bar(i * 35 + 95, '100%', 32, 999)} />
        </li>
      ))}
    </ul>
  );
}

export default function WatchlistPage() {
  // Triggers the EDGAR ticker-names fetch + re-render so watched tickers
  // outside the S&P 500 (small/mid-caps, ADRs) render their full names.
  useEnsureCompanyNames();

  const { symbols: tickers, isLoaded: hydrated, remove: removeOne, reorder: reorderAll } = useWatchlist();
  const [summaries, setSummaries] = useState<Record<string, SymbolSummary>>({});
  const [calendarReadSettled, setCalendarReadSettled] = useState(false);
  const [calendarEvents, setCalendarEvents] = useState<CalendarReferenceEvent[]>([]);
  const [live, setLive] = useState<Record<string, Tick>>({});
  const [liveMl, setLiveMl] = useState<Record<string, WatchlistMlState>>({});
  const mlFetchRef = useRef<{ key: string; at: number }>({ key: '', at: 0 });
  const [dragIdx, setDragIdx] = useState<number | null>(null);
  const [overIdx, setOverIdx] = useState<number | null>(null);
  // Ticker awaiting delete confirmation — X click arms it, ✓ click confirms.
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const [marketOpen, setMarketOpen] = useState<boolean | null>(null);

  // While a delete is armed, a click/tap anywhere outside the confirm
  // button (or Escape) cancels and reverts the check back to an X.
  // The confirm button itself is tagged with `data-watchlist-confirm`,
  // so target.closest() identifies same-button clicks and leaves them
  // alone (those reach React's onClick, which performs the removal).
  // Listener is only attached while pendingDelete is non-null.
  useEffect(() => {
    if (!pendingDelete) return;
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Element | null;
      if (target && target.closest('[data-watchlist-confirm]')) return;
      setPendingDelete(null);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPendingDelete(null);
    };
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [pendingDelete]);

  // Published calendar dates are the Reports-column identity. Symbol JSON can
  // still carry a superseded research print, which used to render as "-19d".
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch('/calendar-reference.json', { cache: 'no-store' });
        if (!res.ok) return;
        const json = (await res.json()) as CalendarReference;
        if (!cancelled && Array.isArray(json.events)) setCalendarEvents(json.events);
      } catch {
        // Keep research dates until the independent calendar is readable.
      } finally {
        if (!cancelled) setCalendarReadSettled(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Load per-symbol summary from pre-generated /symbols/*.json
  useEffect(() => {
    if (!hydrated || tickers.length === 0) return;
    let cancelled = false;
    (async () => {
      const missing = tickers.filter((t) => !(t in summaries));
      const loaded = await Promise.all(
        missing.map(async (t): Promise<[string, SymbolSummary] | null> => {
          try {
            const res = await fetch(`/symbols/${t}.json`);
            if (!res.ok) return null;
            const json = (await res.json()) as SymbolSummary;
            return [t, json];
          } catch {
            return null;
          }
        }),
      );
      if (!cancelled) {
        const entries = loaded.filter((item): item is [string, SymbolSummary] => item !== null);
        if (entries.length > 0) {
          setSummaries((s) => ({ ...s, ...Object.fromEntries(entries) }));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [tickers, hydrated, summaries]);

  // Batch-fetch live prices: aggressive poll until populated, then slow
  // background loop + refetch on focus so prices stay current as the cron
  // updates Redis.
  useEffect(() => {
    if (!hydrated || tickers.length === 0) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    let lastOpen = true;
    let lastQuoteRefreshActive = true;
    const fetchOnce = async (): Promise<{ pending: number; open: boolean; quoteRefreshActive: boolean }> => {
      try {
        const res = await fetch(
          `/api/stocks/batch-price?symbols=${tickers.join(',')}&context=watchlist`,
          { cache: 'no-store' },
        );
        if (!res.ok) {
          return { pending: 0, open: lastOpen, quoteRefreshActive: lastQuoteRefreshActive };
        }
        const json = (await res.json()) as {
          pending?: number;
          marketOpen?: boolean;
          quoteRefreshActive?: boolean;
          data: {
            symbol: string;
            price: number | null;
            change: number | null;
            changePct: number | null;
          }[];
        };
        if (cancelled) {
          return { pending: 0, open: lastOpen, quoteRefreshActive: lastQuoteRefreshActive };
        }
        setLive((prev) => {
          const next: Record<string, Tick> = { ...prev };
          const seen = new Set<string>();
          for (const t of json.data) {
            seen.add(t.symbol);
            next[t.symbol] = {
              price: t.price,
              change: t.change,
              changePct: t.changePct,
            };
          }
          for (const symbol of tickers) {
            if (!seen.has(symbol) && !next[symbol]) {
              next[symbol] = { price: null, change: null, changePct: null };
            }
          }
          return next;
        });
        const open = json.marketOpen ?? true;
        const refreshOn = json.quoteRefreshActive ?? open;
        lastOpen = open;
        lastQuoteRefreshActive = refreshOn;
        setMarketOpen(open);
        return { pending: json.pending ?? 0, open, quoteRefreshActive: refreshOn };
      } catch {
        setLive((prev) => {
          const next: Record<string, Tick> = { ...prev };
          for (const symbol of tickers) {
            if (!next[symbol]) next[symbol] = { price: null, change: null, changePct: null };
          }
          return next;
        });
        return { pending: 0, open: lastOpen, quoteRefreshActive: lastQuoteRefreshActive };
      }
    };

    const fastPoll = async (attempt = 0) => {
      if (cancelled) return;
      if (document.visibilityState !== 'visible') {
        timer = setTimeout(() => fastPoll(attempt), 30_000);
        return;
      }
      const { pending, quoteRefreshActive: refreshOn } = await fetchOnce();
      if (refreshOn && pending > 0 && attempt < 30) {
        const delay = attempt < 10 ? 2_000 : 8_000;
        timer = setTimeout(() => fastPoll(attempt + 1), delay);
      } else {
        const slowLoop = () => {
          if (cancelled) return;
          const interval = lastQuoteRefreshActive ? 30_000 : 300_000;
          timer = setTimeout(async () => {
            if (document.visibilityState === 'visible') {
              await fetchOnce();
            }
            slowLoop();
          }, interval);
        };
        slowLoop();
      }
    };
    fastPoll();

    const onVisible = () => {
      if (document.visibilityState === 'visible' && !cancelled) fetchOnce();
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onVisible);

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onVisible);
    };
  }, [tickers, hydrated]);

  const todayIso = etDateIso();
  const reports = useMemo(() => Object.fromEntries(tickers.map((symbol) =>
    [symbol, resolveTickerEvent(symbol, summaries[symbol], calendarEvents, todayIso)] as const
  )), [calendarEvents, summaries, tickers, todayIso]);

  const mlCandidates = useMemo<WatchlistMlCandidate[]>(() => {
    if (!calendarReadSettled || !hydrated || tickers.length === 0) return [];
    const out: WatchlistMlCandidate[] = [];
    for (const symbol of tickers) {
      const summary = summaries[symbol];
      const em = summary?.expected_move;
      const { researchTiming, earningsDate } = reports[symbol];
      if (researchTiming === null || em?.forecast_frozen) continue;
      const horizon = em?.model_horizon;
      const liveSpot = live[symbol]?.price;
      const spot = liveSpot != null && liveSpot > 0 ? liveSpot : snapshotSpot(summary);
      if (!horizon || !earningsDate || spot == null || spot <= 0) continue;
      const roundedSpot = Math.round(spot * 10) / 10;
      out.push({
        key: `${symbol}:${earningsDate}:${researchTiming}:T${horizon}:${roundedSpot.toFixed(1)}`,
        symbol,
        horizon,
        earningsDate,
        spot: roundedSpot,
      });
      if (out.length >= 100) break;
    }
    return out;
  }, [calendarReadSettled, hydrated, live, reports, summaries, tickers]);

  useEffect(() => {
    if (!hydrated || mlCandidates.length === 0) return;
    const batchKey = mlCandidates.map((item) => item.key).join('|');
    const now = Date.now();
    if (batchKey === mlFetchRef.current.key && now - mlFetchRef.current.at < 30_000) return;
    if (now - mlFetchRef.current.at < 30_000) return;

    let cancelled = false;
    mlFetchRef.current = { key: batchKey, at: now };
    setLiveMl((prev) => {
      const next = { ...prev };
      for (const item of mlCandidates) {
        const current = next[item.symbol];
        if (current?.key === item.key && current.status === 'ready') continue;
        next[item.symbol] = {
          key: item.key,
          status: 'loading',
          response: current?.key === item.key ? current.response : null,
          error: null,
        };
      }
      return next;
    });

    (async () => {
      try {
        const res = await fetch('/api/ml/batch-predict', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          cache: 'no-store',
          body: JSON.stringify({
            allow_partial: true,
            items: mlCandidates.map((item) => ({
              symbol: item.symbol,
              horizon_days: item.horizon,
              spot_override: item.spot,
              earnings_date: item.earningsDate,
            })),
          }),
        });
        if (!res.ok) throw new Error(`batch-predict ${res.status}`);
        const json = (await res.json()) as {
          items?: {
            ok: boolean;
            symbol: string;
            response?: WatchlistMlResponse | null;
            error?: string | null;
          }[];
        };
        if (cancelled) return;
        const bySymbol = new Map(mlCandidates.map((item) => [item.symbol, item]));
        setLiveMl((prev) => {
          const next = { ...prev };
          for (const item of json.items ?? []) {
            const candidate = bySymbol.get(item.symbol);
            if (!candidate) continue;
            next[item.symbol] = item.ok && item.response
              ? {
                  key: candidate.key,
                  status: 'ready',
                  response: item.response,
                  error: null,
                }
              : {
                  key: candidate.key,
                  status: 'unavailable',
                  response: null,
                  error: item.error ?? null,
                };
          }
          return next;
        });
      } catch {
        if (cancelled) return;
        setLiveMl((prev) => {
          const next = { ...prev };
          for (const item of mlCandidates) {
            next[item.symbol] = {
              key: item.key,
              status: 'unavailable',
              response: null,
              error: null,
            };
          }
          return next;
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [hydrated, mlCandidates]);

  const remove = useCallback((t: string) => removeOne(t), [removeOne]);

  const reorder = useCallback(
    (from: number, to: number) => {
      if (from === to) return;
      const next = [...tickers];
      const [item] = next.splice(from, 1);
      next.splice(to, 0, item);
      reorderAll(next);
    },
    [tickers, reorderAll],
  );

  const total = hydrated ? tickers.length : 0;

  return (
    <div className="qv-m-pad" style={{ maxWidth: 960, margin: '0 auto', padding: '0 28px 60px' }}>
      {/* Header */}
      <div
        style={{
          padding: '24px 0 20px',
          borderBottom: '1px solid var(--line)',
          display: 'flex',
          alignItems: 'flex-end',
          justifyContent: 'space-between',
          gap: 24,
          flexWrap: 'wrap',
        }}
      >
        <div>
          {/* Same 22px height reserve as the Earnings kicker so the H1
              starts at the same y across all three nav pages, regardless
              of whether the MarketStatusBadge is currently rendered. */}
          <div
            style={{
              fontSize: 10,
              letterSpacing: '0.18em',
              textTransform: 'uppercase',
              color: 'var(--ink-3)',
              marginBottom: 14,
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              flexWrap: 'wrap',
              minHeight: 22,
            }}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/brand/QuantivIcon.webp"
              alt=""
              width={18}
              height={18}
              style={{
                display: 'inline-block',
                objectFit: 'contain',
                mixBlendMode: 'screen',
              }}
            />
            <span>Your list</span>
            <MarketStatusBadge marketOpen={marketOpen} />
          </div>
          <h1
            className="serif qv-m-h1"
            style={{
              margin: 0,
              fontSize: 56,
              fontWeight: 800,
              letterSpacing: '-0.032em',
              lineHeight: 0.94,
              textTransform: 'uppercase',
            }}
          >
            Watchlist
          </h1>
          <div
            style={{
              marginTop: 14,
              fontSize: 16,
              color: 'var(--ink-2)',
              maxWidth: 660,
              lineHeight: 1.55,
              letterSpacing: '-0.005em',
            }}
          >
            The tickers you’re tracking, with live quotes and the next earnings print at a glance.
          </div>
        </div>
        <div
          className="mono tnum"
          style={{ fontSize: 11, color: 'var(--ink-4)', letterSpacing: '0.08em' }}
        >
          {hydrated ? `${total} ${total === 1 ? 'ticker' : 'tickers'}` : 'LOADING'}
        </div>
      </div>

      {!hydrated ? <WatchlistLoadingRows /> : total === 0 ? <EmptyState /> : (
        <ul data-wl-grid="true">
          {tickers.map((t, i) => {
            const sum = summaries[t];
            const { published, researchTiming, earningsDate: earningsIso } = reports[t];
            const em = researchTiming !== null ? sum?.expected_move : undefined;
            const earningsLabel = shortDate(earningsIso);
            const timing = timingText(
              published ? (researchTiming ?? published.timing) : em?.timing ?? sum?.next_earnings_timing,
            );
            const dte = daysUntilEarnings(earningsIso, todayIso);
            const emMatches = researchTiming !== null;
            const tick = live[t];
            const quotePending = tick === undefined;
            const quoteDelay = (i % 12) * 35;
            const tickPctR = tick?.changePct != null
              ? Math.round(tick.changePct * 10000) / 10000
              : null;
            const tickChgR = tick?.change != null
              ? Math.round(tick.change * 100) / 100
              : null;
            const tickFlat = tickPctR === 0 && (tickChgR === null || tickChgR === 0);
            // Prefer live Finnhub price when available; fall back to the
            // snapshot only after the live quote request has resolved.
            const spot = quotePending ? null : tick?.price ?? snapshotSpot(sum);
            const mlCandidate = mlCandidates.find((item) => item.symbol === t);
            const mlState = liveMl[t]?.key === mlCandidate?.key ? liveMl[t] : undefined;
            // Match the calendar and ticker hero: eligible ML or unavailable
            // for upcoming events, with frozen history for reported events.
            // Spot-updated ML is an interactive overlay and only replaces a
            // historical/no-data fallback; it does not rewrite the frozen static
            // publication snapshot.
            const liveMlPct =
              emMatches &&
              mlState?.status === 'ready' &&
              mlState.response?.source !== 'nightly_fallback'
                ? finiteDisplayForecast(mlState.response?.em_ml_pct)
                : null;
            const reportedEvent = sum?.earnings_history?.find((row) =>
              row.date.slice(0, 10) === earningsIso && matchedResearchTiming(sum.symbol, row.date, row.timing, published) !== null);
            const staticDisplay = resolveDisplayForecastCompat(
              emMatches ? { ...em, actual: reportedEvent?.actual, eps_actual: reportedEvent?.eps_actual,
                revenue_actual: reportedEvent?.revenue_actual } : null,
              null, earningsIso,
            );
            const staticIsHistorical =
              staticDisplay.method === 'historical' ||
              staticDisplay.method === 'historical_prior';
            const useLiveMl =
              liveMlPct != null &&
              (staticDisplay.pct == null || staticIsHistorical);
            const movePct = useLiveMl ? liveMlPct : staticDisplay.pct;
            const moveLabel = watchlistForecastLabel(useLiveMl, staticDisplay.method);
            const up = tickPctR !== null && !tickFlat && tickPctR >= 0;
            const quoteColor = tickPctR === null
              ? 'var(--ink-4)'
              : tickFlat ? 'var(--ink-4)' : up ? 'var(--up)' : 'var(--down)';
            const isDragging = dragIdx === i;
            const isOver = overIdx === i && dragIdx !== null && dragIdx !== i;

            return (
              <li
                key={t}
                draggable
                onDragStart={(e) => {
                  setDragIdx(i);
                  e.dataTransfer.effectAllowed = 'move';
                  e.dataTransfer.setData('text/plain', String(i));
                }}
                onDragEnter={() => setOverIdx(i)}
                onDragOver={(e) => {
                  e.preventDefault();
                  e.dataTransfer.dropEffect = 'move';
                }}
                onDragLeave={(e) => {
                  if (e.currentTarget === e.target) setOverIdx((x) => (x === i ? null : x));
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  const from = Number(e.dataTransfer.getData('text/plain'));
                  if (!Number.isNaN(from)) reorder(from, i);
                  setDragIdx(null);
                  setOverIdx(null);
                }}
                onDragEnd={() => {
                  setDragIdx(null);
                  setOverIdx(null);
                }}
                style={{
                  background: isOver ? 'var(--bg-3)' : 'transparent',
                  opacity: isDragging ? 0.35 : 1,
                  transition: 'background 120ms ease, opacity 120ms ease',
                  cursor: 'grab',
                }}
              >
                <span
                  aria-hidden
                  className="qv-wl-cell-drag"
                  title="Drag to reorder"
                  style={{
                    width: 30,
                    height: 40,
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    borderRadius: 7,
                    color: isDragging ? 'var(--accent)' : 'var(--ink-3)',
                    background: isDragging
                      ? 'color-mix(in oklab, var(--accent) 14%, transparent)'
                      : 'color-mix(in oklab, var(--bg-3) 44%, transparent)',
                    border: '1px solid var(--line)',
                    opacity: isDragging ? 1 : 0.88,
                    cursor: 'grab',
                  }}
                >
                  <GripVertical size={22} strokeWidth={2.3} />
                </span>

                <Link
                  href={`/${t}`}
                  aria-label={`Open ${t}`}
                  style={{ display: 'inline-flex' }}
                  onDragStart={(e) => e.preventDefault()}
                >
                  <TickerLogo
                    ticker={t}
                    size={40}
                    radius={8}
                    loading="eager"
                    fallbackStyle={{
                      fontSize: Math.max(10, 40 * 0.32),
                      fontWeight: 700,
                      letterSpacing: 0,
                    }}
                  />
                </Link>

                <Link
                  href={`/${t}`}
                  className="qv-wl-name"
                  style={{ textDecoration: 'none', display: 'block' }}
                  onDragStart={(e) => e.preventDefault()}
                >
                  <div
                    className="serif"
                    style={{
                      fontSize: 19,
                      fontWeight: 700,
                      color: 'var(--ink)',
                      letterSpacing: '-0.01em',
                      lineHeight: 1.1,
                    }}
                  >
                    {t}
                  </div>
                  <div
                    style={{
                      fontSize: 11,
                      color: 'var(--ink-3)',
                      marginTop: 2,
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {companyName(t)}
                  </div>
                </Link>

                <div
                  className="qv-wl-price"
                  style={{
                    minHeight: 42,
                    display: 'grid',
                    alignContent: 'center',
                    gap: 4,
                  }}
                >
                  <div
                    className="serif tnum"
                    style={{
                      height: 20,
                      lineHeight: '20px',
                      fontSize: 15,
                      fontWeight: 600,
                      color: 'var(--ink)',
                      maxWidth: '100%',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {quotePending ? (
                      <QuoteSkeleton width={76} delayMs={quoteDelay} />
                    ) : (
                      <span style={{ animation: 'earnings-grid-fade-in 160ms ease-out' }}>
                        {spot !== null ? `$${spot.toFixed(2)}` : '—'}
                      </span>
                    )}
                  </div>
                  <div
                    className="mono tnum"
                    aria-hidden={quotePending || tickPctR === null}
                    style={{
                      height: 16,
                      lineHeight: '16px',
                      fontSize: 11,
                      color: quoteColor,
                      maxWidth: '100%',
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {quotePending ? (
                      <QuoteSkeleton width={112} delayMs={quoteDelay + 20} />
                    ) : tickPctR !== null ? (
                      <span style={{ animation: 'earnings-grid-fade-in 160ms ease-out' }}>
                        {tickFlat ? '–' : up ? '▲' : '▼'}{' '}
                        {tickChgR !== null ? `$${Math.abs(tickChgR).toFixed(2)} ` : ''}
                        ({Math.abs(tickPctR * 100).toFixed(2)}%)
                      </span>
                    ) : (
                      <span style={{ animation: 'earnings-grid-fade-in 160ms ease-out' }}>—</span>
                    )}
                  </div>
                </div>

                <div className="qv-wl-cell-reports">
                  <div
                    style={{
                      height: 14,
                      lineHeight: '14px',
                      fontSize: 10,
                      letterSpacing: '0.14em',
                      textTransform: 'uppercase',
                      color: 'var(--ink-3)',
                      marginBottom: 2,
                    }}
                  >
                    Reports
                  </div>
                  <div
                    className="mono tnum"
                    style={{
                      height: 17,
                      lineHeight: '17px',
                      fontSize: 12,
                      color: 'var(--ink-2)',
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {earningsLabel ?? '—'}
                    {earningsLabel && dte !== null && <span className="qv-wl-days"> · {dte}d</span>}
                  </div>
                  <div
                    aria-hidden={!timing}
                    style={{
                      height: 16,
                      lineHeight: '16px',
                      fontSize: 10.5,
                      color: 'var(--ink-4)',
                      marginTop: 2,
                      visibility: timing ? 'visible' : 'hidden',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {timing ?? 'Before open'}
                  </div>
                </div>

                <div
                  style={{
                    minWidth: 0,
                    minHeight: 42,
                    display: 'grid',
                    alignContent: 'center',
                    justifyItems: 'start',
                    gap: 2,
                  }}
                >
                  <div
                    className="serif tnum"
                    style={{
                      height: 24,
                      lineHeight: '24px',
                      fontSize: 20,
                      fontWeight: 700,
                      color: 'var(--ink)',
                      textAlign: 'left',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {movePct !== null ? (
                      <>
                        ±{(movePct * 100).toFixed(1)}
                        <span style={{ fontSize: 11, color: 'var(--ink-3)', marginLeft: 1 }}>
                          %
                        </span>
                      </>
                    ) : (
                      <span style={{ fontSize: 12, color: 'var(--ink-4)' }}>—</span>
                    )}
                  </div>
                  <div
                    aria-hidden={!moveLabel}
                    style={{
                      lineHeight: '14px',
                      fontSize: 9,
                      letterSpacing: '0.08em',
                      textTransform: 'uppercase',
                      color: useLiveMl
                        ? 'var(--accent)'
                        : staticDisplay.method === 'options_math' ||
                            staticDisplay.method === 'options_indicative' ||
                            staticDisplay.method === 'straddle_implied'
                          ? 'var(--brand-blue-1)'
                          : 'var(--ink-4)',
                      visibility: moveLabel ? 'visible' : 'hidden',
                    }}
                  >
                    {moveLabel || 'Expected move'}
                  </div>
                </div>

                <RowActions
                  canUp={i > 0}
                  canDown={i < tickers.length - 1}
                  pendingDelete={pendingDelete === t}
                  onUp={() => reorder(i, i - 1)}
                  onDown={() => reorder(i, i + 1)}
                  onDeleteClick={() => {
                    if (pendingDelete === t) {
                      setPendingDelete(null);
                      remove(t);
                    } else {
                      setPendingDelete(t);
                    }
                  }}
                  ticker={t}
                />
              </li>
            );
          })}
        </ul>
      )}

      {total > 0 && (
        <div
          style={{
            marginTop: 24,
            fontSize: 11,
            color: 'var(--ink-3)',
            display: 'flex',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 8,
          }}
        >
          <span style={{ fontStyle: 'italic' }}>
            Use arrows or drag to reorder · click × then ✓ to remove
          </span>
          <span>
            Add from any ticker page with{' '}
            <Plus
              size={11}
              style={{ display: 'inline', verticalAlign: '-1px', marginRight: 2 }}
            />
          </span>
        </div>
      )}
    </div>
  );
}

function EmptyState() {
  return (
    <div
      style={{
        marginTop: 40,
        padding: '60px 24px',
        border: '1px dashed var(--line)',
        borderRadius: 12,
        textAlign: 'center',
      }}
    >
      <div
        className="serif"
        style={{
          fontSize: 22,
          fontWeight: 700,
          letterSpacing: '-0.01em',
          marginBottom: 8,
        }}
      >
        Nothing on your watchlist yet
      </div>
      <div style={{ color: 'var(--ink-3)', fontSize: 13, marginBottom: 20 }}>
        Open any ticker and tap the{' '}
        <Plus size={12} style={{ display: 'inline', verticalAlign: '-1px' }} /> icon next
        to its name to add it here.
      </div>
      <Link
        href="/"
        className="chip"
        style={{ textDecoration: 'none', display: 'inline-flex' }}
      >
        Browse earnings
      </Link>
    </div>
  );
}
