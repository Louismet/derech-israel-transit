import type { Coordinate } from '@derech/contracts';

const EARTH_RADIUS_METERS = 6_371_000;

export function distanceMeters(a: Coordinate, b: Coordinate): number {
  const radians = (degrees: number) => degrees * Math.PI / 180;
  const lat1 = radians(a.latitude);
  const lat2 = radians(b.latitude);
  const deltaLat = radians(b.latitude - a.latitude);
  const deltaLon = radians(b.longitude - a.longitude);
  const h = Math.sin(deltaLat / 2) ** 2
    + Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLon / 2) ** 2;
  return 2 * EARTH_RADIUS_METERS * Math.asin(Math.sqrt(h));
}

export function distanceToPathMeters(point: Coordinate, path?: Coordinate[]): number | undefined {
  if (!path?.length) return undefined;
  if (path.length === 1) return distanceMeters(point, path[0]);
  const latitudeRadians = point.latitude * Math.PI / 180;
  const project = (coordinate: Coordinate) => ({
    x: (coordinate.longitude - point.longitude) * Math.PI / 180
      * EARTH_RADIUS_METERS * Math.cos(latitudeRadians),
    y: (coordinate.latitude - point.latitude) * Math.PI / 180 * EARTH_RADIUS_METERS,
  });
  let closest = Number.POSITIVE_INFINITY;
  for (let index = 1; index < path.length; index += 1) {
    const start = project(path[index - 1]);
    const end = project(path[index]);
    const dx = end.x - start.x;
    const dy = end.y - start.y;
    const lengthSquared = dx * dx + dy * dy;
    const ratio = lengthSquared === 0
      ? 0
      : Math.max(0, Math.min(1, -(start.x * dx + start.y * dy) / lengthSquared));
    const x = start.x + ratio * dx;
    const y = start.y + ratio * dy;
    closest = Math.min(closest, Math.hypot(x, y));
  }
  return closest;
}
