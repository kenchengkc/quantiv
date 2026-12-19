export type HomeCalendarFilter = 'popular' | 'sp500' | 'movers' | 'all';

export const HOME_CALENDAR_WEEKS = [
  { offset: -1, label: 'Last week' },
  { offset: 0, label: 'This week' },
  { offset: 1, label: 'Next week' },
  { offset: 2, label: 'In two weeks' },
  { offset: 3, label: 'In three weeks' },
] as const;

export function parseHomeSearchParams(sp: {
  offset?: string;
  filter?: string;
}): { initialOffset: number; initialFilter: HomeCalendarFilter } {
  const v = Number(sp.offset);
  const initialOffset = HOME_CALENDAR_WEEKS.some(week => week.offset === v) ? v : 0;
  const f = sp.filter;
  const initialFilter: HomeCalendarFilter =
    f === 'popular' || f === 'sp500' || f === 'movers' || f === 'all'
      ? f
      : 'popular';
  return { initialOffset, initialFilter };
}
