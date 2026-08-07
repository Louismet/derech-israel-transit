import { describe, expect, it } from 'vitest';

import {
  fixtureIssuePatternsFor,
  fixtureNationalIssuePatterns,
  fixtureNearby,
  fixtureOperatorReliability,
  fixturePlan,
  fixturePlanFor,
  fixtureReliabilityFor,
  fixtureRouteSearch,
  fixtureStopSearch,
} from './fixtures';

describe('fixture navigation planning', () => {
  it('shifts every itinerary and leg to the requested departure without changing durations', () => {
    const requested = '2026-08-09T05:00:00.000Z';
    const shifted = fixturePlanFor(requested);
    expect(shifted.itineraries[0].departureAt).toBe(requested);
    expect(shifted.itineraries[0].arrivalAt).toBe('2026-08-09T05:31:00.000Z');
    expect(shifted.itineraries[0].legs[0].departureAt).toBe(requested);
    expect(shifted.itineraries[0].legs[2].arrivalAt).toBe('2026-08-09T05:31:00.000Z');
    expect(shifted.itineraries[0].minimumTransferSlackMinutes).toBe(3);
    expect(shifted.itineraries[0].legs[0].steps).toHaveLength(3);
    expect(shifted.itineraries[0].legs[0].steps?.map((step) => step.distanceMeters))
      .toEqual([140, 210, 80]);
    expect(shifted.itineraries[0].legs[1].stops?.map((stop) => stop.name))
      .toEqual(['יהודית', 'קרליבך', 'אלנבי', 'אליפלט']);
    expect(shifted.itineraries[0].durationMinutes).toBe(fixturePlan.itineraries[0].durationMinutes);
  });

  it('returns the original fixture when no valid departure is requested', () => {
    expect(fixturePlanFor().itineraries).toHaveLength(4);
    expect(fixturePlanFor('not-a-date').itineraries).toHaveLength(4);
  });

  it('keeps every arrival at or before the requested arrival-by time', () => {
    const requested = '2026-08-09T06:00:00.000Z';
    const shifted = fixturePlanFor(requested, 'recommended', false, true);

    expect(Math.max(...shifted.itineraries.map((item) => new Date(item.arrivalAt).getTime())))
      .toBe(new Date(requested).getTime());
    expect(shifted.itineraries.every((item) => item.arrivalAt <= requested)).toBe(true);
  });

  it('puts the selected route quality first without deleting alternatives', () => {
    const leastWalking = fixturePlanFor(undefined, 'least_walking');
    const accessible = fixturePlanFor(undefined, 'accessible');

    expect(leastWalking.itineraries).toHaveLength(4);
    expect(leastWalking.itineraries[0].highlights).toContain('least_walking');
    expect(accessible.itineraries[0].highlights).toContain('accessible');
    expect(new Set(accessible.itineraries.map((item) => item.id)).size).toBe(5);
  });

  it('keeps reliability and passenger patterns scoped to the selected route', () => {
    const measured = fixtureReliabilityFor('route-480');
    const learning = fixtureReliabilityFor('route-66');
    expect(measured.lineLabel).toBe('480');
    expect(measured.delayDistribution?.buckets).toHaveLength(6);
    expect(measured.delayDistribution?.buckets.reduce(
      (total, bucket) => total + bucket.count,
      0,
    )).toBe(measured.delayDistribution?.sampleSize);
    expect(measured.delayDistribution?.definition).toContain('לא תקן רשמי');
    expect(measured.byWeekday).toHaveLength(7);
    expect(measured.byWeekday?.reduce(
      (total, weekday) => total + weekday.sampleSize,
      0,
    )).toBe(measured.sampleSize);
    expect(measured.byWeekday?.every(
      (weekday) => weekday.measurementStatus === 'eligible',
    )).toBe(true);
    expect(measured.availableDirections).toHaveLength(2);
    const directionZero = fixtureReliabilityFor('route-480', 0);
    const directionOne = fixtureReliabilityFor('route-480', 1);
    expect(directionZero).toMatchObject({
      selectedDirectionId: 0,
      selectedDirectionLabel: 'ירושלים — התחנה המרכזית',
      sampleSize: 632,
    });
    expect(directionOne).toMatchObject({
      selectedDirectionId: 1,
      selectedDirectionLabel: 'תל אביב — מסוף ארלוזורוב',
      sampleSize: 616,
    });
    expect(directionZero.metrics[0].value).not.toBe(directionOne.metrics[0].value);
    expect(directionZero.byWeekday?.reduce(
      (total, weekday) => total + weekday.sampleSize,
      0,
    )).toBe(directionZero.sampleSize);
    expect(directionOne.byWeekday?.reduce(
      (total, weekday) => total + weekday.sampleSize,
      0,
    )).toBe(directionOne.sampleSize);
    expect(directionZero.delayDistribution?.buckets.reduce(
      (total, bucket) => total + bucket.count,
      0,
    )).toBe(directionZero.delayDistribution?.sampleSize);
    expect(learning).toMatchObject({
      lineId: 'route-66',
      lineLabel: '66',
      sampleSize: 0,
      measurementStatus: 'learning',
    });
    expect(learning.delayDistribution).toMatchObject({
      sampleSize: 0,
      measurementStatus: 'learning',
    });
    expect(learning.byWeekday).toEqual([]);
    expect(fixtureIssuePatternsFor('route-66').patterns).toEqual([]);
    expect(fixtureIssuePatternsFor('route-480').patterns.length).toBeGreaterThan(0);
    const outboundIssues = fixtureIssuePatternsFor('route-480', 0);
    const inboundIssues = fixtureIssuePatternsFor('route-480', 1);
    expect(outboundIssues.directionId).toBe(0);
    expect(outboundIssues.patterns).toHaveLength(1);
    expect(outboundIssues.patterns[0]).toMatchObject({
      directionId: 0,
      directionLabel: 'ירושלים — התחנה המרכזית',
      scheduledStopCalls: 140,
      participatingStopCalls: 35,
      participationCoveragePercent: 25,
      corroboratedIncidentPercentOfParticipatingCalls: 14.3,
      rateMeasurementStatus: 'eligible',
      scheduledStopCallsSource: 'versioned_gtfs_archive',
      scheduleHistoryCoveredDays: 28,
      scheduleHistoryTotalDays: 28,
      scheduleHistoryCoveragePercent: 100,
      scheduleHistoryVersionCount: 2,
    });
    expect(inboundIssues.directionId).toBe(1);
    expect(inboundIssues.patterns).toHaveLength(1);
    expect(inboundIssues.patterns[0]).toMatchObject({
      directionId: 1,
      directionLabel: 'תל אביב — מסוף ארלוזורוב',
      scheduledStopCalls: 112,
      participatingStopCalls: 12,
      participationCoveragePercent: 10.7,
      corroboratedIncidentPercentOfParticipatingCalls: null,
      rateMeasurementStatus: 'learning',
      scheduledStopCallsSource: 'current_gtfs_reconstruction',
      scheduleHistoryCoveredDays: 20,
      scheduleHistoryTotalDays: 28,
      scheduleHistoryCoveragePercent: 71.4,
      scheduleHistoryVersionCount: 2,
    });
  });

  it('searches the national route catalogue by line, operator, and destination terms', () => {
    expect(fixtureRouteSearch('480 אגד').results.map((route) => route.routeId))
      .toEqual(['route-480']);
    expect(fixtureRouteSearch('נהריה').results.map((route) => route.routeId))
      .toEqual(['route-rail-haifa']);
    expect(fixtureRouteSearch('קו שלא קיים').results).toEqual([]);
    expect(fixtureRouteSearch('  480   אגד ').query).toBe('480 אגד');
  });

  it('searches public stops without leaking nearby distance or arrivals', () => {
    const rail = fixtureStopSearch('  סבידור   מרכז ');
    expect(rail.query).toBe('סבידור מרכז');
    expect(rail.results.map((point) => point.id)).toEqual(['station-savidor-center']);
    expect(rail.results[0].modes).toEqual(['rail']);
    expect(rail.results[0]).not.toHaveProperty('distanceMeters');
    expect(rail.results[0]).not.toHaveProperty('arrivals');
    expect(fixtureStopSearch('יהודית').results[0].modes).toEqual(['light_rail']);
    expect(fixtureStopSearch('תחנה שלא קיימת').results).toEqual([]);
  });

  it('keeps national area patterns separate and privacy-aggregated', () => {
    expect(fixtureNationalIssuePatterns.routeId).toBeNull();
    expect(fixtureNationalIssuePatterns.areas).toHaveLength(2);
    expect(fixtureNationalIssuePatterns.areas[0]).toMatchObject({
      measurementStatus: 'eligible',
      stopCount: 3,
      routeCount: 2,
    });
    expect(fixtureNationalIssuePatterns.areas[0].stopNames.length).toBeLessThanOrEqual(3);
    expect(fixtureNationalIssuePatterns.areas[0].routeLabels.length).toBeLessThanOrEqual(3);
    expect(fixtureNationalIssuePatterns.areas[0].operatorNames.length).toBeLessThanOrEqual(3);
  });

  it('keeps operator metrics separate by transport mode with evidence receipts', () => {
    expect(fixtureOperatorReliability.operators.map((item) => item.mode))
      .toEqual(['bus', 'rail', 'light_rail']);
    expect(fixtureOperatorReliability.operators[0]).toMatchObject({
      measurementStatus: 'eligible',
      sampleSize: 1248,
      coveragePercent: 96.4,
      unknownCount: 45,
    });
    expect(fixtureOperatorReliability.operators[2].measurementStatus).toBe('learning');
  });

  it('keeps prediction warnings auditable without publishing a probability', () => {
    const advisory = fixtureNearby
      .flatMap((point) => point.arrivals)
      .find((arrival) => arrival.riskAdvisory)
      ?.riskAdvisory;

    expect(advisory).toMatchObject({
      status: 'higher_risk',
      exactEvidenceCount: 12,
      routeEvidenceCount: 286,
      modelVersion: '1.0.0',
    });
    expect(advisory?.message).toContain('אינה הודעת ביטול');
    expect(advisory).not.toHaveProperty('probability');
  });
});
