import { afterEach, expect, test, vi } from 'vitest';
import { HealthPoll } from './health-poll';

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

test('coalesce slow polls and ignore a reply from before the server hello', async () => {
  const publish = vi.fn();
  const poll = new HealthPoll(publish);
  let stale!: (value: Response) => void;
  const read = vi.fn().mockReturnValueOnce(new Promise<Response>(resolve => { stale = resolve; }))
    .mockResolvedValueOnce(Response.json({state: 'live'}));
  vi.stubGlobal('fetch', read);
  const first = poll.read();
  await poll.read();
  expect(read).toHaveBeenCalledOnce();
  poll.reset();
  expect(read.mock.calls[0][1].signal.aborted).toBe(true);
  await poll.read();
  stale(Response.json({state: 'no_camera'}));
  await first;
  expect(publish).toHaveBeenCalledExactlyOnceWith({state: 'live'});
});

test('a stalled health read expires, clears stale status and permits recovery', async () => {
  vi.useFakeTimers();
  const publish = vi.fn();
  const poll = new HealthPoll(publish);
  vi.stubGlobal('fetch', vi.fn().mockImplementationOnce((_, {signal}) =>
    new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason))))
    .mockResolvedValueOnce(Response.json({state: 'live'})));
  const first = poll.read();
  await vi.advanceTimersByTimeAsync(3000);
  await first;
  expect(publish).toHaveBeenCalledExactlyOnceWith(null);
  await poll.read();
  expect(publish).toHaveBeenLastCalledWith({state: 'live'});
});
