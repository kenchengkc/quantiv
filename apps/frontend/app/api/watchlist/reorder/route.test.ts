// @vitest-environment node
import { NextRequest } from 'next/server';
import { beforeEach, expect, it, vi } from 'vitest';
import { PUT } from './route';

const sql = vi.hoisted(() => vi.fn());
vi.mock('@/lib/db', () => ({ sql }));
vi.mock('@clerk/nextjs/server', () => ({ auth: async () => ({ userId: 'first' }) }));

function reorder(symbols: unknown[]) {
  return PUT(new NextRequest('http://localhost/api/watchlist/reorder', {
    method: 'PUT', body: JSON.stringify({ symbols }),
  }));
}

beforeEach(() => { sql.mockReset(); });

it('rejects stale membership without inserting or deleting watchlist entries', async () => {
  sql.mockResolvedValue([]);
  const response = await reorder(['MSFT', 'AAPL']);
  expect(response.status).toBe(409);
  expect(sql).toHaveBeenCalledOnce();
  const statement = sql.mock.calls[0][0].join('?');
  expect(statement).toMatch(/UPDATE watchlist/i);
  expect(statement).not.toMatch(/INSERT|DELETE/i);
});

it('returns the requested order even when the database returns rows in a different order', async () => {
  sql.mockResolvedValue([{ symbol: 'AAPL' }, { symbol: 'MSFT' }]);
  const response = await reorder([' msft ', 'AAPL']);
  expect(response.status).toBe(200);
  expect(await response.json()).toEqual({ symbols: ['MSFT', 'AAPL'] });
});

it('rejects malformed, empty and duplicate orders before writing', async () => {
  for (const symbols of [[], ['AAPL', 1], ['AAPL', ''], ['MSFT', 'msft']]) {
    expect((await reorder(symbols)).status).toBe(400);
  }
  expect(sql).not.toHaveBeenCalled();
});
