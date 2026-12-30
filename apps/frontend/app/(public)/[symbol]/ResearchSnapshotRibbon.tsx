import styles from './TickerPage.module.css';

type ForecastEvidence = {
  validated_at: string;
  quality: {
    status: string;
    issue_count: number;
  };
  coverage: {
    rows: number;
    symbols: number;
    events: number;
    horizons: number[];
  };
  controls: {
    evaluated: number;
    exceptions: number;
  };
};

function isForecastEvidence(value: unknown): value is ForecastEvidence {
  if (!value || typeof value !== 'object') return false;
  const evidence = value as Partial<ForecastEvidence>;
  return (
    typeof evidence.validated_at === 'string' &&
    typeof evidence.quality?.status === 'string' &&
    typeof evidence.quality?.issue_count === 'number' &&
    typeof evidence.controls?.evaluated === 'number' &&
    typeof evidence.controls?.exceptions === 'number'
  );
}

function shortDate(value?: string | null): string {
  if (!value) return 'Not reported';
  const date = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  if (!Number.isFinite(date.getTime())) return value;
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

function timingLabel(value?: string | null): string {
  const timing = (value ?? '').toLowerCase();
  if (['amc', 'after_market_close', 'after_close'].includes(timing)) {
    return 'after close';
  }
  if (['bmo', 'before_market_open', 'before_open'].includes(timing)) {
    return 'before open';
  }
  return 'time unconfirmed';
}

export default function ResearchSnapshotRibbon({
  evidence: rawEvidence,
  optionsDate,
  earningsDate,
  earningsTiming,
  modelSnapshotDate,
  modelHorizon,
}: {
  evidence: unknown;
  optionsDate: string | null;
  earningsDate?: string | null;
  earningsTiming?: string | null;
  modelSnapshotDate?: string | null;
  modelHorizon?: number | null;
}) {
  const evidence = isForecastEvidence(rawEvidence) ? rawEvidence : null;
  const passed = evidence?.quality.status === 'passed';
  const statusLabel = evidence
    ? passed
      ? 'The forecast release passed validation'
      : 'The forecast release needs review'
    : 'Validation results are unavailable';
  const modelLabel =
    modelHorizon != null && Number.isFinite(modelHorizon)
      ? `${modelHorizon}-day model`
      : 'Not used';
  const controlsValue = evidence
    ? `${evidence.controls.evaluated} controls`
    : 'Controls not reported';
  const controlsDetail = evidence
    ? `${evidence.controls.exceptions} exceptions, checked ${shortDate(evidence.validated_at)}`
    : 'No validation manifest was loaded';

  const stages = [
    { label: 'Options snapshot', value: shortDate(optionsDate), detail: optionsDate ? 'Frozen chain inputs' : '' },
    { label: 'Earnings event', value: shortDate(earningsDate), detail: timingLabel(earningsTiming) },
    { label: 'Forecast model', value: modelLabel, detail: modelSnapshotDate ? `Inputs from ${shortDate(modelSnapshotDate)}` : '' },
    { label: 'Forecast checks', value: controlsValue, detail: controlsDetail },
  ];

  return (
    <section className={styles.section} aria-label="Research snapshot and forecast validation">
      <div className={styles.sectionHead}><h2>Research snapshot</h2></div>
      <p className={styles.sub}>End-of-day research. {statusLabel}.</p>
      <dl className={styles.stats}>
        {stages.map(({ label, value, detail }) => (
          <div key={label}><dt>{label}</dt><dd><b>{value}</b><span>{detail}</span></dd></div>
        ))}
      </dl>
    </section>
  );
}
