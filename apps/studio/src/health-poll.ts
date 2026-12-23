import type { Health } from './protocol';

/** One outstanding read. A socket transition or hello supersedes the old server's response. */
export class HealthPoll {
  private active?: AbortController;
  private readonly publish: (health: Health | null) => void;

  constructor(publish: (health: Health | null) => void) { this.publish = publish; }

  reset() {
    this.active?.abort();
    this.active = undefined;
  }

  async read() {
    if (this.active) return;
    const request = this.active = new AbortController();
    const timeout = setTimeout(() => request.abort(), 3000);
    let value: Health | null = null;
    try {
      const response = await fetch('/api/health', { cache: 'no-store', signal: request.signal });
      if (response.ok) value = await response.json() as Health;
    } catch {
      // A missed reading is unknown. The next tick retries.
    } finally {
      clearTimeout(timeout);
    }
    if (this.active !== request) return;
    this.active = undefined;
    this.publish(request.signal.aborted ? null : value);
  }
}
