import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';
import { useWatchlist } from './watchlist';

vi.mock('@clerk/nextjs', () => ({ useAuth: () => ({ isLoaded: true, isSignedIn: true }) }));

afterEach(() => { vi.unstubAllGlobals(); });

it('reloads membership after another tab changes the list during a reorder', async () => {
  const client = new QueryClient();
  const latest = ['AAPL', 'MSFT', 'NVDA'];
  const request = vi.fn()
    .mockResolvedValueOnce(Response.json({ symbols: ['AAPL', 'MSFT'] }))
    .mockResolvedValueOnce(new Response(null, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ symbols: latest }));
  vi.stubGlobal('fetch', request);
  const { result } = renderHook(useWatchlist, {
    wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  });
  await waitFor(() => expect(result.current.isLoaded).toBe(true));
  act(() => result.current.reorder(['MSFT', 'AAPL']));
  await waitFor(() => expect(result.current.symbols).toEqual(latest));
  expect(request.mock.calls.map(([url]) => url)).toEqual([
    '/api/watchlist', '/api/watchlist/reorder', '/api/watchlist',
  ]);
});
