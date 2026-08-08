import type {
  ActivePassengerReport,
  Coordinate,
  ContributorReputation,
  DeviceIntegrityChallengeRequest,
  DeviceIntegrityChallengeResponse,
  IosAppAttestRegistration,
  IosAppAttestRegistrationResponse,
  IssuePatternSummary,
  JourneyPointDetail,
  JourneyPointBatchResponse,
  JourneyAlertReceipt,
  JourneyAlertSubmission,
  NearbyPoint,
  NavigationPlanRequest,
  NavigationPlanResponse,
  OperatorReliabilitySummary,
  PlaceSearchResponse,
  ReliabilitySummary,
  ReportReceipt,
  ReportConfirmationReceipt,
  ReportConfirmationSubmission,
  ReportSubmission,
  RouteSearchResponse,
  ServiceAlertsResponse,
  SourceCapability,
  StopDeparturesResponse,
  StopSearchResponse,
  TransitDirectionId,
} from '@derech/contracts';
import { fetch } from 'expo/fetch';

import {
  fixtureIssuePatternsFor,
  fixtureJourneyPointFor,
  fixtureNationalIssuePatterns,
  fixtureNearby,
  fixtureOperatorReliability,
  fixturePlanFor,
  fixturePlaces,
  fixtureReliabilityFor,
  fixtureRouteSearch,
  fixtureServiceAlerts,
  fixtureSourceCapabilities,
  fixtureStopDeparturesFor,
  fixtureStopSearch,
} from '@/data/fixtures';
import { getReportActorToken } from '@/privacy/report-actor';
import { boundedJourneyPointIds } from '@/reporting/active-report-candidates';
import {
  reportConfirmationBodyHash,
  reportSubmissionBodyHash,
} from '@/security/attestation-hash';
import { createDeviceIntegrityProof } from '@/security/device-integrity';

import { localizedHttpErrorMessage } from './error-copy';
import {
  configuredApiUrl,
  DATA_ENVIRONMENT_HEADER,
  runtimeDataEnvironment,
} from './data-environment';

const API_URL = configuredApiUrl;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  if (!API_URL) throw new ApiError('מצב הדגמה', 0, 'FIXTURE_MODE');
  try {
    const response = await fetch(`${API_URL}${path}`, init);
    runtimeDataEnvironment.observeResponseHeader(
      response.headers.get(DATA_ENVIRONMENT_HEADER),
    );
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => ({}));
      throw new ApiError(localizedHttpErrorMessage(response.status, body), response.status, 'HTTP_ERROR');
    }
    return await response.json() as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError('אין כרגע חיבור לשירות', 0, 'NETWORK_ERROR');
  }
}

async function integrityChallenge(
  body: DeviceIntegrityChallengeRequest,
  actorToken: string,
): Promise<DeviceIntegrityChallengeResponse> {
  return request<DeviceIntegrityChallengeResponse>('/v1/integrity/challenges', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Report-Actor': actorToken },
    body: JSON.stringify(body),
  });
}

async function registerIosIntegrityKey(
  body: IosAppAttestRegistration,
  actorToken: string,
): Promise<IosAppAttestRegistrationResponse> {
  return request<IosAppAttestRegistrationResponse>('/v1/integrity/ios/registrations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Report-Actor': actorToken },
    body: JSON.stringify(body),
  });
}

function fixtureActiveReportCandidate(
  journeyPointId: string,
  now: number,
  fallback: boolean,
): ActivePassengerReport | undefined {
  const notice = fixtureJourneyPointFor(journeyPointId)?.arrival.communityEvidence
    ?.find((candidate) => Date.parse(candidate.expiresAt) > now);
  if (notice) {
    return {
      id: `fixture-community-${journeyPointId}-${notice.type}`,
      journeyPointId,
      type: notice.type,
      occurredAt: notice.occurredAt,
      expiresAt: notice.expiresAt,
      independentConfirmations: Math.max(0, notice.supporterCount - 1),
      agreementStatus: notice.agreementStatus,
    };
  }
  if (!fallback) return undefined;
  return {
    id: `fixture-community-${journeyPointId}-completely_full`,
    journeyPointId,
    type: 'completely_full',
    occurredAt: new Date(now - 2 * 60_000).toISOString(),
    expiresAt: new Date(now + 20 * 60_000).toISOString(),
    independentConfirmations: 1,
    agreementStatus: 'awaiting',
  };
}

export const api = {
  get fixtureMode() {
    return runtimeDataEnvironment.fixtureMode;
  },

  get localFixtureMode() {
    return runtimeDataEnvironment.usesLocalFixtures;
  },

  get hasConfiguredServer() {
    return runtimeDataEnvironment.hasConfiguredServer;
  },

  get dataEnvironment() {
    return runtimeDataEnvironment.getSnapshot();
  },

  async verifyDataEnvironment(signal?: AbortSignal): Promise<void> {
    if (!API_URL) return;
    await request<unknown>('/v1/health', {
      cache: 'no-store',
      signal,
    });
  },

  async nearby(coordinate: Coordinate, signal?: AbortSignal): Promise<NearbyPoint[]> {
    if (!API_URL) return fixtureNearby;
    const params = new URLSearchParams({
      latitude: String(coordinate.latitude),
      longitude: String(coordinate.longitude),
      radius_meters: '1200',
    });
    return request<NearbyPoint[]>(`/v1/nearby?${params}`, { signal });
  },

  async stopDepartures(
    pointId: string,
    signal?: AbortSignal,
  ): Promise<StopDeparturesResponse> {
    if (!API_URL) {
      const detail = fixtureStopDeparturesFor(pointId);
      if (detail) return detail;
      throw new ApiError('התחנה לא נמצאה', 404, 'NOT_FOUND');
    }
    return request<StopDeparturesResponse>(
      `/v1/stops/${encodeURIComponent(pointId)}`,
      { signal },
    );
  },

  async searchStops(query: string, signal?: AbortSignal): Promise<StopSearchResponse> {
    const normalized = query.trim().replace(/\s+/g, ' ');
    if (!API_URL) return fixtureStopSearch(normalized);
    const params = new URLSearchParams({ q: normalized, limit: '20' });
    return request<StopSearchResponse>(`/v1/stops/search?${params}`, { signal });
  },

  async journeyPoint(
    journeyPointId: string,
    signal?: AbortSignal,
  ): Promise<JourneyPointDetail> {
    if (!API_URL) {
      const detail = fixtureJourneyPointFor(journeyPointId);
      if (detail) return detail;
      throw new ApiError('הנסיעה המתוזמנת לא נמצאה', 404, 'NOT_FOUND');
    }
    return request<JourneyPointDetail>(
      `/v1/journey-points/${encodeURIComponent(journeyPointId)}`,
      { signal },
    );
  },

  async journeyPoints(
    journeyPointIds: string[],
    signal?: AbortSignal,
  ): Promise<JourneyPointBatchResponse> {
    if (!API_URL) {
      const journeys = journeyPointIds
        .map((journeyPointId) => fixtureJourneyPointFor(journeyPointId))
        .filter((detail): detail is JourneyPointDetail => Boolean(detail));
      const found = new Set(journeys.map((detail) => detail.arrival.journeyPointId));
      return {
        journeys,
        missingJourneyPointIds: journeyPointIds.filter((value) => !found.has(value)),
        generatedAt: new Date().toISOString(),
      };
    }
    return request<JourneyPointBatchResponse>('/v1/journey-points/current', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ journeyPointIds }),
      signal,
    });
  },

  async plan(body: NavigationPlanRequest, signal?: AbortSignal): Promise<NavigationPlanResponse> {
    if (!API_URL) return fixturePlanFor(body.departureAt, body.preference, body.accessible, body.arriveBy);
    return request<NavigationPlanResponse>('/v1/navigation/plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
  },

  async searchPlaces(query: string, signal?: AbortSignal): Promise<PlaceSearchResponse> {
    const normalized = query.trim().replace(/\s+/g, ' ');
    if (!API_URL) {
      const terms = normalized.split(' ').filter(Boolean);
      return {
        query: normalized,
        results: fixturePlaces.filter((place) => {
          const searchable = `${place.label} ${place.address}`;
          return terms.every((term) => searchable.includes(term));
        }),
        attribution: 'נתוני הדגמה',
        generatedAt: new Date().toISOString(),
      };
    }
    const actorToken = await getReportActorToken();
    const params = new URLSearchParams({ q: normalized });
    return request<PlaceSearchResponse>(`/v1/places/search?${params}`, {
      headers: { 'X-Report-Actor': actorToken },
      signal,
    });
  },

  async searchRoutes(query: string, signal?: AbortSignal): Promise<RouteSearchResponse> {
    const normalized = query.trim().replace(/\s+/g, ' ');
    if (!API_URL) return fixtureRouteSearch(normalized);
    const params = new URLSearchParams({ q: normalized, limit: '20' });
    return request<RouteSearchResponse>(`/v1/routes/search?${params}`, { signal });
  },

  async reliability(
    lineId: string,
    directionId?: TransitDirectionId,
    signal?: AbortSignal,
  ): Promise<ReliabilitySummary> {
    if (!API_URL) return fixtureReliabilityFor(lineId, directionId);
    const params = new URLSearchParams();
    if (directionId !== undefined) params.set('directionId', String(directionId));
    const serializedParams = params.toString();
    const query = serializedParams ? `?${serializedParams}` : '';
    return request<ReliabilitySummary>(
      `/v1/reliability/${encodeURIComponent(lineId)}${query}`,
      { signal },
    );
  },

  async operatorReliability(signal?: AbortSignal): Promise<OperatorReliabilitySummary> {
    if (!API_URL) return fixtureOperatorReliability;
    return request<OperatorReliabilitySummary>('/v1/accountability/operators?limit=100', {
      signal,
    });
  },

  async sourceCapabilities(signal?: AbortSignal): Promise<SourceCapability[]> {
    if (!API_URL) return fixtureSourceCapabilities;
    return request<SourceCapability[]>('/v1/meta/capabilities', { signal });
  },

  async serviceAlerts(signal?: AbortSignal): Promise<ServiceAlertsResponse> {
    if (!API_URL) return fixtureServiceAlerts;
    return request<ServiceAlertsResponse>('/v1/service-alerts?limit=100', {
      cache: 'no-store',
      signal,
    });
  },

  async contributorReputation(signal?: AbortSignal): Promise<ContributorReputation> {
    if (!API_URL) {
      return {
        activeContributions: 0,
        verifiedEvents: 0,
        correctEvents: 0,
        incorrectEvents: 0,
        verifiedAccuracyPercent: null,
        status: 'learning',
        statusLabel: 'היסטוריה בבנייה',
        historyEligible: false,
        historyMinimumEvents: 20,
        canStrengthenReports: false,
        measurementNote: 'נתוני ההדגמה אינם יוצרים מוניטין אמיתי.',
      };
    }
    const actorToken = await getReportActorToken();
    return request<ContributorReputation>('/v1/contributors/me/reputation', {
      cache: 'no-store',
      headers: { 'X-Report-Actor': actorToken },
      signal,
    });
  },

  async issuePatterns(
    routeId: string,
    directionId?: TransitDirectionId,
    signal?: AbortSignal,
  ): Promise<IssuePatternSummary> {
    if (!API_URL) return fixtureIssuePatternsFor(routeId, directionId);
    const params = new URLSearchParams({ routeId });
    if (directionId !== undefined) params.set('directionId', String(directionId));
    return request<IssuePatternSummary>(`/v1/accountability/issues?${params}`, { signal });
  },

  async nationalIssuePatterns(signal?: AbortSignal): Promise<IssuePatternSummary> {
    if (!API_URL) return fixtureNationalIssuePatterns;
    const params = new URLSearchParams({ days: '28', limit: '50' });
    return request<IssuePatternSummary>(`/v1/accountability/issues?${params}`, { signal });
  },

  async createJourneyAlert(body: JourneyAlertSubmission): Promise<JourneyAlertReceipt> {
    const actorToken = await getReportActorToken();
    return request<JourneyAlertReceipt>('/v1/alerts/journeys', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Report-Actor': actorToken },
      body: JSON.stringify(body),
    });
  },

  async submitReport(body: ReportSubmission): Promise<ReportReceipt> {
    if (!API_URL) {
      const accepted = body.horizontalAccuracyMeters <= 100;
      return {
        id: `fixture-${Date.now()}`,
        accepted,
        strength: accepted ? 'eligible' : 'rejected',
        message: accepted
          ? 'הדיווח נקלט ויתחזק אם נוסעים נוספים יאשרו אותו'
          : 'אפשר לדווח רק עם מיקום מדויק ליד התחנה',
        expiresAt: accepted ? new Date(Date.now() + 30 * 60_000).toISOString() : undefined,
      };
    }
    let actorToken: string;
    try {
      actorToken = await getReportActorToken();
    } catch {
      throw new ApiError('לא ניתן לאבטח את מזהה הדיווח במכשיר', 0, 'ACTOR_STORAGE_ERROR');
    }
    const bodyHash = await reportSubmissionBodyHash(body);
    const integrityProof = await createDeviceIntegrityProof(
      'report.submit',
      bodyHash,
      (challenge) => integrityChallenge(challenge, actorToken),
      (registration) => registerIosIntegrityKey(registration, actorToken),
    );
    return request<ReportReceipt>('/v1/reports', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Report-Actor': actorToken },
      body: JSON.stringify(integrityProof ? { ...body, integrityProof } : body),
    });
  },

  async activeReports(journeyPointId: string, signal?: AbortSignal): Promise<ActivePassengerReport[]> {
    if (!API_URL) {
      const now = Date.now();
      const candidate = fixtureActiveReportCandidate(journeyPointId, now, true);
      return candidate ? [candidate] : [];
    }
    const actorToken = await getReportActorToken();
    const params = new URLSearchParams({ journeyPointId });
    return request<ActivePassengerReport[]>(`/v1/reports/active?${params}`, {
      cache: 'no-store',
      headers: { 'X-Report-Actor': actorToken },
      signal,
    });
  },

  async activeReportCandidates(
    journeyPointIds: string[],
    signal?: AbortSignal,
  ): Promise<ActivePassengerReport[]> {
    const boundedIds = boundedJourneyPointIds(journeyPointIds);
    if (!boundedIds.length) return [];
    if (!API_URL) {
      const now = Date.now();
      return boundedIds.flatMap((journeyPointId) => {
        const candidate = fixtureActiveReportCandidate(journeyPointId, now, false);
        return candidate ? [candidate] : [];
      });
    }
    const actorToken = await getReportActorToken();
    return request<ActivePassengerReport[]>('/v1/reports/active/current', {
      method: 'POST',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-Report-Actor': actorToken },
      body: JSON.stringify({ journeyPointIds: boundedIds }),
      signal,
    });
  },

  async confirmReport(
    reportId: string,
    body: ReportConfirmationSubmission,
  ): Promise<ReportConfirmationReceipt> {
    if (!API_URL) {
      return {
        id: `fixture-confirmation-${Date.now()}`,
        accepted: true,
        message: body.agrees ? 'האישור נשמר כראיה עצמאית נוספת' : 'המידע הסותר נשמר לבדיקה',
        independentConfirmations: body.agrees ? 2 : 1,
        reportStrength: 'eligible',
      };
    }
    const actorToken = await getReportActorToken();
    const bodyHash = await reportConfirmationBodyHash(reportId, body);
    const integrityProof = await createDeviceIntegrityProof(
      'report.confirm',
      bodyHash,
      (challenge) => integrityChallenge(challenge, actorToken),
      (registration) => registerIosIntegrityKey(registration, actorToken),
    );
    return request<ReportConfirmationReceipt>(
      `/v1/reports/${encodeURIComponent(reportId)}/confirmations`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Report-Actor': actorToken },
        body: JSON.stringify(integrityProof ? { ...body, integrityProof } : body),
      },
    );
  },
};
