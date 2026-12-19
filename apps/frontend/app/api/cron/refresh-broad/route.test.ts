// @vitest-environment node
import { NextRequest } from 'next/server';
import { readFileSync } from 'node:fs';
import { basename } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { GET } from './route';

const writes = vi.hoisted(() => new Map<string, unknown>());
vi.mock('@upstash/redis', () => ({
  Redis: class {
    pipeline() {
      return { set: writes.set.bind(writes), exec: vi.fn() };
    }
  },
}));
vi.mock('node:fs', () => ({
  existsSync: () => true,
  readFileSync: vi.fn(() => JSON.stringify({ events: [
    { ticker: 'PAYX', earnings_date: '2026-12-22', timing: 'bmo' },
    { ticker: 'XYZ', earnings_date: '2026-12-21', timing: 'amc' },
  ] })),
}));

beforeEach(() => {
  writes.clear();
  vi.useFakeTimers();
  for (const key of ['BROAD_REFRESH_SECRET', 'POLYGON_API_KEY', 'UPSTASH_REDIS_REST_URL', 'UPSTASH_REDIS_REST_TOKEN']) {
    vi.stubEnv(key, 'test');
  }
});

afterEach(() => {
  vi.mocked(readFileSync).mockReset();
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

async function refresh(today: string, missing?: string) {
  vi.setSystemTime(new Date(`${today}T23:00:00Z`));
  const dates: string[] = [];
  vi.stubGlobal('fetch', async (url: string) => {
    const date = new URL(url).pathname.slice(-10);
    dates.push(date);
    if (date === missing) return new Response(null, { status: 503 });
    const c = date === '2026-12-22' ? 110 : date === '2026-12-21' ? 108 : 100;
    return Response.json({ results: ['PAYX', 'WHR', 'EPAC', 'XYZ'].map(T => ({ T, c })) });
  });
  const result = await GET(new NextRequest('http://localhost/api/cron/refresh-broad', {
    headers: { authorization: 'Bearer test' },
  }));
  expect(result.status).toBe(200);
  expect((await result.json()).groupedIsCurrent).toBe(!missing);
  return dates;
}

it('never substitutes Friday when Monday fails before a Tuesday reaction', async () => {
  await refresh('2026-12-22', '2026-12-21');
  expect(writes.has('realized:PAYX')).toBe(false);
  expect(writes.has('realized:XYZ')).toBe(false);
  expect(writes.get('quote:PAYX')).toMatchObject({ tick: { price: 110, previousClose: null } });
  expect([...writes.keys()].some((key) => key.startsWith('prevclose:'))).toBe(false);
});

it('uses the same two closes for Monday AMC and Tuesday BMO', async () => {
  await refresh('2026-12-22');
  const pct = 110 / 108 - 1;
  expect(writes.get('realized:PAYX')).toEqual({ date: '2026-12-22', pct });
  expect(writes.get('realized:XYZ')).toEqual({ date: '2026-12-21', pct });
  expect(writes.get('prevclose:2026-12-21:PAYX')).toBe(108);
});

it('keeps the last good quote when the latest session is missing', async () => {
  await refresh('2026-12-22', '2026-12-22');
  expect(writes.has('quote:PAYX')).toBe(false);
  expect(writes.has('realized:PAYX')).toBe(false);
  expect(writes.get('prevclose:2026-12-21:PAYX')).toBe(108);
});

it.each([
  ['2026-12-21', '2026-12-21', '2026-12-18'],
  ['2026-05-26', '2026-05-26', '2026-05-22'],
  ['2026-12-20', '2026-12-18', '2026-12-17'],
])('requests only the last two completed sessions on %s', async (today, latest, previous) => {
  expect(await refresh(today)).toEqual([latest, previous]);
  expect(writes.get('quote:PAYX')).toMatchObject({ sessionDate: latest });
  expect(writes.has(`prevclose:${today === latest ? previous : latest}:PAYX`)).toBe(true);
});

it('dates weekend quotes for the same upcoming reporters and weeks as the calendar', async () => {
  const published: Record<string, string> = { '2026-12-21': 'XYZ', '2027-01-04': 'EPAC' };
  vi.mocked(readFileSync).mockImplementation((path) => {
    if (String(path).endsWith('calendar-reference.json')) {
      return JSON.stringify({
        release_id: 'corrected',
        window: { start: '2026-12-21', end: '2027-01-01' },
        events: [
          { ticker: 'PAYX', earnings_date: '2026-12-22', timing: 'bmo' },
          { ticker: 'WHR', earnings_date: '2026-12-28', timing: 'amc' },
        ],
      });
    }
    const start = basename(String(path), '.json');
    const ticker = published[start];
    return JSON.stringify({
      metadata: {}, window: { start },
      events: ticker ? [{ ticker, earnings_date: start, timing: 'amc' }] : [],
    });
  });
  await refresh('2026-12-19');
  expect(writes.has('quote:XYZ')).toBe(false);
  for (const symbol of ['PAYX', 'WHR', 'EPAC']) {
    expect(writes.get(`quote:${symbol}`)).toMatchObject({
      session: 'closed', sessionDate: '2026-12-18', tick: { price: 100, previousClose: 100 },
    });
  }
});
