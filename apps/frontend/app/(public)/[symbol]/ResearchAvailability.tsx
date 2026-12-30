import Link from 'next/link';
import type { SymbolDetail } from './symbolPageTypes';
import styles from './TickerPage.module.css';

type Props = {
  hasModel: boolean | null;
  mlPublicationStatus?: 'held' | 'eligible' | null;
  hasOptions: boolean;
  historyCount: number;
  history: SymbolDetail['earnings_history'];
  today: string;
  note?: { title: string; detail: string; source_url: string };
};

export default function ResearchAvailability({ hasModel, mlPublicationStatus, hasOptions, historyCount, history, today, note }: Props) {
  const past = (history ?? []).filter((row) => row.date <= today);
  const hasEps = past.some((row) => row.eps_actual != null && Number.isFinite(row.eps_actual));
  const messages: { title: string; detail: string; link?: boolean }[] = [
    ...(hasModel === false ? [mlPublicationStatus === 'held'
      ? { title: 'No model forecast for this report.', detail: 'It did not pass publication checks. Independent estimates remain available.', link: true }
      : { title: 'No model forecast for this report.', detail: 'No eligible forecast is available.', link: true }] : []),
    ...(!hasOptions ? [{ title: 'No usable option quotes.', detail: 'No pair passed the quote-quality checks, so expirations and Greeks are missing.' }] : []),
    ...(historyCount < 2 ? [{ title: 'Not enough past reports.', detail: 'The history chart needs at least two reports with closing prices on both sides.' }] : []),
    ...(!hasEps ? [{ title: 'No reported EPS.', detail: 'The saved data only has estimates for this company.' }] : []),
  ];
  const standaloneEps = historyCount < 2 && hasEps;
  if (!messages.length && !note && !standaloneEps) return null;
  return (
    <section className={styles.notes} aria-label="Research availability">
      {note && (
        <p><strong>{note.title}.</strong> {note.detail} <a href={note.source_url} target="_blank" rel="noreferrer">Company update</a></p>
      )}
      {messages.map(({ title, detail, link }) => (
        <p key={title}>
          <strong>{title}</strong> {detail}{link && <> <Link href="/validation">How forecasts are checked</Link></>}
        </p>
      ))}
      {standaloneEps && (
        <div className={styles.tableWrap}>
          <h2>Past EPS</h2>
          <table className={styles.table}>
            <thead><tr><th scope="col">Reported</th><th scope="col">Actual</th><th scope="col">Estimate</th></tr></thead>
            <tbody>{past.filter((row) => row.eps_actual != null || row.eps_estimate != null)
              .sort((a, b) => b.date.localeCompare(a.date)).slice(0, 12).map((row) => (
              <tr key={row.date}><th scope="row">{row.date}</th><td>{row.eps_actual?.toFixed(2) ?? '\u2013'}</td><td>{row.eps_estimate?.toFixed(2) ?? '\u2013'}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}
