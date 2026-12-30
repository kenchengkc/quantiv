import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import WatchlistPage from '@/app/(authenticated)/watchlist/WatchlistPageClient';
import SymbolPage from '@/app/(public)/[symbol]/SymbolPageClient';
import type { SymbolDetail } from '@/app/(public)/[symbol]/symbolPageTypes';

vi.mock('next/navigation', () => ({ useParams: () => ({}), useRouter: () => ({}) }));
vi.mock('@/lib/watchlist', () => {
  const symbols = ['TEST'];
  return { useWatchlist: () => ({ symbols, isLoaded: true }) };
});

const date = '2099-09-08';
const reference = [{ ticker: 'TEST', earnings_date: date, timing: 'amc' }];
const symbol = {
  symbol: 'TEST', as_of_date: '2099-09-01', spot_price: 100, straddle_features: [],
  expected_move: { earnings_date: date, timing: 'bmo', iv_pct: .091, em_ml_pct: .07, straddle_pct: .025,
    model_horizon: 7, p10: .02, p25: .04, p50: .07, p75: .1, p90: .13 },
};

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

function serve(data: SymbolDetail = symbol, calendar: Response | Promise<Response> = Response.json({ events: reference }),
  predict = vi.fn<(url: string) => Response | Promise<Response>>(() => Response.json({ items: [] })),
  price = () => 100) {
  vi.stubGlobal('fetch', async (url: string) => {
    if (url === '/calendar-reference.json') return calendar;
    if (url === '/symbols/TEST.json') return Response.json(data);
    if (url.startsWith('/api/stocks/batch-price')) return Response.json({ data: [{ symbol: 'TEST', price: price() }] });
    if (url.startsWith('/api/ml/')) return predict(url);
    return Response.json({});
  });
  return predict;
}

it('keeps an undated expiry out of the ticker and watchlist earnings forecasts', async () => {
  const generic = { ...symbol, expected_move: { expiration: date, iv_pct: .091, straddle_pct: .025 } };
  serve(generic, Response.json({ events: [] }));
  const ticker = render(<SymbolPage initialSymbol="TEST" initialData={generic} calendarEvents={[]} />);
  expect(await screen.findByText('$100.00')).toBeTruthy();
  expect(screen.getByText('Earnings date unconfirmed')).toBeTruthy();
  expect(ticker.container.textContent).not.toContain('±9.1');
  expect(screen.queryByText('Market vs model vs history')).toBeNull();
  ticker.unmount();
  const watch = render(<WatchlistPage />);
  expect(await screen.findByText('$100.00')).toBeTruthy();
  expect(watch.container.textContent).not.toContain('±9.1');
});

it('rejects a stale expiry when a newer earnings date has been supplied', async () => {
  const data = { ...symbol, next_earnings: '2099-10-10', next_earnings_timing: 'amc' };
  serve(data, Response.json({ events: [] }));
  const { container, unmount } = render(<SymbolPage initialSymbol="TEST" initialData={data} calendarEvents={[]} />);
  expect(await screen.findByText('$100.00')).toBeTruthy();
  expect(container.textContent).not.toContain('±9.1');
  unmount();
  render(<WatchlistPage />);
  expect(await screen.findByText('After close')).toBeTruthy();
});

it('withdraws the old ticker forecast and spot-update control after a same-date session change', async () => {
  serve();
  const { container } = render(<SymbolPage initialSymbol="TEST" initialData={symbol} calendarEvents={reference} />);
  expect(await screen.findByText('$100.00')).toBeTruthy();
  expect(container.textContent).toContain('after the close');
  expect(container.textContent).not.toContain('±9.1');
  expect(screen.queryByRole('tab', { name: 'Spot-updated' })).toBeNull();
});

it('drops the conflicting watchlist forecast and excludes it from batch re-scoring', async () => {
  const predict = serve();
  const { container } = render(<WatchlistPage />);
  expect(await screen.findByText('After close')).toBeTruthy();
  expect(await screen.findByText('$100.00')).toBeTruthy();
  expect(container.textContent).not.toContain('±9.1');
  expect(predict).not.toHaveBeenCalled();
});

it('excludes another ticker’s research for the same date and reporting session', async () => {
  const other = { ...symbol, symbol: 'OTHER', expected_move: { ...symbol.expected_move, timing: 'amc' } };
  const predict = serve(other);
  const { container } = render(<WatchlistPage />);
  expect(await screen.findByText('$100.00')).toBeTruthy();
  expect(container.textContent).toContain('After close');
  expect(container.textContent).not.toContain('±9.1');
  expect(predict).not.toHaveBeenCalled();
});

it('keeps a matching frozen watchlist forecast without requesting a new score', async () => {
  const frozen = { ...symbol, expected_move: { ...symbol.expected_move, timing: 'amc', forecast_frozen: true } };
  const predict = serve(frozen);
  const { container } = render(<WatchlistPage />);
  expect(await screen.findByText(/±9\.1/)).toBeTruthy();
  expect(container.textContent).toContain('After close');
  expect(predict).not.toHaveBeenCalled();
});

it('checks the archived ticker row’s session before using its frozen forecast', async () => {
  const past = '2020-09-08';
  const data = { ...symbol, expected_move: undefined, earnings_history: [
    { date: past, timing: 'bmo', implied: .083, implied_as_of: '2020-09-07' },
  ] };
  vi.stubGlobal('fetch', async () => Response.json({}));
  const { container, rerender } = render(<SymbolPage initialSymbol="TEST" initialData={data}
    calendarEvents={[{ ticker: 'TEST', earnings_date: past, timing: 'bmo' }]} />);
  expect(container.textContent).toContain('±8.3');
  await act(async () => {
    rerender(<SymbolPage initialSymbol="TEST" initialData={data}
      calendarEvents={[{ ticker: 'TEST', earnings_date: past, timing: 'amc' }]} />);
  });
  expect(container.textContent).not.toContain('±8.3');
});

it('waits for the initial watchlist reference before asking for a spot update', async () => {
  let release!: (response: Response) => void;
  const calendar = new Promise<Response>((resolve) => { release = resolve; });
  const predict = serve(symbol, calendar);
  render(<WatchlistPage />);
  expect(await screen.findByText(/±9\.1/)).toBeTruthy();
  expect(predict).not.toHaveBeenCalled();
  await act(async () => { release(new Response(null, { status: 503 })); });
  expect(predict).toHaveBeenCalledWith('/api/ml/batch-predict');
});

it.each([false, true])('queues a changed quote until the cooldown ends unless switching to nightly (%s)', async (switchBack) => {
  vi.useFakeTimers();
  const beforeOpen = [{ ...reference[0], timing: 'bmo' }];
  let price = 100;
  const predict = vi.fn<(url: string) => Response>(() => Response.json({
    source: 'computed', inference_mode: 'spot_updated_snapshot', em_ml_pct: .18,
  }));
  serve(symbol, Response.json({ events: beforeOpen }), predict, () => price);
  const { container } = render(<SymbolPage initialSymbol="TEST" initialData={symbol} calendarEvents={beforeOpen} />);
  const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
  await advance(1000);
  await act(async () => { fireEvent.click(screen.getByRole('tab', { name: 'Spot-updated' })); });
  expect(container.textContent).toContain('Spot-updated model±18.0%');
  price = 101;
  await advance(29050);
  expect(predict).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('tab', { name: 'Updating…' })).toBeTruthy();
  if (switchBack) fireEvent.click(screen.getByRole('tab', { name: 'Nightly' }));
  await advance(1000);
  expect(predict).toHaveBeenCalledTimes(switchBack ? 1 : 2);
  expect(container.textContent).toContain(switchBack ? 'Nightly model±7.0%' : 'Spot-updated model±18.0%');
});

it('ignores a late spot prediction from the previous reporting session', async () => {
  const beforeOpen = [{ ...reference[0], timing: 'bmo' }];
  let completeBeforeOpen!: (response: Response) => void;
  const pending = new Promise<Response>((resolve) => { completeBeforeOpen = resolve; });
  const spotForecast = (pct: number) => Response.json({
    source: 'computed', inference_mode: 'spot_updated_snapshot', em_ml_pct: pct,
  });
  const predict = vi.fn<(url: string) => Response | Promise<Response>>(() => spotForecast(.18))
    .mockReturnValueOnce(pending);
  serve(symbol, Response.json({ events: beforeOpen }), predict);
  const { container, rerender } = render(<SymbolPage initialSymbol="TEST" initialData={symbol} calendarEvents={beforeOpen} />);
  await screen.findByText('$100.00');
  fireEvent.click(screen.getByRole('tab', { name: 'Spot-updated' }));
  expect(predict).toHaveBeenCalledTimes(1);

  const updated = { ...symbol, expected_move: { ...symbol.expected_move, timing: 'amc' } };
  await act(async () => {
    rerender(<SymbolPage initialSymbol="TEST" initialData={updated} calendarEvents={reference} />);
  });
  await act(async () => { completeBeforeOpen(spotForecast(.33)); });
  expect(container.textContent).not.toContain('±33.0%');
  expect(container.textContent).toContain('Spot-updated model±18.0%');
});
