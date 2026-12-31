'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, ReactNode } from 'react';
import { useParams, useRouter } from 'next/navigation';
import SymbolResearchExport, { ComparableHistoryLink } from '@/components/SymbolResearchExport';
import type { ComparableResearchContext } from '@/lib/comparableResearch';
import { companyName } from '@/lib/companyNames';
import { isLiveQuote, quoteAsOf, type QuoteTiming } from '@/lib/quoteCachePolicy';
import { snapshotSpot } from '@/lib/snapshotSpot';
import { useQuoteExpiry } from '@/lib/useQuoteExpiry';
import {
  daysUntilEarnings,
  localTodayIso,
  resolveTickerEvent,
  matchedResearchTiming,
  type CalendarReference,
  type CalendarReferenceEvent,
} from '@/lib/calendarReference';
import {
  displayForecastLabel,
  finiteDisplayForecast,
  hasEarningsActuals,
  resolveDisplayForecastCompat,
  type DisplayForecastMethod,
} from '@/lib/displayForecast';
import { normalizeForecastQuantiles } from '@/lib/forecastQuantiles';
import { listingExchangeLabel } from '@/lib/listingExchanges';
import { useEnsureCompanyNames } from '@/lib/useCompanyNames';
import { useEnsureListingExchanges } from '@/lib/useListingExchanges';
import {
  DetailHero,
  KpiCard,
  ProviderSignalsPanel,
  Toast,
  usePrevAppLocation,
} from './SymbolPageHeader';
import { buildTermRows, TermFan } from './ForecastPanels';
import { buildHistorySeries, GreeksPanel, HistoryBlock, medianAbsoluteHistoryMove, priorHistoricalForecastWindow } from './HistoryRiskPanels';
import ScenarioRiskPanel, { scenarioInputs } from './ScenarioRiskPanel';
import ResearchSnapshotRibbon from './ResearchSnapshotRibbon';
import ResearchAvailability from './ResearchAvailability';
import RESEARCH_NOTES from '../../../../../config/symbol_research_notes.json';
import MoveComparisonChart from './MoveComparisonChart';
import { SymbolPageLoading, SymbolPageUnavailable } from './SymbolPageStates';
import type {
  IntradaySeries,
  LivePredictionResponse,
  LivePredictionState,
  LivePrice,
  PredictionMode,
  SymbolDetail,
} from './symbolPageTypes';
import { frozenForecastSpot, historicalMlForecast, optionObservationDate, parseLocalDate } from './symbolPageUtils';

const PREDICTION_INTERVAL_MS = 30_000;
const EMPTY_LIVE_PREDICTION: LivePredictionState = {
  status: 'idle',
  key: null,
  response: null,
  error: null,
  updatedAt: 0,
};
const EMPTY_CALENDAR_EVENTS: CalendarReferenceEvent[] = [];

function initialSymbolDetail(value: unknown, symbol: string): SymbolDetail | null {
  if (!value || typeof value !== 'object') return null;
  const detail = value as Partial<SymbolDetail>;
  if (typeof detail.symbol !== 'string') return null;
  if (detail.symbol.toUpperCase() !== symbol) return null;
  if (typeof detail.as_of_date !== 'string') return null;
  if (!Array.isArray(detail.straddle_features)) return null;
  return detail as SymbolDetail;
}

function livePredictionUnavailableMessage(status: number | null): string {
  if (status === 404) {
    return 'We don’t have updated model inputs for this earnings report yet.';
  }
  if (status === 400 || status === 422) {
    return 'The model can’t use the latest price with these saved inputs.';
  }
  return 'We couldn’t update the forecast with the latest price.';
}

function timingText(t?: string | null) {
  const k = (t || '').toLowerCase();
  if (k === 'bmo' || k === 'before_market_open' || k === 'before_open') return 'Before open';
  if (k === 'amc' || k === 'after_market_close' || k === 'after_close') return 'After close';
  return null;
}

type EarningsHistoryRow = NonNullable<SymbolDetail['earnings_history']>[number];

function quarterNumber(q?: string | null): number | null {
  const m = /^Q([1-4])$/i.exec((q ?? '').trim());
  return m ? Number(m[1]) : null;
}

function fullYear(year?: number | string | null): number | null {
  if (year == null) return null;
  const n = typeof year === 'number' ? year : Number(year);
  if (!Number.isFinite(n)) return null;
  return n < 100 ? 2000 + n : n;
}

function quarterFromRow(row?: EarningsHistoryRow | null): { q: number; year: number } | null {
  if (!row) return null;

  const fiscalQ = quarterNumber(row.fiscal_q);
  const fiscalYear = fullYear(row.fiscal_year);
  if (fiscalQ && fiscalYear) return { q: fiscalQ, year: fiscalYear };

  const m = /Q([1-4])\s*(\d{2,4})/i.exec(row.q ?? '');
  if (!m) return null;
  return { q: Number(m[1]), year: fullYear(m[2]) ?? 2000 + Number(m[2]) };
}

function incrementQuarter(q: { q: number; year: number }): {
  q: number;
  year: number;
} {
  if (q.q >= 4) return { q: 1, year: q.year + 1 };
  return { q: q.q + 1, year: q.year };
}

function formatQuarterLabel(q: { q: number; year: number }): string {
  return `Q${q.q} ${q.year}`;
}

function frozenHistoryForecastForEvent(row: EarningsHistoryRow | undefined, todayIso: string) {
  const eventIso = row?.date.slice(0, 10);
  if (!row || !eventIso || eventIso >= todayIso) return null;

  const timing = (row.timing ?? '').toLowerCase();
  const afterClose =
    timing === 'amc' ||
    timing === 'after_market_close' ||
    timing === 'after_close' ||
    timing.includes('after');
  const impliedAsOf = row.implied_as_of?.slice(0, 10) ?? null;
  const optionPointInTime =
    impliedAsOf != null &&
    (afterClose ? impliedAsOf <= eventIso : impliedAsOf < eventIso) &&
    (row.implied_quality_status == null ||
      row.implied_quality_status === 'decision_eligible_eod');

  const atmIv = finiteDisplayForecast(row.implied_atm_iv);
  const dte =
    row.implied_dte != null && Number.isFinite(row.implied_dte) && row.implied_dte > 0
      ? row.implied_dte
      : null;
  const ivPct =
    optionPointInTime && atmIv != null && dte != null
      ? atmIv * Math.sqrt(dte / 365)
      : null;
  const straddlePct = optionPointInTime
    ? finiteDisplayForecast(row.implied)
    : null;

  const mlSnapshot = row.ml_snapshot_date?.slice(0, 10) ?? null;

  return {
    row,
    ivPct,
    straddlePct,
    mlPct: historicalMlForecast(row),
    mlSnapshot,
  };
}

function eventLabelFor(data: SymbolDetail, earningsDate: string | null): string {
  if (!earningsDate) return 'Earnings date unconfirmed';
  const history = data.earnings_history ?? [];
  const eventDate = earningsDate.slice(0, 10);
  const exact = history.find((row) => row.date.slice(0, 10) === eventDate);
  const exactQuarter = quarterFromRow(exact);
  if (exactQuarter) return `${formatQuarterLabel(exactQuarter)} Earnings`;

  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const future = history
    .filter((row) => parseLocalDate(row.date).getTime() >= today)
    .sort((a, b) => parseLocalDate(a.date).getTime() - parseLocalDate(b.date).getTime())
    .find((row) => quarterFromRow(row));
  const futureQuarter = quarterFromRow(future);
  if (futureQuarter) return `${formatQuarterLabel(futureQuarter)} Earnings`;

  const latestBeforeEvent = history
    .filter((row) => row.date.slice(0, 10) < eventDate)
    .sort((a, b) => parseLocalDate(b.date).getTime() - parseLocalDate(a.date).getTime())
    .find((row) => quarterFromRow(row));
  const previousQuarter = quarterFromRow(latestBeforeEvent);
  if (previousQuarter) return `${formatQuarterLabel(incrementQuarter(previousQuarter))} Earnings`;

  return 'Upcoming earnings';
}

/** One-line summary of where the spot price came from. Distinguishes
 *  live regular-hours vs. last-close vs. extended-hours IEX so the hero
 *  is honest about what the user is looking at. */
function quoteSourceLabel(live: LivePrice | null, ticker: string, asOfDate: string): string {
  if (!live) return `Snapshot · ${asOfDate}`;
  const now = new Date();
  if (isLiveQuote(live, now)) {
    if (live.source === 'alpaca_iex') return 'Live extended hours · IEX';
    if (live.source === 'finnhub' && live.marketOpen) return `Live · ${listingExchangeLabel(ticker)}`;
    if (live.source === 'mixed') return 'Live · mixed venues';
  }
  if (live.quoteCloseDate) return `Close · ${live.quoteCloseDate}`;
  if (live.quoteUpdatedAt != null && live.quoteUpdatedAt <= now.getTime()) {
    return `As of · ${quoteAsOf(live.quoteUpdatedAt, now)}`;
  }
  return 'Last quote · time unavailable';
}

function Reveal({
  children,
  as = 'section',
  style,
  className,
}: {
  children: ReactNode;
  as?: 'section' | 'div';
  delay?: number;
  style?: CSSProperties;
  className?: string;
}) {
  const cls = `reveal in${className ? ' ' + className : ''}`;
  if (as === 'div') {
    return (
      <div className={cls} style={style}>
        {children}
      </div>
    );
  }
  return (
    <section className={cls} style={style}>
      {children}
    </section>
  );
}

// ---------- Page ----------
export default function SymbolPage({
  initialData = null,
  initialEvidence = null,
  initialSymbol,
  comparableContext = null,
  calendarEvents: initialCalendarEvents = EMPTY_CALENDAR_EVENTS,
}: {
  initialData?: unknown;
  initialEvidence?: unknown;
  initialSymbol?: string;
  comparableContext?: ComparableResearchContext | null;
  calendarEvents?: CalendarReferenceEvent[];
}) {
  useEnsureCompanyNames();
  useEnsureListingExchanges();

  const params = useParams();
  const router = useRouter();
  const symbol = (initialSymbol ?? (params.symbol as string) ?? '').toUpperCase();
  const prevLoc = usePrevAppLocation();
  const seededData = initialSymbolDetail(initialData, symbol);

  const [data, setData] = useState<SymbolDetail | null>(() => seededData);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(() => seededData === null);
  const [live, setLive] = useState<LivePrice | null>(null);
  useQuoteExpiry(live?.quoteUpdatedAt);
  const [quoteReady, setQuoteReady] = useState(false);
  const [predictionMode, setPredictionMode] = useState<PredictionMode>('snapshot');
  const [livePrediction, setLivePrediction] = useState<LivePredictionState>(EMPTY_LIVE_PREDICTION);
  const [toast, setToast] = useState<{ msg: string; key: number } | null>(null);
  const lastPredictionFetchAtRef = useRef(0);
  const inFlightPredictionKeyRef = useRef<string | null>(null);
  const [intraday, setIntraday] = useState<IntradaySeries | null>(null);
  const [calendarReadSettled, setCalendarReadSettled] = useState(false);
  const [calendarEvents, setCalendarEvents] = useState<CalendarReferenceEvent[]>(
    initialCalendarEvents,
  );

  useEffect(() => {
    setCalendarEvents(initialCalendarEvents);
  }, [initialCalendarEvents]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch('/calendar-reference.json', { cache: 'no-store' });
        if (!res.ok) return;
        const json = (await res.json()) as CalendarReference;
        if (!cancelled && Array.isArray(json.events)) setCalendarEvents(json.events);
      } catch {
        // Seeded publication dates remain until the independent calendar is readable.
      } finally {
        if (!cancelled) setCalendarReadSettled(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!symbol) return;
    let cancelled = false;
    let intervalId: ReturnType<typeof setInterval> | null = null;
    const load = async () => {
      try {
        const res = await fetch(`/api/stocks/intraday?symbol=${symbol}`, {
          cache: 'no-store',
        });
        if (!res.ok || cancelled) return;
        const json = (await res.json()) as {
          bars?: { t: string; c: number }[];
          previousClose?: number | null;
          asOf?: string | null;
          sessionDate?: string | null;
          isCurrentSession?: boolean;
        };
        if (cancelled) return;
        setIntraday({
          symbol,
          bars: Array.isArray(json.bars) ? json.bars : [],
          previousClose: json.previousClose ?? null,
          asOf: json.asOf ?? null,
          sessionDate: json.sessionDate ?? null,
          isCurrentSession: json.isCurrentSession ?? false,
        });
      } catch {
        if (!cancelled) {
          setIntraday({
            symbol,
            bars: [],
            previousClose: null,
            asOf: null,
            sessionDate: null,
            isCurrentSession: false,
          });
        }
      }
    };
    void load();
    intervalId = setInterval(() => {
      if (document.visibilityState === 'visible') void load();
    }, 60_000);
    const onVisible = () => {
      if (document.visibilityState === 'visible') void load();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      cancelled = true;
      if (intervalId) clearInterval(intervalId);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [symbol]);

  useEffect(() => {
    if (!symbol) return;
    const seeded = initialSymbolDetail(initialData, symbol);
    if (seeded) {
      setData(seeded);
      setError(null);
      setLoading(false);
      return;
    }

    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetch(`/symbols/${symbol}.json`);
        if (!res.ok) throw new Error(`No local data for ${symbol}`);
        const json = (await res.json()) as SymbolDetail;
        if (!cancelled) setData(json);
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [initialData, symbol]);

  useEffect(() => {
    if (!symbol) return;
    setLive(null);
    setQuoteReady(false);
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let lastQuoteRefreshActive = true;
    const fetchOnce = async (): Promise<number> => {
      try {
        const res = await fetch(`/api/stocks/batch-price?symbols=${symbol}&context=symbol`, { cache: 'no-store' });
        if (!res.ok) return 0;
        const json = (await res.json()) as {
          pending?: number;
          source: 'finnhub' | 'alpaca_iex' | 'polygon_grouped' | 'mixed' | 'unavailable';
          marketOpen?: boolean;
          quoteRefreshActive?: boolean;
          data: Array<QuoteTiming & {
            symbol: string;
            price: number | null;
            previousClose: number | null;
            change: number | null;
            changePct: number | null;
            source?: 'finnhub' | 'alpaca_iex' | 'polygon_grouped';
          }>;
        };
        const open = json.marketOpen ?? true;
        const refreshOn = json.quoteRefreshActive ?? open;
        lastQuoteRefreshActive = refreshOn;
        const tick = json.data?.[0];
        if (!cancelled && tick && tick.price !== null) {
          setLive({
            symbol: (tick.symbol || symbol).toUpperCase(),
            price: tick.price,
            previousClose: tick.previousClose,
            change: tick.change,
            changePct: tick.changePct,
            quoteUpdatedAt: tick.quoteUpdatedAt,
            quoteCloseDate: tick.quoteCloseDate,
            source: tick.source ?? json.source ?? 'unavailable',
            session: tick.session,
            marketOpen: open,
          });
        }
        return json.pending ?? 0;
      } catch {
        return 0;
      } finally {
        if (!cancelled) setQuoteReady(true);
      }
    };

    const fastPoll = async (attempt = 0) => {
      if (cancelled) return;
      if (document.visibilityState !== 'visible') {
        timer = setTimeout(() => void fastPoll(attempt), 30_000);
        return;
      }
      const pending = await fetchOnce();
      if (pending > 0 && attempt < 30) {
        const delay = attempt < 10 ? 2_000 : 8_000;
        timer = setTimeout(() => void fastPoll(attempt + 1), delay);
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
    void fastPoll();

    const onVisible = () => {
      if (document.visibilityState === 'visible' && !cancelled) void fetchOnce();
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onVisible);

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onVisible);
    };
  }, [symbol]);

  useEffect(() => {
    setPredictionMode('snapshot');
  }, [symbol]);

  const todayIso = localTodayIso();
  const { published: publishedEvent, earningsDate, researchTiming } =
    resolveTickerEvent(symbol, data, calendarEvents, todayIso);
  const calendarReady = initialCalendarEvents.length > 0 || calendarReadSettled;

  const livePredictionRequest = useMemo(() => {
    const em = data?.expected_move;
    const horizon = em?.model_horizon;
    const price = (live?.symbol === symbol ? live.price : null) ?? snapshotSpot(data);
    if (!calendarReady || researchTiming === null || em?.forecast_frozen) return null;
    if (!symbol || data?.symbol.toUpperCase() !== symbol || !em || !horizon || !earningsDate || !price || price <= 0) {
      return null;
    }
    if (!Number.isInteger(horizon) || horizon < 1 || horizon > 25) return null;
    const roundedSpot = Math.round(price * 10) / 10;
    const eventDate = earningsDate.slice(0, 10);
    const eventKey = `${symbol}:${eventDate}:${researchTiming}:T${horizon}`;
    return {
      eventKey,
      key: `${eventKey}:${roundedSpot.toFixed(1)}`,
      body: {
        symbol,
        horizon_days: horizon,
        spot_override: roundedSpot,
        earnings_date: eventDate,
      },
    };
  }, [calendarReady, data, earningsDate, live, researchTiming, symbol]);

  const eventKey = livePredictionRequest?.eventKey;
  useEffect(() => {
    lastPredictionFetchAtRef.current = 0;
    inFlightPredictionKeyRef.current = null;
    setLivePrediction(EMPTY_LIVE_PREDICTION);
  }, [eventKey]);

  const loadLivePrediction = useCallback(
    async () => {
      if (!livePredictionRequest) return;
      const now = Date.now();
      if (
        livePrediction.key === livePredictionRequest.key &&
        livePrediction.status === 'ready' &&
        now - livePrediction.updatedAt < PREDICTION_INTERVAL_MS
      ) {
        return;
      }
      if (now - lastPredictionFetchAtRef.current < PREDICTION_INTERVAL_MS) return;
      if (inFlightPredictionKeyRef.current === livePredictionRequest.key) return;

      inFlightPredictionKeyRef.current = livePredictionRequest.key;
      lastPredictionFetchAtRef.current = now;
      setLivePrediction((prev) => ({
        status: 'loading',
        key: livePredictionRequest.key,
        response: prev.key === livePredictionRequest.key ? prev.response : null,
        error: null,
        updatedAt: prev.updatedAt,
      }));

      try {
        const res = await fetch('/api/ml/predict', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(livePredictionRequest.body),
          cache: 'no-store',
        });
        const json = await res.json().catch(() => null);
        if (inFlightPredictionKeyRef.current !== livePredictionRequest.key) return;
        if (!res.ok) {
          setLivePrediction({
            status: 'unavailable',
            key: livePredictionRequest.key,
            response: null,
            error: livePredictionUnavailableMessage(res.status),
            updatedAt: Date.now(),
          });
          return;
        }
        setLivePrediction({
          status: 'ready',
          key: livePredictionRequest.key,
          response: json as LivePredictionResponse,
          error: null,
          updatedAt: Date.now(),
        });
      } catch {
        if (inFlightPredictionKeyRef.current !== livePredictionRequest.key) return;
        setLivePrediction({
          status: 'unavailable',
          key: livePredictionRequest.key,
          response: null,
          error: livePredictionUnavailableMessage(null),
          updatedAt: Date.now(),
        });
      } finally {
        if (inFlightPredictionKeyRef.current === livePredictionRequest.key) inFlightPredictionKeyRef.current = null;
      }
    },
    [livePrediction.key, livePrediction.status, livePrediction.updatedAt, livePredictionRequest],
  );

  useEffect(() => {
    if (predictionMode !== 'spot_updated' || !livePredictionRequest) return;
    const remaining = lastPredictionFetchAtRef.current + PREDICTION_INTERVAL_MS - Date.now();
    if (livePrediction.key !== livePredictionRequest.key && remaining > 0) {
      const timer = window.setTimeout(() => void loadLivePrediction(), remaining);
      return () => window.clearTimeout(timer);
    }
    void loadLivePrediction();
  }, [livePrediction.key, livePredictionRequest, loadLivePrediction, predictionMode]);

  useEffect(() => {
    if (predictionMode !== 'spot_updated') return;
    const onVisible = () => {
      if (document.visibilityState === 'visible') void loadLivePrediction();
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onVisible);
    return () => {
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onVisible);
    };
  }, [loadLivePrediction, predictionMode]);

  const showToast = useCallback((msg: string) => {
    setToast({ msg, key: Date.now() });
  }, []);

  if (loading) {
    return <SymbolPageLoading symbol={symbol} />;
  }

  if (data && data.symbol.toUpperCase() !== symbol) {
    return <SymbolPageLoading symbol={symbol} />;
  }

  if (error || !data) {
    return (
      <SymbolPageUnavailable
        symbol={symbol}
        live={live}
        backLabel={prevLoc.label}
        onBack={() => {
          if (window.history.length > 1) router.back();
          else router.push(prevLoc.path);
        }}
      />
    );
  }

  const em = researchTiming !== null ? data.expected_move : undefined;
  const comparableHistory = calendarReady && em && comparableContext?.earningsDate === earningsDate
    ? <ComparableHistoryLink context={comparableContext} />
    : null;
  const historySeries = buildHistorySeries(data.earnings_history);
  const comparisonHistory = priorHistoricalForecastWindow(historySeries, earningsDate);
  const historicalMedianMovePct =
    comparisonHistory.length >= 2
      ? medianAbsoluteHistoryMove(comparisonHistory)
      : null;

  const liveForSymbol = live?.symbol === symbol ? live : null;
  const intradayForSymbol = intraday?.symbol === symbol ? intraday : null;
  const livePrice = liveForSymbol?.price ?? null;
  const quotePending = !quoteReady && livePrice == null;
  const spot = livePrice ?? snapshotSpot(data);
  const previousClose = liveForSymbol?.previousClose ?? intradayForSymbol?.previousClose;
  const change = livePrice != null && previousClose != null && previousClose > 0
    ? livePrice - previousClose : liveForSymbol?.change ?? null;
  const changePct = change != null && previousClose != null && previousClose > 0
    ? change / previousClose : liveForSymbol?.changePct ?? null;

  const earningsTiming = timingText(
    publishedEvent ? (researchTiming ?? publishedEvent.timing) : em?.timing ?? data.next_earnings_timing,
  );
  const daysLeft = daysUntilEarnings(earningsDate, todayIso);
  const eventLabel = eventLabelFor(data, earningsDate);

  const reportedEvent = data.earnings_history?.find((row) =>
    row.date.slice(0, 10) === earningsDate && matchedResearchTiming(data.symbol, row.date, row.timing, publishedEvent) !== null,
  );
  const frozenHistoryForecast = frozenHistoryForecastForEvent(reportedEvent, todayIso);
  const modelSnapshot = em ?? (frozenHistoryForecast?.mlPct != null ? frozenHistoryForecast.row : null);
  const mlPublicationStatus = em?.ml_publication_status ?? frozenHistoryForecast?.row.ml_publication_status;
  const mlPublicationHeld = mlPublicationStatus === 'held';
  const snapshotQuantiles = normalizeForecastQuantiles(
    modelSnapshot && !mlPublicationHeld
      ? {
          '10': modelSnapshot.p10,
          '25': modelSnapshot.p25,
          '50': modelSnapshot.p50,
          '75': modelSnapshot.p75,
          '90': modelSnapshot.p90,
        }
      : null,
  );
  const currentPrediction = livePredictionRequest != null && livePrediction.key === livePredictionRequest.key
    ? livePrediction : EMPTY_LIVE_PREDICTION;
  const spotPending = predictionMode === 'spot_updated' && livePredictionRequest != null &&
    (currentPrediction.status === 'idle' || currentPrediction.status === 'loading');
  const liveQuantiles =
    currentPrediction.status === 'ready' ? normalizeForecastQuantiles(currentPrediction.response?.quantiles) : null;
  const showingLivePrediction =
    !mlPublicationHeld &&
    livePredictionRequest != null &&
    predictionMode === 'spot_updated' &&
    currentPrediction.status === 'ready' &&
    currentPrediction.response != null;
  const modelIsSpotUpdated =
    showingLivePrediction &&
    (currentPrediction.response?.inference_mode === 'spot_updated_snapshot' ||
      (currentPrediction.response?.inference_mode == null &&
        currentPrediction.response?.source !== 'nightly_fallback'));
  const quantiles = showingLivePrediction && liveQuantiles ? liveQuantiles : snapshotQuantiles;
  const rawActivePredictionPct = showingLivePrediction
    ? (currentPrediction.response?.em_ml_pct ?? null)
    : mlPublicationHeld ? null : (em?.em_ml_pct ?? frozenHistoryForecast?.mlPct ?? null);
  const activePredictionPct =
    rawActivePredictionPct != null && Number.isFinite(rawActivePredictionPct)
      ? Math.max(0, rawActivePredictionPct)
      : null;
  const headlineForecastFields = {
    ...(em ?? {}),
    ml_publication_status: mlPublicationStatus,
    actual: reportedEvent?.actual,
    eps_actual: reportedEvent?.eps_actual,
    revenue_actual: reportedEvent?.revenue_actual,
    iv_pct:
      finiteDisplayForecast(em?.iv_pct) ??
      frozenHistoryForecast?.ivPct ??
      null,
    straddle_pct:
      finiteDisplayForecast(em?.straddle_pct) ??
      frozenHistoryForecast?.straddlePct ??
      null,
    em_ml_pct:
      finiteDisplayForecast(em?.em_ml_pct) ??
      frozenHistoryForecast?.mlPct ??
      null,
  };
  const compatDisplayForecast = resolveDisplayForecastCompat(
    headlineForecastFields,
    earningsDate ? historicalMedianMovePct : null,
    earningsDate,
  );
  const staticDisplayPct = compatDisplayForecast.pct;
  // Upcoming heroes use the ranked ML, IV, straddle, and historical estimate.
  // Reported events retain their frozen forecast history.
  // Spot-updated ML remains a separate interactive comparison and does not
  // rewrite the frozen static research snapshot.
  const displayForecastPct = staticDisplayPct;
  const displayForecastMethod: DisplayForecastMethod | null = compatDisplayForecast.method;
  const frozen = em?.forecast_frozen || (earningsDate && earningsDate < todayIso) || hasEarningsActuals(reportedEvent);
  const forecastDate = displayForecastMethod === 'ml'
    ? em?.ml_snapshot_date ?? frozenHistoryForecast?.mlSnapshot
    : em?.as_of_date ?? frozenHistoryForecast?.row.implied_as_of;
  const asOf = (em?.display_forecast_method === displayForecastMethod
    ? em?.display_forecast_as_of ?? forecastDate : forecastDate)?.slice(0, 10);
  const forecastSpot = frozen ? frozenForecastSpot(em, asOf) : spot;
  const scenario = em ? scenarioInputs(em, forecastSpot) : null;
  const quantileMeta = showingLivePrediction
    ? currentPrediction.response?.source === 'nightly_fallback'
      ? 'Nightly snapshot · spot update unavailable'
      : `End-of-day research · latest stock price only; options and other inputs remain frozen at ${currentPrediction.response?.feature_snapshot_date ?? 'the nightly snapshot'}.`
    : em?.forecast_frozen && (em?.ml_snapshot_date ?? frozenHistoryForecast?.mlSnapshot)
      ? `Final pre-event LightGBM snapshot from ${em?.ml_snapshot_date ?? frozenHistoryForecast?.mlSnapshot} · frozen after earnings.`
      : (em?.ml_snapshot_date ?? frozenHistoryForecast?.mlSnapshot)
        ? `Nightly LightGBM snapshot from ${em?.ml_snapshot_date ?? frozenHistoryForecast?.mlSnapshot}.`
        : 'LightGBM ensemble · range of plausible absolute moves on print day';
  const liveUnavailableReason =
    predictionMode === 'spot_updated' && currentPrediction.status === 'unavailable' ? currentPrediction.error : null;

  const termRows = buildTermRows(data.straddle_features, em?.expiration ?? null);
  const hasOptionsEvidence = Boolean(
    em &&
      em.atm_strike != null &&
      em.dte != null &&
      (em.straddle_pct != null || em.straddle_abs != null || em.atm_iv != null || em.iv_pct != null),
  );

  return (
    <div className="qv-m-pad qv-symbol-page-shell" style={{ maxWidth: 1100, margin: '0 auto', padding: '0 28px 80px' }}>
      {toast && <Toast key={toast.key} message={toast.msg} onDone={() => setToast(null)} />}

      <Reveal as="div" style={{ marginTop: 8 }}>
        <DetailHero
          ticker={companyName(symbol)}
          symbol={symbol}
          spot={spot}
          change={change}
          changePct={changePct}
          quotePending={quotePending}
          emPct={displayForecastPct}
          emMethod={displayForecastMethod}
          forecastSpot={forecastSpot}
          frozenLabel={frozen ? (asOf ? `Frozen · ${asOf}` : 'Frozen forecast') : null}
          daysLeft={daysLeft}
          earningsDate={earningsDate}
          earningsTiming={earningsTiming}
          eventLabel={eventLabel}
          quoteLabel={spot == null ? 'Price unavailable' : quoteSourceLabel(liveForSymbol, symbol, data.spot_price_as_of ?? data.as_of_date)}
          intradayBars={
            !quotePending && intradayForSymbol?.bars && intradayForSymbol.bars.length >= 2
              ? intradayForSymbol.bars
              : null
          }
          intradayLoading={quotePending || intradayForSymbol === null}
          intradaySessionDate={intradayForSymbol?.sessionDate ?? null}
          intradayIsCurrentSession={intradayForSymbol?.isCurrentSession ?? null}
          onBack={() => {
            if (window.history.length > 1) router.back();
            else router.push(prevLoc.path);
          }}
          backLabel={prevLoc.label}
          onToast={showToast}
        />
      </Reveal>

      <ResearchAvailability
        hasModel={earningsDate ? activePredictionPct != null : null}
        mlPublicationStatus={mlPublicationStatus}
        hasOptions={termRows.length > 0}
        historyCount={historySeries.length}
        history={data.earnings_history}
        today={todayIso}
        note={(RESEARCH_NOTES as Record<string, { title: string; detail: string; source_url: string }>)[symbol]}
      />

      {em && (
        <Reveal>
          <MoveComparisonChart
            spot={forecastSpot}
            optionsMovePct={em.straddle_pct ?? null}
            modelMovePct={activePredictionPct}
            modelQuantiles={quantiles}
            modelIsSpotUpdated={modelIsSpotUpdated}
            historicalMovePct={historicalMedianMovePct}
            historyCount={comparisonHistory.length}
            ivRank={data.vol_regime?.iv_rank ?? null}
            mode={predictionMode}
            onModeChange={setPredictionMode}
            spotUpdateDisabled={livePredictionRequest == null}
            spotUpdateStatus={spotPending ? 'loading' : currentPrediction.status}
            modelMeta={spotPending ? 'Updating for the latest price. Showing the nightly model while you wait.' : quantileMeta}
            unavailableReason={liveUnavailableReason}
          />
        </Reveal>
      )}

      {historySeries.length >= 2 ? (
        <Reveal>
          <div style={{ marginTop: 18 }}>
            <HistoryBlock
              key={symbol}
              history={historySeries}
              symbol={symbol}
              relatedResearch={comparableHistory}
            />
          </div>
        </Reveal>
      ) : comparableHistory ? (
        <Reveal style={{ marginTop: 18 }}>{comparableHistory}</Reveal>
      ) : null}

      {data.provider_enrichment && (
        <Reveal>
          <ProviderSignalsPanel enrichment={data.provider_enrichment} />
        </Reveal>
      )}

      {em && hasOptionsEvidence && em.atm_strike != null && em.dte != null && (
        <Reveal delay={80}>
          <div
            className="qv-m-2col"
            style={{
              marginTop: 22,
              display: 'grid',
              gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
              gap: 14,
            }}
          >
            <KpiCard
              label="ATM IV"
              value={em.atm_iv != null ? `${(em.atm_iv * 100).toFixed(1)}%` : '–'}
              sub={
                em.term_slope != null
                  ? `Term slope ${(em.term_slope * 100).toFixed(1)} vol pts / 30d`
                  : `Front-month · ${em.dte} DTE`
              }
              accent="var(--brand-blue-1)"
              metric="atmIv"
              helpAlign="left"
            />
            <KpiCard
              label="IV-based expected move"
              value={em.iv_pct != null ? `±${(em.iv_pct * 100).toFixed(1)}%` : '–'}
              sub={em.atm_iv != null ? `${(em.atm_iv * 100).toFixed(0)}% annualized IV · ${em.dte} DTE` : undefined}
              metric="ivExpectedMove"
              helpAlign="left"
            />
            <KpiCard
              label="ATM Straddle"
              value={em.straddle_abs != null ? `$${em.straddle_abs.toFixed(2)}` : '–'}
              sub={`Call + put · strike $${em.atm_strike.toFixed(2)}`}
              metric="atmStraddle"
            />
            <KpiCard
              label={data.vol_regime?.iv_rank != null ? 'IV Rank' : 'ATM Skew'}
              value={
                data.vol_regime?.iv_rank != null
                  ? `${Math.round(data.vol_regime.iv_rank * 100)}%`
                  : em.skew_atm != null
                    ? `${(em.skew_atm * 100).toFixed(2)}v`
                    : '–'
              }
              sub={
                data.vol_regime?.iv_rank != null
                  ? data.vol_regime.iv_year_low != null && data.vol_regime.iv_year_high != null
                    ? `52w ${(data.vol_regime.iv_year_low * 100).toFixed(0)}–${(data.vol_regime.iv_year_high * 100).toFixed(0)}%`
                    : undefined
                  : em.total_vega != null
                    ? `Combined ATM vega ${em.total_vega.toFixed(3)}`
                    : undefined
              }
              metric={data.vol_regime?.iv_rank != null ? 'ivRank' : 'atmSkew'}
            />
          </div>
        </Reveal>
      )}

      {termRows.length > 0 && (
        <Reveal delay={140}>
          <div style={{ marginTop: 18 }}>
            <TermFan rows={termRows} spot={spot} />
          </div>
        </Reveal>
      )}

      {scenario && (
        <Reveal delay={195}>
          <div style={{ marginTop: 18 }}>
            <ScenarioRiskPanel {...scenario} modelMovePct={activePredictionPct} />
          </div>
        </Reveal>
      )}

      {termRows.length > 0 && (
        <Reveal delay={240}>
          <div style={{ marginTop: 18 }}>
            <GreeksPanel rows={termRows} />
          </div>
        </Reveal>
      )}

      <Reveal style={{ marginTop: 22 }}>
        {em && (em.em_ml_pct != null || em.straddle_pct != null) && (
          <ResearchSnapshotRibbon
            evidence={initialEvidence}
            optionsDate={optionObservationDate(em, data, reportedEvent)}
            earningsDate={earningsDate}
            earningsTiming={em.timing ?? data.next_earnings_timing}
            modelSnapshotDate={em.ml_snapshot_date}
            modelHorizon={em.model_horizon}
          />
        )}
        <SymbolResearchExport symbol={symbol} />
      </Reveal>

      <Reveal delay={280}>
        <div
          style={{
            marginTop: 32,
            padding: '18px 0 0',
            borderTop: '1px solid var(--line)',
            display: 'flex',
            justifyContent: 'space-between',
            fontSize: 11,
            color: 'var(--ink-4)',
            flexWrap: 'wrap',
            gap: 10,
          }}
        >
          <span className="mono">Research data · as of {data.as_of_date}</span>
          <span>Method: {displayForecastLabel(displayForecastMethod)}</span>
        </div>
      </Reveal>
    </div>
  );
}
