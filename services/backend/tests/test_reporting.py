from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from transit_backend.models import ReportSubmission, ReportType
from transit_backend.reporting import evaluate_report


def submission(**overrides) -> ReportSubmission:
    now = datetime.now(UTC)
    values = {
        "journeyPointId": "jp-test-1",
        "type": ReportType.ARRIVED,
        "occurredAt": now,
        "expectedAt": now,
        "location": {"latitude": 32.08, "longitude": 34.78},
        "horizontalAccuracyMeters": 20,
    }
    values.update(overrides)
    return ReportSubmission(**values)


def test_nearby_timely_report_is_eligible() -> None:
    report = submission()
    receipt = evaluate_report(report, expected_at=report.expectedAt, proximity_meters=30)
    assert receipt.accepted is True
    assert receipt.strength == "eligible"


def test_inaccurate_location_is_rejected() -> None:
    report = submission(horizontalAccuracyMeters=140)
    receipt = evaluate_report(report, expected_at=report.expectedAt, proximity_meters=30)
    assert receipt.accepted is False


def test_non_arrival_cannot_be_reported_before_waiting() -> None:
    now = datetime.now(UTC)
    report = submission(type=ReportType.DID_NOT_ARRIVE, occurredAt=now, expectedAt=now)
    receipt = evaluate_report(report, expected_at=now, proximity_meters=30)
    assert receipt.accepted is False


def test_non_arrival_is_eligible_after_five_minutes() -> None:
    now = datetime.now(UTC)
    expected = now - timedelta(minutes=6)
    report = submission(
        type=ReportType.DID_NOT_ARRIVE,
        occurredAt=now,
        expectedAt=expected,
    )
    receipt = evaluate_report(report, expected_at=expected, proximity_meters=30)
    assert receipt.accepted is True


@pytest.mark.parametrize("offset_seconds", [-121, 121])
def test_report_cannot_backdate_or_preload_the_event_time(offset_seconds) -> None:
    now = datetime.now(UTC)
    report = submission(
        occurredAt=now + timedelta(seconds=offset_seconds),
        expectedAt=now,
    )

    receipt = evaluate_report(
        report,
        expected_at=now,
        proximity_meters=30,
        now=now,
    )

    assert receipt.accepted is False
    assert receipt.message == "שעת הדיווח אינה תואמת לזמן הקבלה בשרת"


@pytest.mark.parametrize("offset_seconds", [-120, 120])
def test_report_accepts_the_bounded_clock_skew(offset_seconds) -> None:
    now = datetime.now(UTC)
    report = submission(
        occurredAt=now + timedelta(seconds=offset_seconds),
        expectedAt=now,
    )

    receipt = evaluate_report(
        report,
        expected_at=now,
        proximity_meters=30,
        now=now,
    )

    assert receipt.accepted is True


def test_far_location_is_rejected_and_near_distance_is_bucketed() -> None:
    report = submission()
    far = evaluate_report(report, expected_at=report.expectedAt, proximity_meters=251)
    near = evaluate_report(report, expected_at=report.expectedAt, proximity_meters=75)
    assert far.accepted is False
    assert near.proximity_bucket == "51-100"


def test_report_time_requires_an_explicit_timezone() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        submission(occurredAt=datetime.now().replace(tzinfo=None))  # noqa: DTZ005
