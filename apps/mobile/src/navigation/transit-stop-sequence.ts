import type { NavigationLeg, NavigationStop } from '@derech/contracts';

export interface TransitStopSequence {
  stops: NavigationStop[];
  stopCount: number;
}

export type TransitStopDisplayItem =
  | { kind: 'stop'; stop: NavigationStop; index: number }
  | { kind: 'omitted'; count: number };

export function transitStopSequence(leg: NavigationLeg | undefined): TransitStopSequence | undefined {
  if (!leg || leg.mode === 'walk') return undefined;

  const stops = (leg.stops ?? []).reduce<NavigationStop[]>((result, rawStop) => {
    const name = rawStop.name?.trim();
    if (!name) return result;
    const stop = {
      ...rawStop,
      name,
      platform: rawStop.platform?.trim() || undefined,
    };
    const previous = result.at(-1);
    if (previous && sameStop(previous, stop)) return result;
    result.push(stop);
    return result;
  }, []);

  if (stops.length < 2) return undefined;
  return { stops, stopCount: stops.length - 1 };
}

export function transitStopDisplayItems(
  sequence: TransitStopSequence,
  expanded: boolean,
): TransitStopDisplayItem[] {
  const indexed = sequence.stops.map((stop, index): TransitStopDisplayItem => ({
    kind: 'stop',
    stop,
    index,
  }));
  if (expanded || indexed.length <= 6) return indexed;

  return [
    ...indexed.slice(0, 3),
    { kind: 'omitted', count: indexed.length - 5 },
    ...indexed.slice(-2),
  ];
}

export function transitStopCountLabel(stopCount: number) {
  return stopCount === 1 ? 'תחנה אחת עד הירידה' : `${stopCount} תחנות עד הירידה`;
}

function sameStop(first: NavigationStop, second: NavigationStop) {
  if (first.id && second.id) return first.id === second.id;
  return first.name === second.name && first.platform === second.platform;
}
