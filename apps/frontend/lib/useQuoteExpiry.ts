import { useEffect, useReducer } from 'react';
import { FRESH_QUOTE_TTL_MS } from './quoteCachePolicy';

/** Expire the live label even when the next poll fails or stalls. */
export function useQuoteExpiry(updatedAt?: number | null) {
  const [, refresh] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    if (updatedAt == null) return;
    const remaining = updatedAt + FRESH_QUOTE_TTL_MS - Date.now();
    if (remaining <= 0 || remaining > FRESH_QUOTE_TTL_MS) return;
    const timer = window.setTimeout(refresh, remaining);
    return () => window.clearTimeout(timer);
  }, [updatedAt]);
}
