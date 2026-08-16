import type { Coordinate, ItineraryPreference } from '@derech/contracts';

interface ResultsEndpoint {
  label: string;
  coordinate: Coordinate;
}

export interface ResultsTarget {
  origin: ResultsEndpoint;
  destination: ResultsEndpoint;
  departureAt?: string;
  arriveBy?: boolean;
  accessible?: boolean;
  preference?: ItineraryPreference;
}

export type ResultsParams = ReturnType<typeof resultsParams>;

export function resultsParams(target: ResultsTarget) {
  return {
    originLat: String(target.origin.coordinate.latitude),
    originLon: String(target.origin.coordinate.longitude),
    destinationLat: String(target.destination.coordinate.latitude),
    destinationLon: String(target.destination.coordinate.longitude),
    originLabel: target.origin.label,
    destinationLabel: target.destination.label,
    departureAt: target.departureAt,
    arriveBy: String(target.arriveBy ?? false),
    accessible: String(target.accessible ?? false),
    preference: target.preference ?? 'recommended',
  };
}

type ResultsEndpointParams = Partial<Pick<
  ResultsParams,
  'originLat' | 'originLon' | 'originLabel' | 'destinationLat' | 'destinationLon' | 'destinationLabel'
>>;

/** Swaps the two endpoints while keeping the requested time and preferences. */
export function swappedResultsParams<T extends ResultsEndpointParams>(params: T) {
  return {
    ...params,
    originLat: params.destinationLat,
    originLon: params.destinationLon,
    originLabel: params.destinationLabel,
    destinationLat: params.originLat,
    destinationLon: params.originLon,
    destinationLabel: params.originLabel,
  };
}
