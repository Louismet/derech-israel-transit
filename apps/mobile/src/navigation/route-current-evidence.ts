import type { Arrival, EvidenceStatus, Itinerary } from '@derech/contracts';

import { reportCopy } from '../content/he';
import { visibleCommunityEvidence } from '../reporting/community-evidence';
import { visibleOfficialServiceAlerts } from '../service-alerts/presentation';

export type CurrentArrivalMap = Readonly<Record<string, Arrival>>;

export interface RouteCurrentEvidenceSummary {
  transitLegCount: number;
  liveLegCount: number;
  exactEvidenceLegCount: number;
  riskAdvisoryLegCount: number;
  officialAlertLegCount: number;
  exactCancellationLegCount: number;
  officialAlertLabels: string[];
  communityLegCount: number;
  communityLabels: string[];
  communityTone?: 'awaiting' | 'supported' | 'disputed';
  overallStatus: EvidenceStatus;
}

export function routeCurrentEvidenceSummary(
  itinerary: Itinerary,
  currentArrivals: CurrentArrivalMap,
  now = new Date(),
): RouteCurrentEvidenceSummary {
  const transitLegs = itinerary.legs.filter((leg) => leg.mode !== 'walk');
  const arrivals = transitLegs
    .map((leg) => leg.journeyPointId ? currentArrivals[leg.journeyPointId] : undefined);
  const statuses = transitLegs.map((leg, index) => arrivals[index]?.status ?? leg.status);
  const noticesByLeg = arrivals.map((arrival) => (
    visibleCommunityEvidence(arrival?.communityEvidence, now)
  ));
  const officialAlertsByLeg = arrivals.map((arrival) => (
    visibleOfficialServiceAlerts(arrival?.officialServiceAlerts, now)
  ));
  const officialAlerts = officialAlertsByLeg.flat();
  const notices = noticesByLeg.flat();
  const communityTone = notices.some((notice) => notice.agreementStatus === 'disputed')
    ? 'disputed'
    : notices.some((notice) => notice.agreementStatus === 'supported')
      ? 'supported'
      : notices.length
        ? 'awaiting'
        : undefined;
  const liveLegCount = statuses.filter((status) => status === 'live').length;

  return {
    transitLegCount: transitLegs.length,
    liveLegCount,
    exactEvidenceLegCount: arrivals.filter(Boolean).length,
    riskAdvisoryLegCount: arrivals.filter((arrival) => arrival?.riskAdvisory).length,
    officialAlertLegCount: officialAlertsByLeg.filter((items) => items.length > 0).length,
    exactCancellationLegCount: officialAlertsByLeg.filter((items) => (
      items.some((notice) => notice.exactTripCancellation)
    )).length,
    officialAlertLabels: [...new Set(officialAlerts.map((notice) => notice.title))].slice(0, 2),
    communityLegCount: noticesByLeg.filter((items) => items.length > 0).length,
    communityLabels: [...new Set(notices.map((notice) => reportCopy[notice.type].label))].slice(0, 3),
    communityTone,
    overallStatus: overallStatus(statuses, liveLegCount),
  };
}

function overallStatus(statuses: EvidenceStatus[], liveLegCount: number): EvidenceStatus {
  if (statuses.length > 0 && liveLegCount === statuses.length) return 'live';
  if (statuses.length > 0 && statuses.every((status) => status === 'confirmed')) {
    return 'confirmed';
  }
  if (statuses.length > 0 && statuses.every((status) => status === 'data_unavailable')) {
    return 'data_unavailable';
  }
  return 'scheduled_only';
}
