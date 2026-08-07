import { describe, expect, it, vi } from 'vitest';

import { DataEnvironmentTracker } from './data-environment';

describe('runtime data environment', () => {
  it('keeps local fixtures explicit and ignores server headers without a server', () => {
    const tracker = new DataEnvironmentTracker(false);

    tracker.observeResponseHeader('official');

    expect(tracker.getSnapshot()).toBe('local_demo');
    expect(tracker.usesLocalFixtures).toBe(true);
    expect(tracker.fixtureMode).toBe(true);
  });

  it('starts fail-closed and trusts only exact environment receipts', () => {
    const tracker = new DataEnvironmentTracker(true);
    const listener = vi.fn();
    const unsubscribe = tracker.subscribe(listener);

    expect(tracker.getSnapshot()).toBe('server_unknown');
    expect(tracker.fixtureMode).toBe(true);

    tracker.observeResponseHeader('demo');
    expect(tracker.getSnapshot()).toBe('server_demo');
    expect(tracker.fixtureMode).toBe(true);

    tracker.observeResponseHeader('official');
    expect(tracker.getSnapshot()).toBe('official');
    expect(tracker.fixtureMode).toBe(false);

    tracker.observeResponseHeader(null);
    expect(tracker.getSnapshot()).toBe('server_unknown');
    expect(tracker.fixtureMode).toBe(true);
    expect(listener).toHaveBeenCalledTimes(3);

    unsubscribe();
    tracker.observeResponseHeader('official ');
    expect(listener).toHaveBeenCalledTimes(3);
  });
});
