import hashlib
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from .report_store import ReportIssueEvidence

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")


@dataclass(frozen=True)
class IssuePattern:
    id: str
    report_type: str
    route_id: str
    route_label: str
    operator_id: str
    operator_name: str
    mode: str
    stop_id: str
    stop_name: str
    latitude: float
    longitude: float
    report_count: int
    affected_journeys: int
    corroborated_incidents: int
    independent_confirmations: int
    peak_hour: int | None
    measurement_status: str
    direction_id: int | None
    direction_label: str | None
    scheduled_stop_calls: int | None = None
    scheduled_stop_calls_source: str | None = None
    schedule_history_covered_days: int = 0
    schedule_history_total_days: int = 0
    schedule_history_coverage_percent: float | None = None
    schedule_history_version_count: int = 0
    participating_stop_calls: int = 0
    participation_coverage_percent: float | None = None
    corroborated_incident_percent_of_participating_calls: float | None = None
    rate_measurement_status: str = "unavailable"


@dataclass(frozen=True)
class AreaIssuePattern:
    id: str
    report_type: str
    latitude: float
    longitude: float
    stop_count: int
    route_count: int
    report_count: int
    affected_journeys: int
    corroborated_incidents: int
    measurement_status: str
    stop_names: tuple[str, ...]
    route_labels: tuple[str, ...]
    operator_names: tuple[str, ...]


def aggregate_issue_patterns(
    records: tuple[ReportIssueEvidence, ...],
    *,
    minimum_corroborated_incidents: int = 3,
) -> tuple[IssuePattern, ...]:
    grouped: dict[
        tuple[str, str, str, int | None],
        list[ReportIssueEvidence],
    ] = defaultdict(list)
    for record in records:
        grouped[
            (record.route_id, record.stop_id, record.report_type, record.direction_id)
        ].append(record)
    patterns = []
    for key, items in grouped.items():
        representative = items[0]
        incidents = _incidents(items)
        corroborated = [incident for incident in incidents if _incident_corroborated(incident)]
        hour_counts: dict[int, int] = defaultdict(int)
        for incident in corroborated:
            hour_counts[incident[0].occurred_at.astimezone(ISRAEL_TZ).hour] += 1
        peak_hour = max(hour_counts, key=lambda hour: (hour_counts[hour], -hour)) if hour_counts else None
        patterns.append(
            IssuePattern(
                id=_stable_id(
                    "stop",
                    key[0],
                    key[1],
                    key[2],
                    str(key[3]) if key[3] is not None else "unknown-direction",
                ),
                report_type=representative.report_type,
                route_id=representative.route_id,
                route_label=representative.route_label,
                operator_id=representative.operator_id,
                operator_name=representative.operator_name,
                mode=representative.mode,
                stop_id=representative.stop_id,
                stop_name=representative.stop_name,
                latitude=representative.latitude,
                longitude=representative.longitude,
                report_count=len(items),
                affected_journeys=len(incidents),
                corroborated_incidents=len(corroborated),
                independent_confirmations=sum(
                    item.agreeing_confirmations for item in items
                ),
                peak_hour=peak_hour,
                measurement_status=(
                    "eligible"
                    if len(corroborated) >= minimum_corroborated_incidents
                    else "learning"
                ),
                direction_id=representative.direction_id,
                direction_label=next(
                    (
                        item.direction_label
                        for item in items
                        if item.direction_label
                    ),
                    None,
                ),
            )
        )
    return tuple(
        sorted(
            patterns,
            key=lambda item: (
                item.measurement_status != "eligible",
                -item.corroborated_incidents,
                -item.affected_journeys,
                item.stop_name,
            ),
        )
    )


def aggregate_area_patterns(
    records: tuple[ReportIssueEvidence, ...],
    *,
    minimum_corroborated_incidents: int = 5,
) -> tuple[AreaIssuePattern, ...]:
    grouped: dict[tuple[float, float, str], list[ReportIssueEvidence]] = defaultdict(list)
    for record in records:
        grouped[(round(record.latitude, 2), round(record.longitude, 2), record.report_type)].append(
            record
        )
    patterns = []
    for key, items in grouped.items():
        incidents = _incidents(items)
        corroborated = [incident for incident in incidents if _incident_corroborated(incident)]
        patterns.append(
            AreaIssuePattern(
                id=_stable_id("area", *(str(value) for value in key)),
                report_type=key[2],
                latitude=key[0],
                longitude=key[1],
                stop_count=len({item.stop_id for item in items}),
                route_count=len({item.route_id for item in items}),
                report_count=len(items),
                affected_journeys=len(incidents),
                corroborated_incidents=len(corroborated),
                measurement_status=(
                    "eligible"
                    if len(corroborated) >= minimum_corroborated_incidents
                    else "learning"
                ),
                stop_names=_public_labels(item.stop_name for item in items),
                route_labels=_public_labels(item.route_label for item in items),
                operator_names=_public_labels(item.operator_name for item in items),
            )
        )
    return tuple(
        sorted(
            patterns,
            key=lambda item: (
                item.measurement_status != "eligible",
                -item.corroborated_incidents,
                -item.affected_journeys,
            ),
        )
    )


def attach_participation_measurements(
    patterns: tuple[IssuePattern, ...],
    scheduled_counts: dict[tuple[str, str, int], int] | None,
    participating_counts: dict[tuple[str, str, int], int],
    *,
    minimum_participating_calls: int = 30,
    minimum_participation_coverage: float = 0.20,
    scheduled_source: str | None = None,
    history_covered_days: int = 0,
    history_total_days: int = 0,
    history_coverage_percent: float | None = None,
    history_version_count: int = 0,
) -> tuple[IssuePattern, ...]:
    """Attach an honest participation denominator without implying a service failure rate."""
    measured = []
    for pattern in patterns:
        if pattern.direction_id not in (0, 1):
            measured.append(pattern)
            continue
        scope = (pattern.route_id, pattern.stop_id, pattern.direction_id)
        participating = participating_counts.get(scope, 0)
        scheduled = scheduled_counts.get(scope) if scheduled_counts is not None else None
        source = scheduled_source or (
            "current_gtfs_reconstruction" if scheduled is not None else None
        )
        plausible = (
            scheduled is not None
            and scheduled > 0
            and 0 <= participating <= scheduled
            and pattern.corroborated_incidents <= participating
        )
        if not plausible:
            measured.append(
                replace(
                    pattern,
                    scheduled_stop_calls=scheduled,
                    scheduled_stop_calls_source=source,
                    schedule_history_covered_days=history_covered_days,
                    schedule_history_total_days=history_total_days,
                    schedule_history_coverage_percent=history_coverage_percent,
                    schedule_history_version_count=history_version_count,
                    participating_stop_calls=participating,
                )
            )
            continue
        coverage = round(100 * participating / scheduled, 1)
        eligible = (
            participating >= minimum_participating_calls
            and participating / scheduled >= minimum_participation_coverage
            and source == "versioned_gtfs_archive"
            and history_total_days > 0
            and history_covered_days == history_total_days
        )
        measured.append(
            replace(
                pattern,
                scheduled_stop_calls=scheduled,
                scheduled_stop_calls_source=source,
                schedule_history_covered_days=history_covered_days,
                schedule_history_total_days=history_total_days,
                schedule_history_coverage_percent=history_coverage_percent,
                schedule_history_version_count=history_version_count,
                participating_stop_calls=participating,
                participation_coverage_percent=coverage,
                corroborated_incident_percent_of_participating_calls=(
                    round(100 * pattern.corroborated_incidents / participating, 1)
                    if eligible
                    else None
                ),
                rate_measurement_status="eligible" if eligible else "learning",
            )
        )
    return tuple(measured)


def _incidents(
    items: list[ReportIssueEvidence],
) -> tuple[tuple[ReportIssueEvidence, ...], ...]:
    grouped: dict[str, list[ReportIssueEvidence]] = defaultdict(list)
    for item in items:
        grouped[item.journey_point_id].append(item)
    return tuple(tuple(incident) for incident in grouped.values())


def _incident_corroborated(incident: tuple[ReportIssueEvidence, ...]) -> bool:
    return any(item.independently_corroborated for item in incident)


def _stable_id(scope: str, *parts: str) -> str:
    digest = hashlib.sha256("\x1f".join((scope, *parts)).encode()).hexdigest()[:16]
    return f"{scope}:{digest}"


def _public_labels(values: Iterable[str], *, limit: int = 3) -> tuple[str, ...]:
    return tuple(sorted({value.strip() for value in values if value.strip()})[:limit])
