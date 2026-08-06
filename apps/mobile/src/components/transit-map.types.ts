import type { Coordinate } from '@derech/contracts';

export interface TransitMapProps {
  origin?: Coordinate;
  destination?: Coordinate;
  passenger?: Coordinate;
  geometry?: Coordinate[];
  routeColor?: string;
  height?: number;
  overlayTitle?: string;
  overlayDetail?: string;
}
