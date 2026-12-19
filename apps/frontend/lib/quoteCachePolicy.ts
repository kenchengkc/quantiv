import type { QuoteTick } from './quoteTick';
import {
  areEarningsQuotesLive, currentRefreshWindow, etDateIso, hasRegularClosePassedET, isNyseRegularSessionET,
  isQuoteRefreshWindowET, isTradingDayET, lastCompletedTradingDayIso,
} from './marketHours';

export const MEMORY_QUOTE_CACHE_TTL_MS = 5_000;
export const FRESH_QUOTE_TTL_MS = 60_000;
export const MAX_SHARED_QUOTE_AGE_MS = 7 * 24 * 60 * 60 * 1_000;

export type TimestampedQuote = {
  at: number;
};

export type QuoteTiming = {
  quoteUpdatedAt?: number | null;
  quoteCloseDate?: string | null;
  session?: 'premarket' | 'regular' | 'afterhours' | 'delayed' | 'closed';
};

export function isLiveQuote({ quoteUpdatedAt: at, session }: QuoteTiming, now: Date): boolean {
  if (at == null || !Number.isFinite(at)) return false;
  const age = now.getTime() - at;
  if (age < 0 || age >= FRESH_QUOTE_TTL_MS) return false;
  const captured = new Date(at);
  if (session === 'regular') {
    // Keep the regular close settlement window, but exclude pre-open warmup writes.
    return isQuoteRefreshWindowET(now) &&
      (isNyseRegularSessionET(captured) || hasRegularClosePassedET(captured));
  }
  return (session === 'premarket' || session === 'afterhours') && areEarningsQuotesLive(now) &&
    currentRefreshWindow(captured) === session && currentRefreshWindow(now) === session;
}

export function quoteAsOf(at: number, now = new Date()): string {
  const captured = new Date(at);
  if (etDateIso(captured) !== etDateIso(now)) return etDateIso(captured);
  return captured.toLocaleTimeString('en-US', {
    timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }) + ' ET';
}

export function isFreshMemoryQuote(
  fetchedAt: number,
  nowMs = Date.now(),
): boolean {
  return nowMs - fetchedAt < MEMORY_QUOTE_CACHE_TTL_MS;
}

export function isUsableSharedQuote<T extends TimestampedQuote>(
  raw: T | null | undefined,
  nowMs = Date.now(),
): raw is T {
  return Boolean(
    raw &&
    typeof raw.at === "number" &&
    nowMs - raw.at <= MAX_SHARED_QUOTE_AGE_MS,
  );
}

/** Completed session of the last available cached regular-hours quote.
 * This is a provisional CLOSE, not finalized OHLCV. Never infer a session from
 * a batch timestamp or a grouped-daily cache write (which may occur days later).
 */
export function cachedQuoteCloseDate(
  entry: TimestampedQuote & { tick?: QuoteTick; source?: string; session?: string; sessionDate?: string },
  nowMs = Date.now(),
): string | null {
  if (!Number.isFinite(entry.at) || entry.at > nowMs) return null;
  if (entry.source === 'polygon_grouped' && (entry.session === 'closed' || entry.session === 'delayed')) {
    return entry.sessionDate && entry.sessionDate <= lastCompletedTradingDayIso(new Date(nowMs))
      ? entry.sessionDate : null;
  }
  if (entry.source !== 'finnhub' || entry.session !== 'regular') return null;
  // Older envelopes predate provider timestamps. An explicit null means
  // the provider omitted the trade time, so the cache write cannot date it.
  const at = entry.tick?.quoteUpdatedAt === undefined ? entry.at : entry.tick.quoteUpdatedAt;
  if (at == null || at > nowMs) return null;
  const captured = new Date(at);
  if (!Number.isFinite(captured.getTime())) return null;
  const date = etDateIso(captured);
  if ((entry.sessionDate ?? etDateIso(new Date(entry.at))) !== date) return null;
  if (!isTradingDayET(captured) || date > lastCompletedTradingDayIso(new Date(nowMs))) return null;
  // A symbol's final trade may precede the closing bell. Preserve that cached
  // daily move once its session is complete; it remains provisional CLOSE.
  // Reject pre-open warmup quotes, which may still refer to the prior session.
  return isNyseRegularSessionET(captured) || hasRegularClosePassedET(captured) ? date : null;
}
