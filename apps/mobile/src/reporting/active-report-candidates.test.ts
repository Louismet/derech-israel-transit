import type { ActivePassengerReport } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  activeReportIsFresh,
  activeReportsByJourney,
  boundedJourneyPointIds,
  MAXIMUM_ACTIVE_REPORT_JOURNEYS,
  prioritizedActiveReports,
} from './active-report-candidates';

const NOW = new Date('2026-08-07T12:00:00.000Z');

function report(
  id: string,
  journeyPointId: string,
  expiresAt = '2026-08-07T12:20:00.000Z',
): ActivePassengerReport {
  return {
    id,
    journeyPointId,
    type: 'completely_full',
    occurredAt: '2026-08-07T11:58:00.000Z',
    expiresAt,
    independentConfirmations: 0,
    agreementStatus: 'awaiting',
  };
}

describe('active report candidates', () => {
  it('treats an invalid or boundary expiry as no longer actionable', () => {
    expect(activeReportIsFresh(report('fresh', 'jp-a'), NOW)).toBe(true);
    expect(activeReportIsFresh(report('boundary', 'jp-a', NOW.toISOString()), NOW)).toBe(false);
    expect(activeReportIsFresh(report('invalid', 'jp-a', 'invalid'), NOW)).toBe(false);
  });

  it('deduplicates, validates, sorts and bounds journey IDs before one batch request', () => {
    const values = Array.from(
      { length: MAXIMUM_ACTIVE_REPORT_JOURNEYS + 4 },
      (_, index) => `journey-${String(index).padStart(2, '0')}`,
    );
    const bounded = boundedJourneyPointIds(['x', values[3], ...values, values[3]]);

    expect(bounded).toHaveLength(MAXIMUM_ACTIVE_REPORT_JOURNEYS);
    expect(bounded[0]).toBe('journey-00');
    expect(new Set(bounded).size).toBe(bounded.length);
    expect(bounded).not.toContain('x');
  });

  it('keeps one fresh personalized candidate per journey and fails closed on bad expiry', () => {
    const first = report('newest', 'jp-a');
    const indexed = activeReportsByJourney([
      first,
      report('older', 'jp-a'),
      report('expired', 'jp-b', '2026-08-07T12:00:00.000Z'),
      report('invalid', 'jp-c', 'not-a-date'),
    ], NOW);

    expect([...indexed.entries()]).toEqual([['jp-a', first]]);
  });

  it('puts a directly selected fresh report first without restoring expired reports', () => {
    const first = report('first', 'jp-a');
    const focused = report('focused', 'jp-b');
    const ordered = prioritizedActiveReports([
      first,
      focused,
      report('expired', 'jp-c', '2026-08-07T11:59:59.000Z'),
    ], 'focused', NOW);

    expect(ordered.map((item) => item.id)).toEqual(['focused', 'first']);
  });
});
