import { describe, expect, it } from 'vitest';
import { formatWeekLabel, marketToday, mondayOf, parseLocalDate } from './calendarWeek';

describe('calendar week', () => {
  it('uses the New York date after midnight elsewhere', () => {
    // 08:00 on December 30 in Taipei is still 19:00 on December 29 in New York.
    expect(marketToday(new Date('2026-12-30T00:00:00Z'))).toEqual(parseLocalDate('2026-12-29'));
  });

  it('keeps Sunday evening in New York in the week that is ending', () => {
    const today = marketToday(new Date('2027-01-04T02:00:00Z'));
    expect(mondayOf(today)).toEqual(parseLocalDate('2026-12-28'));
  });

  it.each([
    ['2026-12-28', '2027-01-01', 'December 28, 2026 – January 1, 2027'],
    ['2027-01-11', '2027-01-15', 'January 11 – 15, 2027'],
    ['2026-11-30', '2026-12-04', 'November 30 – December 4, 2026'],
  ])('labels %s to %s', (start, end, label) => {
    expect(formatWeekLabel(parseLocalDate(start), parseLocalDate(end))).toBe(label);
  });
});
