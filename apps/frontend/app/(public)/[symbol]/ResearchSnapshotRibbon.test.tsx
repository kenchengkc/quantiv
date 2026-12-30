import type { ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, describe, expect, it } from 'vitest';
import ResearchSnapshotRibbon from './ResearchSnapshotRibbon';
import { optionObservationDate } from './symbolPageUtils';

const roots: Root[] = [];

function render(ui: ReactNode): HTMLElement {
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  roots.push(root);
  flushSync(() => root.render(ui));
  return container;
}

afterEach(() => {
  roots.splice(0).forEach((root) => {
    flushSync(() => root.unmount());
  });
  document.body.replaceChildren();
});

describe('ResearchSnapshotRibbon', () => {
  it('uses the event observation and only recovers a missing date from the same option', () => {
    const data = { symbol: 'NKE', as_of_date: '2026-12-18', spot_price: 32, straddle_features: [] };
    const move = { forecast_frozen: true, straddle_pct: 0.096, expiration: '2026-12-31' };
    const report = {
      date: '2026-12-17', timing: 'amc', implied: 0.096,
      implied_expiration: '2026-12-31', implied_as_of: '2026-12-16',
    };
    expect(optionObservationDate({ ...move, as_of_date: '2026-12-16' }, data)).toBe('2026-12-16');
    expect(optionObservationDate(move, data, report)).toBe('2026-12-16');
    expect(optionObservationDate(move, data, { ...report, implied: 0.08 })).toBeNull();
    expect(optionObservationDate({ ...move, forecast_frozen: false }, data)).toBeNull();
  });

  it('keeps missing observation dates independent', () => {
    const modelOnly = render(
      <ResearchSnapshotRibbon evidence={null} optionsDate={null} modelSnapshotDate="2026-12-16" />,
    );
    expect(modelOnly.textContent).toContain('Options snapshotNot reported');
    expect(modelOnly.textContent).not.toContain('Frozen chain inputs');
    expect(modelOnly.textContent).toContain('Inputs from Dec 16');

    const optionsOnly = render(
      <ResearchSnapshotRibbon evidence={null} optionsDate="2026-12-14" />,
    );
    expect(optionsOnly.textContent).toContain('Options snapshotDec 14');
    expect(optionsOnly.textContent).not.toContain('Inputs from Dec 14');
  });

  it('shows one concise ticker-level lineage without receipt hashes', () => {
    const container = render(
      <ResearchSnapshotRibbon
        evidence={{
          validated_at: '2026-08-30T17:31:26Z',
          receipt_id: 'sha256:do-not-render',
          quality: { status: 'passed', issue_count: 0 },
          coverage: { rows: 91, symbols: 39, events: 39, horizons: [3, 7, 14, 21] },
          controls: { evaluated: 24, exceptions: 0 },
        }}
        optionsDate="2026-08-28"
        earningsDate="2026-09-10"
        earningsTiming="amc"
        modelSnapshotDate="2026-08-28"
        modelHorizon={14}
      />,
    );

    expect(container.textContent).toContain('Research snapshot');
    expect(container.textContent).toContain('Options snapshotAug 28');
    expect(container.textContent).toContain('Earnings eventSep 10after close');
    expect(container.textContent).toContain('Forecast model14-day model');
    expect(container.textContent).toContain('Forecast checks24 controls0 exceptions');
    expect(container.textContent).toContain('End-of-day research');
    expect(container.textContent).not.toContain('sha256');
  });
});
