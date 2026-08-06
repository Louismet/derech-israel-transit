from datetime import UTC, datetime, timedelta

from transit_backend.models import ReportSubmission, ReportType
from transit_backend.reporting import evaluate_report


def submission(**overrides) -> ReportSubmission:
    now = datetime.now(UTC)
    values = {
        "journeyPointId": "jp-test-1",
        "type": ReportType.ARRIVED,
        "occurredAt": now,
        "expectedAt": now,
        "horizontalAccuracyMeters": 20,
        "proximityMeters": 30,
    }
    values.update(overrides)
    return ReportSubmission(**values)


def test_nearby_timely_report_is_eligible() -> None:
    receipt = evaluate_report(submission())
    assert receipt.accepted is True
    assert receipt.strength == "eligible"


def test_inaccurate_location_is_rejected() -> None:
    receipt = evaluate_report(submission(horizontalAccuracyMeters=140))
    assert receipt.accepted is False


def test_non_arrival_cannot_be_reported_before_waiting() -> None:
    now = datetime.now(UTC)
    receipt = evaluate_report(
        submission(type=ReportType.DID_NOT_ARRIVE, occurredAt=now, expectedAt=now)
    )
    assert receipt.accepted is False


def test_non_arrival_is_eligible_after_five_minutes() -> None:
    now = datetime.now(UTC)
    receipt = evaluate_report(
        submission(
            type=ReportType.DID_NOT_ARRIVE,
            occurredAt=now,
            expectedAt=now - timedelta(minutes=6),
        )
    )
    assert receipt.accepted is True

