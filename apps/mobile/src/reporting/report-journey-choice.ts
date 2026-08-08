import type { Arrival } from '@derech/contracts';

export function reportJourneyChoiceCopy(
  arrival: Pick<Arrival, 'destination' | 'line'>,
  selected: boolean,
) {
  const journeyLabel = `קו ${arrival.line} אל ${arrival.destination}`;
  return selected
    ? {
        accessibilityLabel: `נבחרה נסיעה ב${journeyLabel}`,
        visibleLabel: `נבחרה: ${journeyLabel}`,
      }
    : {
        accessibilityLabel: `בחירת נסיעה ב${journeyLabel}`,
        visibleLabel: `בחירת ${journeyLabel}`,
      };
}
