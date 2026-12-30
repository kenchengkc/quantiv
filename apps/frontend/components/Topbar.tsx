'use client';

import Link from 'next/link';
import dynamic from 'next/dynamic';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';
import { Search, ChevronRight, Menu, X } from 'lucide-react';
import { TickerLogo } from '@/components/TickerLogo';

const TopbarAuthControls = dynamic(
  () =>
    import('@/components/TopbarAuthControls').then(
      (module) => module.TopbarAuthControls,
    ),
  { ssr: false },
);

const NAV = [
  { href: '/', label: 'Earnings Calendar' },
  { href: '/screener', label: 'Screener' },
  { href: '/watchlist', label: 'Watchlist' },
  { href: '/validation', label: 'Validation' },
  { href: '/about', label: 'About' },
];

function useClock() {
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();

    // Align the first interval to the next wall-clock minute boundary so
    // the displayed minute flips ~immediately when the real minute does
    // (instead of lagging up to 59 s based on mount time).
    const msToNextMinute = 60_000 - (Date.now() % 60_000);
    let intervalId: ReturnType<typeof setInterval> | null = null;
    const timeoutId = setTimeout(() => {
      tick();
      intervalId = setInterval(tick, 60_000);
    }, msToNextMinute);

    // Browsers throttle setInterval in backgrounded tabs (some down to 1/min,
    // some pause entirely). Refresh on focus / visibility change so the
    // clock catches up the moment the user looks at it again.
    const onVisible = () => {
      if (document.visibilityState === 'visible') tick();
    };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onVisible);

    return () => {
      clearTimeout(timeoutId);
      if (intervalId) clearInterval(intervalId);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onVisible);
    };
  }, []);
  return now;
}

function NavSearch() {
  const [query, setQuery] = useState('');
  const [suggestions, setSuggestions] = useState<{ symbol: string; name: string }[] | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const selected = suggestions?.[active];
  const expanded = open && !!suggestions?.length;

  function dismiss() {
    setOpen(false);
    setActive(-1);
  }

  useEffect(() => {
    if (selected) document.getElementById(`ticker-${selected.symbol}`)?.scrollIntoView({ block: 'nearest' });
  }, [selected]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    if (!query.trim()) return;
    const ctl = new AbortController();
    const t = setTimeout(async () => {
      try {
        const res = await fetch(
          `/api/stocks/search?q=${encodeURIComponent(query)}&limit=6`,
          { signal: ctl.signal },
        );
        if (!res.ok) return;
        const json = await res.json();
        if (!ctl.signal.aborted) setSuggestions(json.data ?? []);
      } catch {
        /* ignore */
      }
    }, 200);
    return () => {
      ctl.abort();
      clearTimeout(t);
    };
  }, [query]);

  const go = (sym: string) => {
    if (!sym) return;
    router.push(`/${sym.toUpperCase()}`);
    inputRef.current?.blur();
    setQuery('');
    setSuggestions(null);
    dismiss();
  };

  return (
    <div className="qv-nav-search">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          go(selected?.symbol ?? query.trim());
        }}
        className="relative"
        style={{ display: 'flex', alignItems: 'center', height: 34 }}
      >
        <Search
          size={13}
          className="absolute left-[10px] top-1/2 -translate-y-1/2"
          style={{ color: 'var(--ink-3)' }}
        />
        <input
          ref={inputRef}
          value={query}
          role="combobox"
          aria-label="Search tickers and companies"
          aria-autocomplete="list"
          aria-expanded={expanded}
          aria-controls={expanded ? 'ticker-results' : undefined}
          aria-activedescendant={selected ? `ticker-${selected.symbol}` : undefined}
          autoComplete="off"
          onChange={(e) => {
            const next = e.target.value.toUpperCase();
            if (next === query) return;
            setQuery(next);
            setSuggestions(null);
            setActive(-1);
            setOpen(true);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              dismiss();
              return;
            }
            if (!suggestions?.length || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
            e.preventDefault();
            setOpen(true);
            const last = suggestions.length - 1;
            if (e.key === 'ArrowDown') setActive(active === last ? 0 : active + 1);
            else setActive(active <= 0 ? last : active - 1);
          }}
          placeholder="Search"
          className="qv-ticker-search-input outline-none transition-colors"
          style={{
            display: 'block',
            height: 34,
            lineHeight: '34px',
            background: 'color-mix(in oklab, var(--bg-2) 88%, transparent)',
            border: '1px solid var(--line-2)',
            boxShadow:
              'inset 0 0 0 1px color-mix(in oklab, var(--ink) 4%, transparent)',
            color: 'var(--ink)',
            caretColor: 'var(--ink)',
            padding: '0 12px 0 30px',
            borderRadius: 999,
            fontSize: 12,
            width: 188,
            fontFamily: 'inherit',
          }}
          onFocus={(e) => {
            setOpen(true);
            e.currentTarget.style.borderColor = 'var(--accent)';
            e.currentTarget.style.boxShadow =
              '0 0 0 2px color-mix(in oklab, var(--accent) 18%, transparent)';
          }}
          onBlur={(e) => {
            dismiss();
            e.currentTarget.style.borderColor = 'var(--line-2)';
            e.currentTarget.style.boxShadow =
              'inset 0 0 0 1px color-mix(in oklab, var(--ink) 4%, transparent)';
          }}
        />
      </form>
      {open && suggestions?.length === 0 && (
        <div role="status" className="qv-nav-results px-4 py-3 text-sm">No matching tickers</div>
      )}
      {expanded && (
        <div
          id="ticker-results"
          role="listbox"
          aria-label="Matching tickers"
          className="qv-nav-results"
          onMouseDown={e => e.preventDefault()}
        >
          {suggestions.map((item, i) => (
            <div
              key={item.symbol}
              id={`ticker-${item.symbol}`}
              role="option"
              aria-selected={active === i}
              onClick={() => go(item.symbol)}
              className="flex items-center gap-2 px-3 py-3 text-left"
            >
              <TickerLogo
                ticker={item.symbol}
                fallbackStyle={{ visibility: 'hidden' }}
                size={24}
                alt=""
                radius={6}
                loading="eager"
              />
              <strong className="text-sm">{item.symbol}</strong>
              <span
                title={item.name}
                style={{
                  flex: 1,
                  minWidth: 0,
                  fontSize: 13,
                  color: 'var(--ink-2)',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {item.name !== item.symbol ? item.name : ''}
              </span>
              <ChevronRight
                size={14}
                style={{ color: 'var(--ink-4)', flexShrink: 0 }}
              />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Topbar({ authenticated = false }: { authenticated?: boolean }) {
  const pathname = usePathname();
  const now = useClock();
  const [mobileOpen, setMobileOpen] = useState(false);

  // Close the mobile sheet whenever the route changes so tapping a nav
  // item drops the user on the new page without an open overlay.
  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  // Lock background scroll while the mobile menu sheet is open so the
  // page underneath doesn't move when fingers slide on the panel.
  useEffect(() => {
    if (!mobileOpen) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prev;
    };
  }, [mobileOpen]);

  const activeHref = (() => {
    const known = new Set(NAV.map((n) => n.href));
    if (pathname && known.has(pathname)) return pathname;
    // Ticker detail routes (e.g. `/AAPL`) fall back to Earnings. Utility
    // routes such as `/ml-status` should not highlight a primary nav item.
    if (pathname && /^\/[A-Z0-9.\-]{1,6}$/.test(pathname)) return '/';
    return '';
  })();

  const time = now
    ? now.toLocaleString('en-US', {
        weekday: 'short',
        day: '2-digit',
        month: 'short',
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
        timeZone: 'America/New_York',
        timeZoneName: 'short',
      })
    : '';

  return (
    <header
      style={{
        borderBottom: '1px solid var(--line)',
        position: 'sticky',
        top: 0,
        zIndex: 40,
        background: 'color-mix(in oklab, var(--bg) 85%, transparent)',
        backdropFilter: 'blur(8px)',
      }}
    >
      <div
        className="qv-m-pad"
        style={{
          maxWidth: 1240,
          margin: '0 auto',
          padding: '12px 28px',
          display: 'flex',
          alignItems: 'center',
          gap: 18,
        }}
      >
        <Link
          href="/"
          aria-label="Quantiv home"
          className="flex items-center qv-topbar-brand"
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/brand/QuantivColorBanner.webp"
            alt="Quantiv"
            style={{ height: 40, width: 'auto', display: 'block' }}
          />
        </Link>

        <nav
          className="qv-m-hide"
          style={{
            display: 'flex',
            gap: 4,
            marginLeft: 16,
            alignSelf: 'stretch',
            alignItems: 'center',
          }}
        >
          {NAV.map((n) => {
            const active = n.href === activeHref;
            return (
              <Link
                key={n.href}
                href={n.href}
                prefetch={n.href === '/watchlist' ? false : undefined}
                aria-pressed={active}
                style={{
                  position: 'relative',
                  padding: '6px 12px',
                  fontSize: 13,
                  fontWeight: active ? 600 : 400,
                  color: active ? 'var(--ink)' : 'var(--ink-3)',
                  letterSpacing: '0.01em',
                  transition: 'color 140ms ease',
                }}
                onMouseEnter={(e) => {
                  if (!active)
                    (e.currentTarget as HTMLElement).style.color = 'var(--ink)';
                }}
                onMouseLeave={(e) => {
                  if (!active)
                    (e.currentTarget as HTMLElement).style.color =
                      'var(--ink-3)';
                }}
              >
                {n.label}
                {active && (
                  <span
                    style={{
                      position: 'absolute',
                      left: 12,
                      right: 12,
                      bottom: -13,
                      height: 2,
                      background: 'var(--accent)',
                    }}
                  />
                )}
              </Link>
            );
          })}
        </nav>

        <div style={{ flex: 1 }} />

        <div
          className="mono tnum qv-m-hide"
          style={{
            fontSize: 11,
            color: 'var(--ink-4)',
            minWidth: 148,
            textAlign: 'right',
            visibility: time ? 'visible' : 'hidden',
          }}
          aria-hidden={!time}
        >
          {time || 'Mon, May 25, 00:00 EDT'}
        </div>
        <NavSearch />
        <span className="kbd qv-m-hide">⌘K</span>

        <div
          className="qv-m-hide"
          style={{
            width: 84,
            minWidth: 84,
            display: 'flex',
            justifyContent: 'flex-end',
          }}
        >
          {authenticated ? (
            <TopbarAuthControls />
          ) : (
            <Link
              href="/watchlist"
              prefetch={false}
              style={{
                fontSize: 12,
                color: 'var(--ink-2)',
                padding: '6px 14px',
                border: '1px solid var(--line)',
                borderRadius: 999,
              }}
            >
              Account
            </Link>
          )}
        </div>

        {/* Compact-navigation toggle. Hidden above 1050px via shell styles. */}
        <button
          type="button"
          aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          aria-expanded={mobileOpen}
          onClick={() => setMobileOpen((v) => !v)}
          className="qv-d-hide"
          style={{
            width: 36,
            height: 36,
            display: 'grid',
            placeItems: 'center',
            borderRadius: 8,
            border: '1px solid var(--line)',
            background: 'transparent',
            color: 'var(--ink-2)',
            cursor: 'pointer',
          }}
        >
          {mobileOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
      </div>

      {/* Mobile dropdown sheet. Renders below the header band; tap a nav
          item or outside to dismiss. */}
      {mobileOpen && (
        <div
          className="qv-d-hide"
          style={{
            borderTop: '1px solid var(--line)',
            background: 'var(--bg)',
            padding: '8px 16px 18px',
            display: 'flex',
            flexDirection: 'column',
            gap: 2,
          }}
        >
          {NAV.map((n) => {
            const active = n.href === activeHref;
            return (
              <Link
                key={n.href}
                href={n.href}
                prefetch={n.href === '/watchlist' ? false : undefined}
                onClick={() => setMobileOpen(false)}
                aria-current={active ? 'page' : undefined}
                style={{
                  padding: '14px 4px',
                  fontSize: 16,
                  fontWeight: active ? 700 : 500,
                  color: active ? 'var(--ink)' : 'var(--ink-2)',
                  letterSpacing: '-0.005em',
                  borderBottom: '1px solid var(--line)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                }}
              >
                <span>{n.label}</span>
                {active && (
                  <span
                    style={{
                      width: 8,
                      height: 8,
                      borderRadius: 999,
                      background: 'var(--accent)',
                    }}
                  />
                )}
              </Link>
            );
          })}
          <div
            style={{
              marginTop: 14,
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 12,
            }}
          >
            <span
              className="mono tnum"
              style={{ fontSize: 11, color: 'var(--ink-4)' }}
            >
              {time}
            </span>
            {authenticated ? (
              <TopbarAuthControls mobile />
            ) : (
              <Link
                href="/watchlist"
                prefetch={false}
                onClick={() => setMobileOpen(false)}
                style={{
                  fontSize: 13,
                  color: 'var(--ink-2)',
                  padding: '8px 16px',
                  border: '1px solid var(--line)',
                  borderRadius: 999,
                }}
              >
                Account
              </Link>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
