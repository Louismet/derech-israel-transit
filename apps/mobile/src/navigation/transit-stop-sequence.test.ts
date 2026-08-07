import type { NavigationLeg, NavigationStop } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import {
  transitStopCountLabel,
  transitStopDisplayItems,
  transitStopSequence,
} from './transit-stop-sequence';

describe('transit stop sequence', () => {
  it('counts every planned stop after boarding through the alighting stop', () => {
    const sequence = transitStopSequence(leg(stops(4)));
    expect(sequence?.stopCount).toBe(3);
    expect(sequence?.stops.at(-1)?.name).toBe('תחנה 4');
    expect(transitStopCountLabel(sequence?.stopCount ?? 0)).toBe('3 תחנות עד הירידה');
    expect(transitStopCountLabel(1)).toBe('תחנה אחת עד הירידה');
  });

  it('removes empty and consecutive duplicate calls without inventing a sequence', () => {
    const sequence = transitStopSequence(leg([
      { id: 'a', name: ' תחנה א ' },
      { id: 'a', name: 'תחנה א' },
      { id: 'b', name: '   ' },
      { id: 'c', name: 'תחנה ג', platform: ' 2 ' },
    ]));
    expect(sequence).toEqual({
      stopCount: 1,
      stops: [
        { id: 'a', name: 'תחנה א', platform: undefined },
        { id: 'c', name: 'תחנה ג', platform: '2' },
      ],
    });
  });

  it('collapses long routes while keeping boarding, early stops, the penultimate stop and alighting', () => {
    const sequence = transitStopSequence(leg(stops(9)))!;
    const preview = transitStopDisplayItems(sequence, false);
    expect(preview.map((item) => item.kind === 'stop' ? item.index : `+${item.count}`))
      .toEqual([0, 1, 2, '+4', 7, 8]);
    expect(transitStopDisplayItems(sequence, true)).toHaveLength(9);
  });

  it('fails closed for walking and incomplete transit data', () => {
    expect(transitStopSequence({ ...leg(stops(2)), mode: 'walk' })).toBeUndefined();
    expect(transitStopSequence(leg(stops(1)))).toBeUndefined();
  });
});

function leg(stopCalls: NavigationStop[]): NavigationLeg {
  return {
    id: 'bus',
    mode: 'bus',
    from: 'א',
    to: 'ב',
    departureAt: '2026-08-07T08:00:00.000Z',
    arrivalAt: '2026-08-07T08:20:00.000Z',
    durationMinutes: 20,
    status: 'scheduled_only',
    instruction: 'עלו על קו 18',
    stops: stopCalls,
  };
}

function stops(count: number): NavigationStop[] {
  return Array.from({ length: count }, (_, index) => ({
    id: `stop-${index + 1}`,
    name: `תחנה ${index + 1}`,
  }));
}
