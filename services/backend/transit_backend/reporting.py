from dataclasses import dataclass
from datetime import datetime, timedelta

from .models import ReportSubmission, ReportType


@dataclass(frozen=True)
class ReportEligibilityPolicy:
    maximum_proximity_meters: float = 250
    maximum_accuracy_meters: float = 100
    early_window_minutes: int = 10
    late_window_minutes: int = 15
    non_arrival_start_minutes: int = 5
    non_arrival_end_minutes: int = 20
    expiry_minutes: int = 30
    maximum_event_clock_skew_seconds: int = 120


POLICY = ReportEligibilityPolicy()


@dataclass(frozen=True)
class ReportDecision:
    accepted: bool
    strength: str
    message: str
    expected_at: datetime
    expires_at: datetime | None
    proximity_bucket: str | None


def evaluate_report(
    submission: ReportSubmission,
    *,
    expected_at: datetime,
    proximity_meters: float,
    now: datetime | None = None,
) -> ReportDecision:
    now = now or datetime.now(submission.occurredAt.tzinfo)
    if not event_time_is_current(submission.occurredAt, now=now):
        return _rejected("שעת הדיווח אינה תואמת לזמן הקבלה בשרת", expected_at)
    if submission.horizontalAccuracyMeters > POLICY.maximum_accuracy_meters:
        return _rejected("דיוק המיקום אינו מספיק כדי לאמת את הדיווח", expected_at)
    if proximity_meters > POLICY.maximum_proximity_meters:
        return _rejected("אפשר לדווח רק כשנמצאים ליד התחנה", expected_at)

    delta_minutes = (submission.occurredAt - expected_at).total_seconds() / 60
    if submission.type == ReportType.DID_NOT_ARRIVE:
        eligible = POLICY.non_arrival_start_minutes <= delta_minutes <= POLICY.non_arrival_end_minutes
    else:
        eligible = -POLICY.early_window_minutes <= delta_minutes <= POLICY.late_window_minutes
    if not eligible:
        return _rejected("הדיווח מחוץ לחלון הזמן של הנסיעה", expected_at)

    return ReportDecision(
        accepted=True,
        strength="eligible",
        message="הדיווח נקלט ויתחזק אם נוסעים נוספים יאשרו אותו",
        expected_at=expected_at,
        expires_at=now + timedelta(minutes=POLICY.expiry_minutes),
        proximity_bucket=proximity_bucket(proximity_meters),
    )


def _rejected(message: str, expected_at: datetime) -> ReportDecision:
    return ReportDecision(
        accepted=False,
        strength="rejected",
        message=message,
        expected_at=expected_at,
        expires_at=None,
        proximity_bucket=None,
    )


def proximity_bucket(meters: float) -> str:
    if meters <= 50:
        return "0-50"
    if meters <= 100:
        return "51-100"
    return "101-250"


def event_time_is_current(occurred_at: datetime, *, now: datetime) -> bool:
    return (
        abs((occurred_at - now).total_seconds())
        <= POLICY.maximum_event_clock_skew_seconds
    )
