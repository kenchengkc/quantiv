'use client';

import { ChevronLeft } from 'lucide-react';
import { TickerLogo } from '@/components/TickerLogo';
import { companyName } from '@/lib/companyNames';
import { SkeletonBlock } from './SymbolPageHeader';
import type { LivePrice } from './symbolPageTypes';
import styles from './TickerPage.module.css';

export function SymbolPageLoading({ symbol }: { symbol: string }) {
  const name = companyName(symbol);

  return (
    <div className={`qv-symbol-page-shell ${styles.shell}`} aria-busy="true">
      <header className={styles.header}>
        <div>
          <div className={styles.back}><SkeletonBlock width={132} height={16} /></div>
          <div className={styles.identity}>
            <SkeletonBlock width={48} height={48} radius={8} />
            <h1>
              <span className="qv-detail-symbol">{symbol}</span>
              {name !== symbol && <span className={styles.company}>{name}</span>}
            </h1>
          </div>
          <div className={styles.report}><SkeletonBlock width={300} height={20} /></div>
        </div>
        <div className={styles.quote}>
          <SkeletonBlock width={128} height={34} />
          <SkeletonBlock width={110} height={16} />
          <div className={styles.source}><SkeletonBlock width={156} height={14} /></div>
        </div>
      </header>
      <div className={styles.main}>
        <div>
          <SkeletonBlock width={180} height={20} />
          <div style={{ marginTop: 10 }}><SkeletonBlock width={210} height={64} /></div>
          <div style={{ marginTop: 16 }}><SkeletonBlock height={72} /></div>
          <div style={{ marginTop: 24 }}><SkeletonBlock height={120} /></div>
        </div>
        <SkeletonBlock height={440} />
      </div>
    </div>
  );
}

export function SymbolPageUnavailable({
  symbol,
  live,
  backLabel,
  onBack,
}: {
  symbol: string;
  live: LivePrice | null;
  backLabel: string;
  onBack: () => void;
}) {
  const tick = live?.symbol === symbol ? live : null;
  const knownName = companyName(symbol);
  const hasFriendlyName = knownName !== symbol;
  const pct = tick?.changePct;
  const change = tick?.change;
  const flat = pct != null && Math.round(pct * 10000) / 10000 === 0;
  const upMove = !flat && (pct ?? 0) >= 0;
  const arrow = pct == null ? '' : flat ? '–' : upMove ? '▲' : '▼';
  const tone = pct == null
    ? 'var(--ink-3)'
    : flat
      ? 'var(--ink-4)'
      : upMove
        ? 'var(--up)'
        : 'var(--down)';

  return (
    <div style={{ maxWidth: 720, margin: '0 auto', padding: '40px 28px' }}>
      <button
        type="button"
        onClick={onBack}
        className="chip"
        style={{
          border: 'none',
          color: 'var(--ink-3)',
          paddingLeft: 0,
          cursor: 'pointer',
        }}
      >
        <ChevronLeft size={14} /> {backLabel}
      </button>

      <div
        style={{
          marginTop: 20,
          display: 'flex',
          alignItems: 'center',
          gap: 18,
          padding: '20px 0 24px',
          borderBottom: '1px solid var(--line)',
        }}
      >
        <TickerLogo
          ticker={symbol}
          size={60}
          radius={10}
          loading="eager"
          fallbackStyle={{
            fontSize: Math.max(14, 60 * 0.32),
            fontWeight: 700,
            letterSpacing: 0,
          }}
        />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            className="serif"
            style={{
              fontSize: 36,
              fontWeight: 800,
              letterSpacing: '-0.025em',
              lineHeight: 1,
            }}
          >
            {symbol}
          </div>
          {hasFriendlyName && (
            <div
              style={{
                marginTop: 6,
                fontSize: 13,
                color: 'var(--ink-3)',
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
              }}
            >
              {knownName}
            </div>
          )}
        </div>
        {tick?.price != null && (
          <div style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
            <div
              className="serif tnum"
              style={{
                fontSize: 24,
                fontWeight: 700,
                letterSpacing: '-0.015em',
              }}
            >
              ${tick.price.toFixed(2)}
            </div>
            {pct != null && (
              <div className="mono tnum" style={{ fontSize: 12, color: tone, marginTop: 2 }}>
                {arrow} {change != null ? `$${Math.abs(change).toFixed(2)} ` : ''}({Math.abs(pct * 100).toFixed(2)}%)
              </div>
            )}
          </div>
        )}
      </div>

      <div
        style={{
          marginTop: 24,
          padding: '24px 22px',
          border: '1px solid var(--line)',
          borderRadius: 12,
          background: 'var(--bg-2)',
          color: 'var(--ink-2)',
          fontSize: 13.5,
          lineHeight: 1.55,
        }}
      >
        <div
          style={{
            fontSize: 10,
            letterSpacing: '0.18em',
            textTransform: 'uppercase',
            color: 'var(--ink-4)',
            marginBottom: 8,
          }}
        >
          Options data not tracked
        </div>
        <div
          className="serif"
          style={{
            fontSize: 18,
            fontWeight: 600,
            color: 'var(--ink)',
            marginBottom: 8,
          }}
        >
          We don&apos;t have an options snapshot for {symbol} yet.
        </div>
        <div style={{ color: 'var(--ink-3)', fontSize: 13 }}>
          Expected moves, IV rank, straddle quotes, and the historical implied-vs-actual chart all require an
          options-chain ingest for this symbol. Live spot quotes above{' '}
          {tick?.price != null ? 'are working' : 'will appear when the market is open'}.
        </div>
      </div>
    </div>
  );
}
