import { describe, expect, it } from 'vitest';

import { resultsParams, swappedResultsParams } from './results-link';

const target = {
  origin: { label: 'המיקום שלי', coordinate: { latitude: 32.07, longitude: 34.78 } },
  destination: { label: 'יפו העתיקה', coordinate: { latitude: 32.0542, longitude: 34.7519 } },
};

describe('resultsParams', () => {
  it('serialises both endpoints as strings', () => {
    expect(resultsParams(target)).toMatchObject({
      originLat: '32.07',
      originLon: '34.78',
      originLabel: 'המיקום שלי',
      destinationLat: '32.0542',
      destinationLon: '34.7519',
      destinationLabel: 'יפו העתיקה',
    });
  });

  it('defaults the optional planning flags', () => {
    expect(resultsParams(target)).toMatchObject({
      departureAt: undefined,
      arriveBy: 'false',
      accessible: 'false',
      preference: 'recommended',
    });
  });

  it('keeps an explicit arrival deadline', () => {
    const params = resultsParams({
      ...target,
      departureAt: '2026-08-15T06:00:00.000Z',
      arriveBy: true,
      accessible: true,
      preference: 'accessible',
    });
    expect(params).toMatchObject({
      departureAt: '2026-08-15T06:00:00.000Z',
      arriveBy: 'true',
      accessible: 'true',
      preference: 'accessible',
    });
  });
});

describe('swappedResultsParams', () => {
  it('exchanges the endpoints and keeps the rest of the request', () => {
    const swapped = swappedResultsParams(resultsParams({ ...target, arriveBy: true, preference: 'fewest_transfers' }));
    expect(swapped).toMatchObject({
      originLat: '32.0542',
      originLon: '34.7519',
      originLabel: 'יפו העתיקה',
      destinationLat: '32.07',
      destinationLon: '34.78',
      destinationLabel: 'המיקום שלי',
      arriveBy: 'true',
      preference: 'fewest_transfers',
    });
  });

  it('is its own inverse', () => {
    const params = resultsParams(target);
    expect(swappedResultsParams(swappedResultsParams(params))).toEqual(params);
  });
});
