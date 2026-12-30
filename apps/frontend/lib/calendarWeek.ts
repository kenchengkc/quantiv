import { etDateIso } from './marketHours';

/** Calendar dates are held as local midnights, so format them with local getters. */
export function parseLocalDate(iso: string): Date {
  const [year, month, day] = iso.slice(0, 10).split('-').map(Number);
  return new Date(year, (month ?? 1) - 1, day ?? 1);
}

/** Today's date in New York, whatever the visitor's own time zone. */
export function marketToday(now = new Date()): Date {
  return parseLocalDate(etDateIso(now));
}

export function mondayOf(date: Date): Date {
  const monday = new Date(date);
  const weekday = monday.getDay();
  monday.setDate(monday.getDate() + (weekday === 0 ? -6 : 1 - weekday));
  monday.setHours(0, 0, 0, 0);
  return monday;
}

export function formatWeekLabel(start: Date, end: Date): string {
  const month = (date: Date) => date.toLocaleDateString('en-US', { month: 'long' });
  const first = `${month(start)} ${start.getDate()}`;
  if (start.getFullYear() !== end.getFullYear()) {
    return `${first}, ${start.getFullYear()} – ${month(end)} ${end.getDate()}, ${end.getFullYear()}`;
  }
  const last = start.getMonth() === end.getMonth() ? end.getDate() : `${month(end)} ${end.getDate()}`;
  return `${first} – ${last}, ${end.getFullYear()}`;
}
