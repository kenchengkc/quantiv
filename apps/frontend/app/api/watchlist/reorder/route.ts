import { NextRequest, NextResponse } from 'next/server';
import { auth } from '@clerk/nextjs/server';
import { sql } from '@/lib/db';

export const dynamic = 'force-dynamic';
export const revalidate = 0;

const SYMBOL_RE = /^[A-Z][A-Z.\-]{0,9}$/;
const PRIVATE_NO_STORE = {
  'Cache-Control': 'private, no-store, max-age=0, must-revalidate',
};

function json(body: unknown, init?: ResponseInit) {
  return NextResponse.json(body, {
    ...init,
    headers: {
      ...PRIVATE_NO_STORE,
      ...(init?.headers ?? {}),
    },
  });
}

export async function PUT(req: NextRequest) {
  const { userId } = await auth();
  if (!userId) {
    return json({ error: 'unauthorized' }, { status: 401 });
  }
  const body = (await req.json().catch(() => null)) as { symbols?: unknown } | null;
  const raw = body?.symbols;
  if (!Array.isArray(raw) || !raw.length || !raw.every((s) => typeof s === 'string')) {
    return json({ error: 'symbols[] required' }, { status: 400 });
  }
  const symbols = raw.map((s) => s.trim().toUpperCase());
  if (new Set(symbols).size !== symbols.length || symbols.some((s) => !SYMBOL_RE.test(s))) {
    return json({ error: 'invalid symbol order' }, { status: 400 });
  }

  // Lock before checking membership so a concurrent removal cannot leave a partial order.
  const updated = await sql`
    WITH current_list AS (
      SELECT symbol FROM watchlist WHERE user_id = ${userId} ORDER BY symbol FOR UPDATE
    )
    UPDATE watchlist AS w
    SET position = requested.ord - 1
    FROM unnest(${symbols}::text[]) WITH ORDINALITY AS requested(symbol, ord)
    WHERE w.user_id = ${userId} AND w.symbol = requested.symbol
      AND (
        SELECT count(*) = ${symbols.length} AND bool_and(symbol = ANY(${symbols}::text[]))
        FROM current_list
      )
    RETURNING w.symbol
  `;
  if (updated.length !== symbols.length) {
    return json({ error: 'watchlist membership changed' }, { status: 409 });
  }
  return json({ symbols });
}
