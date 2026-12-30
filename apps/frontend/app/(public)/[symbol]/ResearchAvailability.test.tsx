import { render, screen, cleanup } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import ResearchAvailability from './ResearchAvailability';

afterEach(cleanup);
it('explains an event hold while keeping independent coverage available', () => {
  render(<ResearchAvailability hasModel={false} hasOptions historyCount={4} today="2026-10-13"
    mlPublicationStatus="held" history={[{ date: '2026-02-05', timing: 'amc', eps_actual: .4 }]} />);
  expect(screen.getByText('No model forecast for this report.')).toBeTruthy();
  expect(screen.getByText(/Independent estimates remain available/)).toBeTruthy();
  expect(screen.queryByText('No usable option quotes.')).toBeNull();
});
it('explains independent missing coverage and shows EPS even without price reactions', () => {
  render(<ResearchAvailability hasModel={false} hasOptions={false} historyCount={0} today="2026-09-24"
    history={[{ date: '2026-02-05', timing: 'amc', eps_actual: 0, eps_estimate: .3 },
      { date: '2026-10-28', timing: 'unknown', eps_estimate: .48 }]} />);
  expect(screen.getByText('No model forecast for this report.')).toBeTruthy();
  expect(screen.getByText('No usable option quotes.')).toBeTruthy();
  expect(screen.getByText('Past EPS')).toBeTruthy();
  expect(screen.getByText('0.00')).toBeTruthy();
  expect(screen.queryByText('2026-10-28')).toBeNull();
});
it('does not add missing-data messages when coverage is complete', () => {
  const { container } = render(<ResearchAvailability hasModel hasOptions historyCount={4} today="2026-09-24"
    history={[{ date: '2026-02-05', timing: 'amc', eps_actual: .4 }]} />);
  expect(container.textContent).toBe('');
});
it('explains absent actual EPS instead of treating estimates as results', () => {
  render(<ResearchAvailability hasModel={false} hasOptions={false} historyCount={5} today="2026-09-24"
    history={[{ date: '2026-02-05', timing: 'amc', eps_estimate: .3 }]} />);
  expect(screen.getByText('No reported EPS.')).toBeTruthy();
});
