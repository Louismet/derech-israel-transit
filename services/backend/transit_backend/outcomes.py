import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


class ResolvedOutcome(StrEnum):
    OPERATED = "operated"
    OFFICIAL_CANCELLED = "official_cancelled"
    LIKELY_NOT_OPERATED = "likely_not_operated"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CONFLICTING = "conflicting"


@dataclass(frozen=True)
class OfficialJourneyEvidence:
    observation_count: int = 0
    explicit_cancellation_count: int = 0
    healthy_checks: int = 0
    total_checks: int = 0
    actual_delay_seconds: tuple[int, ...] = ()
    observation_refs: tuple[str, ...] = ()
    health_check_refs: tuple[str, ...] = ()

    @property
    def healthy_coverage(self) -> float:
        return self.healthy_checks / self.total_checks if self.total_checks else 0


@dataclass(frozen=True)
class PassengerReportEvidence:
    report_id: str
    report_type: str
    agreeing_confirmations: int
    disagreeing_confirmations: int = 0
    reporter_device_attested: bool = False
    attested_agreeing_confirmations: int = 0
    trusted_agreeing_confirmations: int = 0
    reporter_history_eligible: bool = False

    @property
    def independently_corroborated(self) -> bool:
        return self.agreeing_confirmations >= 2 and self.disagreeing_confirmations == 0

    @property
    def strongly_corroborated(self) -> bool:
        return (
            self.independently_corroborated
            and self.reporter_device_attested
            and self.attested_agreeing_confirmations >= 2
            and self.trusted_agreeing_confirmations >= 2
            and self.reporter_history_eligible
        )


@dataclass(frozen=True)
class JourneyEvidence:
    journey_key: str
    scheduled_at: datetime
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    official: OfficialJourneyEvidence
    direction_id: int | None = None
    passenger_reports: tuple[PassengerReportEvidence, ...] = ()


@dataclass(frozen=True)
class JourneyResolution:
    journey_key: str
    scheduled_at: datetime
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    outcome: ResolvedOutcome
    confidence: float
    actual_delay_seconds: int | None
    reason_code: str
    evidence_summary: dict[str, int | float]
    evidence_references: dict[str, tuple[str, ...]]
    direction_id: int | None = None


@dataclass(frozen=True)
class ReliabilityAggregate:
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    hour: int
    scheduled_count: int
    resolved_count: int
    unknown_count: int
    conflicting_count: int
    operated_count: int
    official_cancelled_count: int
    likely_not_operated_count: int
    evidence_coverage_percent: float
    observed_operation_percent: float | None
    median_actual_delay_seconds: int | None
    delay_sample_count: int
    measurement_status: str


@dataclass(frozen=True)
class WeekdayReliabilityAggregate:
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    weekday: int
    scheduled_count: int
    resolved_count: int
    unknown_count: int
    conflicting_count: int
    operated_count: int
    official_cancelled_count: int
    likely_not_operated_count: int
    evidence_coverage_percent: float
    observed_operation_percent: float | None
    median_actual_delay_seconds: int | None
    delay_sample_count: int
    measurement_status: str


@dataclass(frozen=True)
class _ReliabilityStats:
    scheduled_count: int
    resolved_count: int
    unknown_count: int
    conflicting_count: int
    operated_count: int
    official_cancelled_count: int
    likely_not_operated_count: int
    evidence_coverage_percent: float
    observed_operation_percent: float | None
    median_actual_delay_seconds: int | None
    delay_sample_count: int
    measurement_status: str


def resolve_journey(
    evidence: JourneyEvidence,
    *,
    minimum_healthy_checks: int = 2,
    minimum_healthy_coverage: float = 0.80,
) -> JourneyResolution:
    official = evidence.official
    corroborated_arrival = _corroborated(evidence.passenger_reports, "arrived")
    corroborated_absence = _corroborated(evidence.passenger_reports, "did_not_arrive")
    strong_absence = _corroborated(
        evidence.passenger_reports,
        "did_not_arrive",
        require_strong=True,
    )
    official_operated = official.observation_count > 0
    official_cancelled = official.explicit_cancellation_count > 0
    delay = (
        round(statistics.median(official.actual_delay_seconds))
        if official.actual_delay_seconds
        else None
    )

    if official_operated and official_cancelled:
        outcome, confidence, reason = ResolvedOutcome.CONFLICTING, 0, "official_conflict"
    elif official_cancelled:
        outcome, confidence, reason = (
            ResolvedOutcome.OFFICIAL_CANCELLED,
            1,
            "explicit_official_cancellation",
        )
    elif official_operated:
        outcome, confidence, reason = ResolvedOutcome.OPERATED, 1, "official_observation"
    elif corroborated_arrival and corroborated_absence:
        outcome, confidence, reason = ResolvedOutcome.CONFLICTING, 0, "passenger_conflict"
    elif corroborated_arrival:
        outcome, confidence, reason = ResolvedOutcome.OPERATED, 0.90, "passenger_corroborated"
    elif (
        strong_absence
        and official.healthy_checks >= minimum_healthy_checks
        and official.healthy_coverage >= minimum_healthy_coverage
    ):
        outcome, confidence, reason = (
            ResolvedOutcome.LIKELY_NOT_OPERATED,
            0.95,
            "corroborated_absence_healthy_feed",
        )
    else:
        outcome, confidence, reason = (
            ResolvedOutcome.INSUFFICIENT_EVIDENCE,
            0,
            "insufficient_evidence",
        )

    return JourneyResolution(
        journey_key=evidence.journey_key,
        scheduled_at=evidence.scheduled_at,
        route_id=evidence.route_id,
        route_label=evidence.route_label,
        operator_id=evidence.operator_id,
        operator_name=evidence.operator_name,
        mode=evidence.mode,
        outcome=outcome,
        confidence=confidence,
        actual_delay_seconds=delay if outcome == ResolvedOutcome.OPERATED else None,
        reason_code=reason,
        evidence_summary={
            "officialObservations": official.observation_count,
            "officialCancellations": official.explicit_cancellation_count,
            "healthyChecks": official.healthy_checks,
            "totalChecks": official.total_checks,
            "healthyCoverage": round(official.healthy_coverage, 4),
            "passengerReports": len(evidence.passenger_reports),
            "corroboratedArrivals": int(corroborated_arrival),
            "corroboratedAbsences": int(corroborated_absence),
            "strongAbsences": int(strong_absence),
        },
        evidence_references={
            "officialObservations": official.observation_refs,
            "sourceHealthChecks": official.health_check_refs,
            "passengerReports": tuple(report.report_id for report in evidence.passenger_reports),
        },
        direction_id=evidence.direction_id,
    )


def aggregate_reliability(
    resolutions: Iterable[JourneyResolution],
    *,
    minimum_scheduled: int = 30,
    minimum_coverage: float = 0.30,
) -> tuple[ReliabilityAggregate, ...]:
    groups: dict[tuple[str, str, str, str, str, int], list[JourneyResolution]] = defaultdict(list)
    for resolution in resolutions:
        key = (
            resolution.route_id,
            resolution.route_label,
            resolution.operator_id,
            resolution.operator_name,
            resolution.mode,
            resolution.scheduled_at.astimezone(ISRAEL_TZ).hour,
        )
        groups[key].append(resolution)

    aggregates = []
    for key, records in sorted(groups.items()):
        stats = _reliability_stats(
            records,
            minimum_scheduled=minimum_scheduled,
            minimum_coverage=minimum_coverage,
        )
        aggregates.append(
            ReliabilityAggregate(
                route_id=key[0],
                route_label=key[1],
                operator_id=key[2],
                operator_name=key[3],
                mode=key[4],
                hour=key[5],
                **stats.__dict__,
            )
        )
    return tuple(aggregates)


def aggregate_reliability_by_weekday(
    resolutions: Iterable[JourneyResolution],
    *,
    minimum_scheduled: int = 30,
    minimum_coverage: float = 0.30,
) -> tuple[WeekdayReliabilityAggregate, ...]:
    route_groups: dict[
        tuple[str, str, str, str, str],
        dict[int, list[JourneyResolution]],
    ] = defaultdict(lambda: defaultdict(list))
    for resolution in resolutions:
        route_key = (
            resolution.route_id,
            resolution.route_label,
            resolution.operator_id,
            resolution.operator_name,
            resolution.mode,
        )
        israel_weekday = (
            resolution.scheduled_at.astimezone(ISRAEL_TZ).weekday() + 1
        ) % 7
        route_groups[route_key][israel_weekday].append(resolution)

    aggregates = []
    for route_key, weekday_groups in sorted(route_groups.items()):
        for weekday in range(7):
            stats = _reliability_stats(
                weekday_groups.get(weekday, ()),
                minimum_scheduled=minimum_scheduled,
                minimum_coverage=minimum_coverage,
            )
            aggregates.append(
                WeekdayReliabilityAggregate(
                    route_id=route_key[0],
                    route_label=route_key[1],
                    operator_id=route_key[2],
                    operator_name=route_key[3],
                    mode=route_key[4],
                    weekday=weekday,
                    **stats.__dict__,
                )
            )
    return tuple(aggregates)


def _reliability_stats(
    records: Iterable[JourneyResolution],
    *,
    minimum_scheduled: int,
    minimum_coverage: float,
) -> _ReliabilityStats:
    items = tuple(records)
    counts = {outcome: 0 for outcome in ResolvedOutcome}
    for record in items:
        counts[record.outcome] += 1
    resolved = (
        counts[ResolvedOutcome.OPERATED]
        + counts[ResolvedOutcome.OFFICIAL_CANCELLED]
        + counts[ResolvedOutcome.LIKELY_NOT_OPERATED]
    )
    scheduled = len(items)
    coverage = resolved / scheduled if scheduled else 0
    delays = [
        record.actual_delay_seconds
        for record in items
        if record.actual_delay_seconds is not None
    ]
    return _ReliabilityStats(
        scheduled_count=scheduled,
        resolved_count=resolved,
        unknown_count=counts[ResolvedOutcome.INSUFFICIENT_EVIDENCE],
        conflicting_count=counts[ResolvedOutcome.CONFLICTING],
        operated_count=counts[ResolvedOutcome.OPERATED],
        official_cancelled_count=counts[ResolvedOutcome.OFFICIAL_CANCELLED],
        likely_not_operated_count=counts[ResolvedOutcome.LIKELY_NOT_OPERATED],
        evidence_coverage_percent=round(coverage * 100, 2),
        observed_operation_percent=(
            round(counts[ResolvedOutcome.OPERATED] / resolved * 100, 2)
            if resolved
            else None
        ),
        median_actual_delay_seconds=(
            round(statistics.median(delays)) if delays else None
        ),
        delay_sample_count=len(delays),
        measurement_status=(
            "eligible"
            if scheduled >= minimum_scheduled and coverage >= minimum_coverage
            else "learning"
        ),
    )


def _corroborated(
    reports: Iterable[PassengerReportEvidence],
    report_type: str,
    *,
    require_strong: bool = False,
) -> bool:
    return any(
        report.report_type == report_type
        and (
            report.strongly_corroborated
            if require_strong
            else report.independently_corroborated
        )
        for report in reports
    )
