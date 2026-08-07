import { describe, expect, it } from 'vitest';

import {
  includeExactReportChoice,
  resolveReportChoice,
} from './report-choice-selection';

const choices = [
  { arrival: { id: 'arrival-a', journeyPointId: 'journey-a' } },
  { arrival: { id: 'arrival-b', journeyPointId: 'journey-b' } },
  { arrival: { id: 'arrival-c', journeyPointId: 'journey-c' } },
];

describe('resolveReportChoice', () => {
  it('adds an exact active journey that has already left nearby departures', () => {
    const exactChoice = { arrival: { id: 'arrival-past', journeyPointId: 'journey-past' } };

    expect(includeExactReportChoice(choices, exactChoice)).toEqual([
      exactChoice,
      ...choices,
    ]);
  });

  it('does not duplicate an exact journey that is still in nearby departures', () => {
    const exactChoice = { arrival: { id: 'fresh-b', journeyPointId: 'journey-b' } };

    expect(includeExactReportChoice(choices, exactChoice)).toBe(choices);
  });

  it('pins and selects the exact active-journey target', () => {
    const result = resolveReportChoice(choices, { requestedJourneyPointId: 'journey-c' });

    expect(result.selected?.arrival.id).toBe('arrival-c');
    expect(result.displayedChoices[0].arrival.id).toBe('arrival-c');
  });

  it('does not silently select a different nearby journey when the target is absent', () => {
    const result = resolveReportChoice(choices, { requestedJourneyPointId: 'journey-missing' });

    expect(result.requestedChoice).toBeUndefined();
    expect(result.selected).toBeUndefined();
  });

  it('allows a passenger to explicitly choose another nearby journey', () => {
    const result = resolveReportChoice(choices, {
      requestedJourneyPointId: 'journey-missing',
      explicitArrivalId: 'arrival-b',
    });

    expect(result.selected?.arrival.id).toBe('arrival-b');
    expect(result.explicitChoice?.arrival.id).toBe('arrival-b');
    expect(result.displayedChoices[0].arrival.id).toBe('arrival-b');
  });

  it('keeps the ordinary nearby flow convenient when no target was requested', () => {
    const result = resolveReportChoice(choices, {});

    expect(result.selected?.arrival.id).toBe('arrival-a');
  });
});
