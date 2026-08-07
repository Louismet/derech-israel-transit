import type { Coordinate } from '@derech/contracts';

export interface TransitMapMarker {
  id: string;
  coordinate: Coordinate;
  title: string;
  description?: string;
  color?: string;
}

export interface TransitMapProps {
  origin?: Coordinate;
  destination?: Coordinate;
  passenger?: Coordinate;
  geometry?: Coordinate[];
  routeColor?: string;
  height?: number;
  overlayTitle?: string;
  overlayDetail?: string;
  markers?: TransitMapMarker[];
  accessibilityLabel?: string;
}
